"""A protocol test double chooses actions. Project reads, writes, subprocesses and journals are real."""
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest import TestCase, skipUnless

from agent_plan import GoalBoard
from agent_tests import detect
from agent_workspace import AgentError, Project
from coding_agent import Session
from conversation import history_messages
from workbench import markdown, task_info


def plan(*criteria, **options):
    return dict(action="plan", goal="交付指定改动", steps=["检查实现", "落实需求", "验证边界"], criteria=list(criteria),
                **options)


def read(*names):
    return dict(action="read", files=list(names))


def edit(name, old, new):
    return dict(action="edit", summary="调整 " + name, edits=[dict(path=name, old=old, new=new)])


def claim(*evidence, summary="已核对"):
    return dict(action="finish", summary=summary, checks=[
        dict(id=f"A{i}", state="passed", evidence=[ref]) for i, ref in enumerate(evidence, 1)])


DIFF = dict(action="diff")
TEST = dict(action="test")
STOP = dict(action="finish", status="blocked", summary="暂时受阻")


class Ledger(TestCase):
    def test_replanning_cannot_remove_a_goal_or_override_limits(self):
        board = GoalBoard(None)
        board.plan(plan("保留甲", "保留乙", preserveTests=True, runTests=False))
        board.plan(dict(action="plan", steps=["先完成甲"], criteria=["保留甲", "追加丙"]))
        self.assertEqual([item["title"] for item in board.rows()], ["保留甲", "保留乙", "追加丙"])
        for change in (dict(preserveTests=False), dict(runTests=True)):
            with self.assertRaises(AgentError):
                board.plan(dict(steps=["重新规划"], **change))
        self.assertTrue(board.preserve_tests)
        self.assertFalse(board.run_tests)

    def test_partial_assessment_and_stale_or_forged_references(self):
        board = GoalBoard(None)
        board.plan(plan("一", "二"))
        board.focus("A1")
        self.assertEqual(board.rows()[0]["state"], "active")
        ref = board.observe("read", "看过文件")
        board.assess(claim(ref)["checks"])
        self.assertEqual(board.rows()[0]["state"], "passed")
        with self.assertRaises(AgentError):
            board.assess(claim(ref)["checks"], complete=True)
        board.changed(1, ["a.py"])
        self.assertEqual(board.rows()[0]["state"], "pending")
        for invalid in (ref, "E99", 1, None):
            with self.assertRaises(AgentError):
                board.assess(claim(invalid)["checks"])
        fresh = board.observe("test", "通过")
        with self.assertRaisesRegex(AgentError, "复查"):
            board.assess(claim(fresh, fresh)["checks"], complete=True)
        review = board.observe("diff", "最新差异", paths=["a.py"])
        board.assess(claim(review, fresh)["checks"], complete=True)
        self.assertTrue(all(c["state"] == "passed" for c in board.rows()))

    def test_syntax_failed_command_or_manual_requirement_cannot_be_passed_as_a_test(self):
        for rule in ("test", "manual"):
            board = GoalBoard(None)
            board.plan(plan(dict(title="实际验收", requires=rule)))
            for kind, passed in (("check", True), ("test", False), ("read", True), ("build", True)):
                ref = board.observe(kind, "检查", passed=passed)
                with self.assertRaises(AgentError):
                    board.assess(claim(ref)["checks"], complete=True)
            self.assertEqual(board.rows()[0]["state"], "pending")

    def test_invalid_batch_is_atomic(self):
        board = GoalBoard(None)
        board.plan(plan("一", "二"))
        ref = board.observe("diff", "项目差异")
        with self.assertRaises(AgentError):
            board.assess(claim(ref, "fake")["checks"])
        self.assertTrue(all(c["state"] == "pending" for c in board.rows()))


