import unittest

from conversation import ConversationIndex, display_html, history_messages, same_service
from workbench import ai_messages, task_info


def turn(key, previous="", project="demo", question="", answer="答复"):
    row = dict(id=key, title=key, project=project, projectId=project, mode="plan", created="",
               prompt=question or key, answer=answer, done=[], steps=[], file="")
    if previous:
        row["previousId"] = previous
    return row


class ConversationTests(unittest.TestCase):
    def test_group_by_id_after_project_rename_with_duplicate_names_and_old_records(self):
        rows = [turn("new", project="a"), turn("older", project="b"),
                turn("orphan", project="removed"), turn("free", project=""),
                turn("local", project="b", answer="")]
        profiles = [dict(index=i, id=key, name="同名项目", linked=True, draft=False)
                    for i, key in enumerate(["b", "a", "empty"])]
        groups = ConversationIndex(rows).project_groups(profiles)
        self.assertEqual([g["id"] for g in groups], ["b", "a", "empty", "removed", ""])
        self.assertEqual([[r["id"] for r in g["rows"]] for g in groups],
                         [["older", "local"], ["new"], [], ["orphan"], ["free"]])
        self.assertFalse(groups[0]["rows"][1]["chat"])
        self.assertEqual(groups[1]["rows"][0]["project"], "同名项目")
        self.assertTrue(groups[3]["archived"])
        self.assertEqual(groups[4]["name"], "未关联项目")
        self.assertEqual(rows[0]["project"], "a")

    def test_pin_order_stays_in_project_and_search_finds_alias_or_original_prompt(self):
        rows = [turn("new"), turn("other", project="app"), turn("recent"),
                dict(turn("bottom"), pinRank=1), dict(turn("top"), pinRank=2, threadTitle="我的清单")]
        index = ConversationIndex(rows)
        groups = index.project_groups([dict(id=p, index=i, name=p, linked=True, draft=False)
                                       for i, p in enumerate(["demo", "app"])])
        self.assertEqual([r["id"] for r in groups[0]["rows"]], ["top", "bottom", "new", "recent"])
        self.assertEqual(index.heads[0], "new")
        self.assertEqual(index.matching("清单"), ["top"])
        self.assertEqual(index.matching("top"), ["top"])
        self.assertEqual(index.summary("top")["title"], "我的清单")

    def test_deleting_a_round_only_relinks_that_thread_and_keeps_alias_and_pin(self):
        rows = [dict(turn("c", "b"), threadTitle="清单", pinRank=4),
                turn("other"), turn("b", "a"), turn("a")]
        original = ConversationIndex(rows)
        self.assertIsNone(original.without_turn(rows, "c", "other"))
        self.assertIsNone(original.without_turn(rows, "b", "a"))
        for target, expected in [("a", ["b", "c"]), ("b", ["a", "c"]), ("c", ["a", "b"])]:
            result, head = original.without_turn(rows, "c", target)
            index = ConversationIndex(result)
            self.assertEqual([t["id"] for t in index.turns(head)], expected)
            self.assertEqual(index.summary(head)["title"], "清单")
            self.assertEqual(index.summary(head)["pinRank"], 4)
            self.assertIn("other", index.heads)
            self.assertNotIn(target, index.by_id)
        self.assertEqual(rows[0]["previousId"], "b")
        result, head = original.without_turn(rows, "other", "other")
        self.assertEqual(head, "")
        self.assertEqual(ConversationIndex(result).heads, ["c"])

    def test_removing_shared_turn_or_last_branch_reply_preserves_sibling_context(self):
        rows = [turn("left", "b"), turn("right", "b"), turn("b", "a"), turn("a")]
        original = ConversationIndex(rows)
        for target in ("a", "b", "left"):
            result, head = original.without_turn(rows, "left", target)
            index = ConversationIndex(result)
            self.assertEqual(set(index.heads), {head, "right"})
            self.assertEqual(index.turns("right"), original.turns("right"))
            self.assertEqual([t["prompt"] for t in index.turns(head)],
                             [v for v in ("a", "b", "left") if v != target])
            self.assertEqual(len(result), len(index.by_id))

    def test_legacy_links_only_join_older_ai_turns_in_the_same_project(self):
        rows = [turn("c", "b"), turn("x", "b", project="other"), turn("b", "a"),
                turn("old-local", answer=""), turn("a")]
        index = ConversationIndex(rows)
        self.assertEqual(index.heads, ["c", "x", "old-local"])
        self.assertEqual([row["id"] for row in index.turns("c")], ["a", "b", "c"])
        self.assertEqual(index.summary("c")["title"], "a")
        self.assertEqual(index.summary("c")["count"], 3)
        self.assertEqual(index.summary("x")["count"], 1)
        self.assertEqual(index.turns("old-local"), [])
        self.assertFalse(index.summary("old-local")["chat"])
        self.assertEqual(index.exclusive_ids("c"), {"a", "b", "c"})

    def test_prior_branches_do_not_enter_each_other_or_delete_shared_turns(self):
        index = ConversationIndex([turn("fork", "a"), turn("c", "b"), turn("b", "a"), turn("a")])
        self.assertEqual(index.heads, ["fork", "c"])
        self.assertEqual(index.exclusive_ids("fork"), {"fork"})
        self.assertEqual(index.exclusive_ids("c"), {"b", "c"})
        self.assertFalse(index.exclusive_ids("a"))
        self.assertEqual([row["id"] for row in index.turns("fork")], ["a", "fork"])
        self.assertNotIn("fork", str(history_messages(index.turns("c"), 10)))

    def test_missing_and_cyclic_link_terminate(self):
        index = ConversationIndex([turn("c", "missing"), turn("b", "a"), turn("a", "b")])
        self.assertEqual(len(index.turns("b")), 2)
        self.assertEqual(len(index.turns("c")), 1)

    def test_search_in_middle_of_history_and_current_model(self):
        rows = [turn("c", "b"), turn("b", "a", answer="中间答复-only"), turn("a")]
        index = ConversationIndex(rows)
        self.assertEqual(index.matching("中间答复-ONLY"), ["c"])
        task = turn("d")
        messages = ai_messages({}, task, "", index.turns("c"), model="example-model")
        self.assertIn("example-model", messages[0]["content"])
        self.assertEqual(task["contextTurns"], 3)
        self.assertEqual([m["role"] for m in messages], ["system"] + ["user", "assistant"]*3 + ["user"])

    def test_long_context_drops_oldest_pairs_without_cutting_a_reply(self):
        rows = [turn("old"), turn("recent", question="问", answer="答")]
        recent = history_messages(rows, 0, limit=18)
        self.assertEqual([m["content"] for m in recent], ["问", "答"])
        with self.assertRaisesRegex(ValueError, "上下文"):
            history_messages(rows, 18, limit=18)
        many = [turn(str(i)) for i in range(150)]
        self.assertEqual(len(history_messages(many, 0)), 300)

    def test_old_gateway_without_address_requires_consent(self):
        self.assertTrue(same_service({"provider": "DeepSeek"}, {"base": "https://api.deepseek.com"}))
        self.assertFalse(same_service({"provider": "DeepSeek"}, {"base": "https://gateway.example.org"}))
        self.assertFalse(same_service({"provider": "自定义 · OpenAI 兼容"}, {"base": "http://localhost:8080"}))

    def test_reply_formats_only_safe_generated_markup(self):
        message = "## 进度\n**模块** <img src='https://example.org/test'>\n~~~\n  <a>test</a>\n~~~"
        html = display_html(message)
        self.assertIn("<b>模块</b>", html)
        self.assertNotIn("<img", html)
        self.assertNotIn("<a>", html)
        self.assertIn("&lt;img", html)
        self.assertIn("<code>&nbsp;&nbsp;", html)


if __name__ == "__main__":
    unittest.main()