@skipUnless(os.name == "nt", "Windows DPAPI")
class Decisions(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "sample"
        self.root.mkdir()
        self.profile = dict(name="独立样例", root=str(self.root), id="p")
        self.put("app.py", "x = 0\n")
        self.put("view.html", "<p>您好，欢迎登录</p>")
        self.put("test_app.py", "from app import x\nimport unittest\nclass X(unittest.TestCase):\n"
                               "    def test_value(self): self.assertEqual(x, 1)\n")

    def put(self, name, text):
        (self.root/name).write_text(text, encoding="utf-8")

    def get(self, name):
        return (self.root/name).read_text(encoding="utf-8")

    def send(self, actions, *, history=(), goal="按刚才说的办", verify_only=False, automatic=True,
             read_only=False, retries=2, before=None, scope="", routed=False):
        project = Project(self.root, scope, full=True).scan()
        recipes = [r for r in detect(project, python=sys.executable) if not r.generate and not r.missing]
        self.messages = []
        self.delivered = []
        replies = iter(actions)

        def ask(messages):
            context = json.loads(messages[-1]["content"])
            self.messages.append(context)
            if before:
                before(len(self.messages))
            value = next(replies)
            return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)

        row = task_info(self.profile, "plan", goal, "", "")
        self.session = Session(self.base/"history", row, project, history, "", recipes, read_only=read_only,
                               verify_only=verify_only, routed=routed, review=False, retries=retries, cancel=None,
                               ask=ask, approve=lambda _: False, status=lambda *_: None,
                               publish_goals=self.delivered.append, automatic=automatic, python=sys.executable)
        row["answer"] = self.session.run()
        self.assertEqual(len(self.messages), len(actions), row["answer"])
        return row

    def test_model_can_discover_an_omission_after_a_green_test_then_revise_and_retest(self):
        actions = [plan("功能", "展示"), read("app.py", "view.html"), edit("app.py", "x = 0", "x = 1"),
                   TEST, DIFF, claim("E3", summary="遗漏了展示"),
                   dict(action="plan", steps=["补上遗漏的页面", "复查所有改动"]),
                   edit("view.html", "您好，欢迎登录", "你好欢迎登录"),
                   claim("E3", "E3", summary="用之前的测试充当验证"), TEST, DIFF,
                   claim("E3", "E5", summary="过期证据"), claim("E5", "E5", summary="已核对两处改动")]
        row = self.send(actions)
        self.assertIn("仍有验收项", self.messages[6]["observations"][-1]["rejected"])
        self.assertIn("缺少验证", self.messages[9]["observations"][-1]["rejected"])
        self.assertIn("修改前", self.messages[-1]["observations"][-1]["rejected"])
        self.assertEqual([r["round"] for r in self.session.tests], [1, 2])
        self.assertEqual(row["agentOutcome"], "completed")
        self.assertEqual(self.session.repairs, 0)
        self.assertEqual(row["agentFiles"], 2)
        self.assertIn("已核对两处", row["answer"])
        self.assertNotIn("过期证据", row["answer"])
        self.assertIn("验收结果", markdown(row))
        self.assertTrue(self.delivered)
        self.assertEqual(self.get("view.html"), "<p>你好欢迎登录</p>")
        self.session.journal.restore(manual=True)
        self.assertEqual(self.get("app.py"), "x = 0\n")
        self.assertIn("您好", self.get("view.html"))

    def test_plain_literal_and_retry_are_model_decisions_without_eager_read_or_edit(self):
        first = self.send([plan("原需求"), read("view.html"), claim("E1")],
                          goal="把登录页的「您好，欢迎登录」改成「你好欢迎登录」")
        self.assertNotIn("<p>", str(self.messages[0]))
        self.assertNotIn("x = 0", str(self.messages[0]))
        self.assertEqual(first["agentFiles"], 0)
        self.assertIn("您好", self.get("view.html"))
        self.assertIn("历史验收", history_messages([first], 0)[-1]["content"])
        second = self.send([plan("不必重跑"), read("app.py"), claim("E1")], history=[first], goal="再试一下")
        self.assertEqual(self.messages[0]["goal"], "再试一下")
        self.assertEqual(second["agentTests"], 0)
        self.assertEqual(second["contextTurns"], 1)

    def test_failure_log_can_be_inspected_but_does_not_create_new_evidence(self):
        self.put("test_app.py", "import unittest\nclass X(unittest.TestCase):\n"
                 "    def test_x(self):\n        print('FIRST-LINE')\n        print('Z' * 8000)\n"
                 "        print('API_KEY=hiddenFixture')\n        self.assertTrue(False)\n")
        row = self.send([plan("诊断"), TEST, dict(action="log", evidence="E9"), dict(action="log", evidence="E1"),
                         STOP], verify_only=True)
        self.assertNotIn("FIRST-LINE", self.messages[2]["lastResult"])
        self.assertIn("FIRST-LINE", self.messages[-1]["observations"][-1]["log"]["output"])
        self.assertNotIn("hiddenFixture", str(self.messages))
        self.assertEqual(list(self.messages[-1]["plan"]["evidence"]), ["E1"])
        self.assertEqual(row["agentTests"], 1)
        self.assertEqual(row["agentOutcome"], "blocked")

    def test_verify_only_blocks_edits_and_uses_real_failure(self):
        result = self.send([plan("测试"), read("app.py"), edit("app.py", "x = 0", "x = 1"),
                            TEST, claim("E2"), STOP], verify_only=True)
        self.assertIn("只允许验证", self.messages[3]["observations"][-1]["rejected"])
        self.assertEqual(self.get("app.py"), "x = 0\n")
        self.assertIn("未通过", result["agentStatus"])
        self.assertEqual(result["agentChecks"][0]["state"], "unverified")
        self.assertEqual(result["agentOutcome"], "blocked")

    def test_model_requested_no_process_and_honest_static_verification(self):
        result = self.send([plan("改动", runTests=False), read("app.py"), edit("app.py", "x = 0", "x = 1"),
                            TEST, dict(action="assert", path="app.py", contains=["x = 1"], excludes=["x = 0"]),
                            claim("E2")])
        self.assertIn("不运行命令", self.messages[-2]["observations"][-1]["rejected"])
        self.assertEqual(result["agentTests"], 0)
        self.assertIn("未运行测试", result["agentStatus"])
        self.assertIn("文本断言通过", result["agentChecks"][0]["evidence"])

    def test_edit_requires_both_plan_and_prior_read(self):
        change = edit("app.py", "x = 0", "x = 1")
        result = self.send([change, plan("修正"), change, read("app.py"), change, TEST, DIFF, claim("E3")])
        self.assertIn("plan", self.messages[1]["observations"][-1]["rejected"])
        self.assertIn("尚未读取", self.messages[3]["observations"][-1]["rejected"])
        self.assertEqual(result["agentOutcome"], "completed")
        self.assertEqual(self.get("app.py"), "x = 1\n")

    def test_text_assertion_must_be_repeated_after_the_fix(self):
        rule = dict(action="assert", path="app.py", contains=["x = 1"])
        result = self.send([plan("内容"), rule, read("app.py"), edit("app.py", "x = 0", "x = 1"),
                            TEST, DIFF, claim("E4"), rule, claim("E5")])
        self.assertIn("断言", self.messages[-2]["observations"][-1]["rejected"])
        self.assertEqual(result["agentOutcome"], "completed")

    def test_replay_and_undo_use_actual_journal_only_inside_this_conversation(self):
        row = self.send([plan("改动"), read("app.py"), edit("app.py", "x = 0", "x = 1"), TEST, DIFF, claim("E3")])
        saved = self.session.journal
        self.send([STOP], history=[row], goal="好，再确认一遍")
        previous = self.messages[0]["previousWork"]
        self.assertEqual(previous["files"], ["app.py"])
        self.assertTrue(previous["tests"][0]["passed"])
        self.assertNotIn("x = 1", str(previous))
        self.send([STOP])
        self.assertFalse(self.messages[0]["previousWork"])
        saved.restore(manual=True)
        self.send([STOP], history=[row])
        self.assertEqual(self.messages[0]["previousWork"]["state"], "undone")
        self.assertNotIn("tests", self.messages[0]["previousWork"])

    def test_routed_development_requires_real_changes_or_explicit_checked_noop(self):
        accepted = dict(claim("E1", summary="当前已经满足"), status="already_satisfied")
        row = self.send([plan("确认页面"), accepted, read("view.html"), claim("E1", summary="已修改页面"), accepted],
                        routed=True)
        self.assertIn("核对当前源码", self.messages[2]["observations"][-1]["rejected"])
        self.assertIn("没有实际差异", self.messages[4]["observations"][-1]["rejected"])
        self.assertIn("无需修改", row["agentStatus"])
        self.assertEqual(row["agentOutcome"], "already_satisfied")
        self.assertEqual(row["agentFiles"], 0)
        self.assertEqual(row["agentCalls"], 6)
        self.assertNotIn("已修改页面", row["answer"])

    def test_repeated_checks_end_without_a_false_success(self):
        row = self.send([plan("修正值"), read("app.py"), edit("app.py", "x = 0", "x = 1"), DIFF, DIFF, DIFF])
        self.assertEqual(row["agentOutcome"], "interrupted")
        self.assertIn("避免重复计费", row["answer"])
        self.assertNotIn("测试通过", row["agentStatus"])
        self.assertEqual(self.get("app.py"), "x = 1\n")

    def test_recover_malformed_reply_after_failure_without_replaying_actions_or_losing_error(self):
        incomplete = '{"action":"edit","edits":[{"path":"app.py","new":"PRIVATE_OUTPUT'
        row = self.send([plan("修复"), read("app.py"), edit("app.py","x = 0","x = 2"), TEST,
                         incomplete, read("nonexistent.py"), "some explanation",
                         edit("app.py","x = 2","x = 1"), TEST, DIFF, claim("E4")])
        self.assertEqual(row["agentFormatRetries"],2)
        self.assertEqual(row["agentOutcome"],"completed")
        self.assertEqual([t["exitCode"] for t in self.session.tests],[1,0])
        self.assertEqual(self.session.edits,2)
        self.assertEqual(self.session.repairs,1)
        self.assertIn("上次输出未执行",self.messages[5]["replyContract"])
        self.assertIn("上次输出未执行",self.messages[7]["replyContract"])
        self.assertIn("AssertionError", self.messages[7]["lastResult"])
        self.assertNotIn("PRIVATE_OUTPUT",str(self.messages)+str(row)+str(self.session.events))
        self.assertNotIn("模型回复格式无效",str(self.session.events))
        self.assertEqual(self.get("app.py"),"x = 1\n")

    def test_three_bad_responses_stop_cleanly_and_never_apply_the_partial_proposal(self):
        bad = '示例 {"action":"edit","edits":[{"path":"app.py","old":"x = 2","new":"x = 3"}]}'
        row = self.send([plan("修复"), read("app.py"), edit("app.py","x = 0","x = 2"), TEST, bad, bad, bad])
        self.assertEqual(row["agentFormatRetries"],2)
        self.assertEqual(row["agentOutcome"],"interrupted")
        self.assertIn("这些回复均未执行",row["answer"])
        self.assertIn("验证未通过",row["agentStatus"])
        self.assertEqual(row["agentTests"],1)
        self.assertEqual(self.get("app.py"),"x = 2\n")
        self.session.journal.restore(manual=True)
        self.assertEqual(self.get("app.py"),"x = 0\n")

    def test_read_batch_preserves_valid_result_and_suggests_scanned_relative_path(self):
        (self.root/"ui"/"src").mkdir(parents=True)
        self.put("ui/src/item.js", "const item = 'only loaded explicitly';")
        self.send([read("app.py","src/item.js"),read("ui/src/item.js"),
                   dict(action="finish",summary="完成只读检查")], read_only=True)
        first = self.messages[1]["observations"][0]
        self.assertEqual(first["read"][0]["path"],"app.py")
        self.assertIn("ui/src/item.js", first["unavailable"][0]["error"])
        self.assertNotIn("only loaded explicitly",str(self.messages[1]))
        self.assertIn("only loaded explicitly",str(self.messages[2]))

    def test_changed_evidence_is_not_accepted_as_current(self):
        def user_edit(n):
            if n == 3:
                self.put("view.html", "local revision")
        with self.assertRaisesRegex(AgentError, "外部变化"):
            self.send([plan("查看页面"), read("view.html"), claim("E1")], before=user_edit)
        self.assertEqual(self.get("view.html"), "local revision")
