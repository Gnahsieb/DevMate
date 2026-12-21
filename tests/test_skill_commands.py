import codecs
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_workspace import AgentError, Cancelled, Project
from coding_agent import Session, SourceTools
from skill_commands import catalog, local_skills, read_skill, resolve
from ui_text import replacement
from workbench import task_info


QUESTION = "将登录界面中的   您好，欢迎登录改成你好欢迎登录"
PAGE = "Web/Front/src/views/login/index.vue"
BEFORE = "<template>\r\n    <h1>您好，欢迎登录</h1>\r\n</template>\r\n"
AFTER = BEFORE.replace("您好，欢迎登录", "你好欢迎登录")


class Commands(unittest.TestCase):
    def test_ordinary_turns_go_to_the_same_model_entry_without_preclassification(self):
        for text in (QUESTION, "帮我修改订单的筛选条件", "让首页显示当前库存", "修复重复扫码并测试",
                     "Add validation in app.py", "把按钮换成蓝色", "继续", "换个大一点的", "再试一下",
                     "运行项目测试", "不用弹窗确认直接修改代码", "请查看代码，解释刚才的改动",
                     "为什么登录失败", "刚才修改了哪些地方？", "怎么修改这个项目的配置？",
                     "只查看源码，不要改代码", "先不动代码，只分析这个组件", "where is the login page?",
                     "你好，你是什么模型？", "请记住项目代号是蓝鲸。", "润色这份开场白", "只给建议",
                     "Fix the bug, do not edit existing tests", "先看差异，再修改登录界面"):
            for follow in (True, False):
                with self.subTest(text=text, follow=follow):
                    result = resolve(text, project=True, follow=follow)
                    self.assertEqual(result, dict(route="auto", prompt=text, skill=""))

    def test_without_project_stays_chat_even_for_a_literal(self):
        self.assertEqual(resolve(QUESTION, project=False)["route"], "chat")
        self.assertEqual(resolve("继续", project=False, follow=True)["route"], "chat")

    def test_attachment_does_not_choose_the_mode(self):
        for prompt in ("", "帮我做完它", "只是聊一下", "修复问题，不要修改已有测试"):
            self.assertEqual(resolve(prompt, project=True, attached=True),
                             dict(route="auto", prompt=prompt, skill=""))

    def test_only_explicit_local_or_review_command_can_skip_model_routing(self):
        self.assertEqual(resolve("/replace " + QUESTION, project=True),
                         dict(route="write", prompt=QUESTION, skill="replace"))
        self.assertIn("error", resolve("/replace " + QUESTION, project=True, attached=True))
        self.assertEqual(resolve("/review " + QUESTION, project=True)["route"], "review")
        self.assertEqual(resolve("/test", project=True)["route"], "test")

    def test_slash_only_at_start_and_only_current_turn(self):
        for command, route in (("plan", "plan"), ("ASK", "read"), ("review", "review"),
                               ("chat", "chat"), ("拆解", "brief"), ("guide", "guide")):
            action = resolve("  ／" + command + " \n " + QUESTION + "\n/inspect", project=True)
            self.assertEqual(action["route"], route)
            self.assertEqual(action["prompt"], QUESTION + "\n/inspect")
            self.assertEqual(resolve(QUESTION, project=True)["route"], "auto")
        for text in ("http://host/test", "/path/to/file.txt", "示例 /test", "正文\n/plan", "C:/code"):
            self.assertEqual(resolve(text, project=True)["skill"], "")

    def test_argument_errors_do_not_send_a_misspelled_command_to_the_model(self):
        for text in ("/", "/ASK", "/plan", "/unknown 改代码", "/test rm -rf", "/scope a", "/help abc"):
            self.assertIn("error", resolve(text, project=True))
        for name in ("test", "guide", "inspect", "scope", "help", "brief"):
            self.assertEqual(resolve("/"+name, project=True)["route"], name)
        self.assertIn("error", resolve("/test", project=True, attached=True))
        self.assertEqual(resolve("/plan", project=True, attached=True)["route"], "plan")
        self.assertEqual(resolve("/chat /test", project=True)["prompt"], "/test")

    def test_only_explicitly_selected_local_skill_body_is_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            for name in ("audit", "plan", "edit", "wrong name", ".hidden", "auto", "big", "danger"):
                path = base/name
                path.mkdir()
                (path/"SKILL.md").write_text("audit UI", encoding="utf8")
            (base/"audit/run.py").write_text("raise AssertionError()")
            (base/"big/SKILL.md").write_bytes(b"0" * 32769)
            (base/"danger/SKILL.md").write_text("password=DO_NOT_LOAD")
            with patch("skill_commands.read_small", side_effect=AssertionError):
                found = local_skills(base)
                self.assertEqual(set(found), {"audit", "danger"})
                self.assertNotIn("DO_NOT_LOAD", str(catalog(found)))
            self.assertEqual(resolve("/audit", project=True, custom=found)["route"], "write")
            self.assertEqual(read_skill(base, "audit"), "audit UI")
            for name in ("../audit", "plan", "danger", "big"):
                with self.assertRaises(AgentError):
                    read_skill(base, name)
            os.link(base/"audit/SKILL.md", base/"linked.md")
            self.assertNotIn("audit", local_skills(base))

    def test_confident_literal_only(self):
        target = replacement(QUESTION)
        self.assertEqual((target.old, target.new), ("您好，欢迎登录", "你好欢迎登录"))
        for text in ("如何把登录页的标题改成新的？", "请把登录页的文案改成你好并运行测试",
                     "将登录页中的旧文字改成<script>bad()</script>", "把代码改成管理员",
                     "把登录页中的昨天改成今天，再把昨天改成明天"):
            self.assertIsNone(replacement(text), text)


@unittest.skipUnless(sys.platform == "win32", "Windows DPAPI")
class DirectWork(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "demo"
        self.root.mkdir()
        self.profile = dict(name="Demo", id="example", root=str(self.root))
        self.page = self.write(PAGE, BEFORE)
        self.network = []

    def write(self, name, text):
        path = self.root/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(codecs.BOM_UTF8 + text.encode())
        return path

    def execute(self, prompt=QUESTION, scope="", **kwargs):
        def no_network(messages):
            self.network.append(messages)
            raise AssertionError("network unexpected")
        project = Project(self.root, scope).scan()
        self.task = task_info(self.profile, "plan", prompt, "", "")
        if "ask" not in kwargs:
            self.task["skill"] = "replace"
        args = dict(read_only=False, review=False, retries=2, cancel=None, ask=no_network,
                    approve=lambda _: True, status=lambda *_: None)
        args.update(kwargs)
        self.session = Session(self.root.parent/"history", self.task, project, [], "", [], **args)
        return self.session.run()

    def test_screenshot_task_works_without_model_calls_and_supports_undo(self):
        for file in ("data/login.vue", "node_modules/login.vue", "tests/login.vue", "dist/login.vue",
                     "README.md", "App/ignored/login.vue"):
            self.write(file, BEFORE)
        (self.root/".devmateignore").write_text("App/ignored/")
        answer = self.execute()
        self.assertIn(PAGE, answer)
        self.assertEqual(self.page.read_bytes(), AFTER.encode("utf-8-sig"))
        self.assertEqual((self.task["agentFiles"], self.task["agentCalls"]), (1, 0))
        self.assertEqual(self.network, [])
        self.session.journal.restore(manual=True)
        self.assertEqual(self.page.read_bytes(), BEFORE.encode("utf-8-sig"))

    def test_multiple_login_pages_need_scope_and_second_run_is_idempotent(self):
        mobile = self.write("App/auth/Login.vue", BEFORE)
        answer = self.execute()
        self.assertIn(PAGE, answer)
        self.assertIn("/scope", answer)
        self.assertEqual(self.task["agentFiles"], 0)
        self.execute(scope="Web/Front")
        self.assertEqual(self.page.read_bytes(), AFTER.encode("utf-8-sig"))
        self.assertEqual(mobile.read_bytes(), BEFORE.encode("utf-8-sig"))
        answer = self.execute(scope="Web/Front")
        self.assertIn("无需重复修改", answer)
        self.assertEqual(self.task["agentFiles"], 0)

    def test_chinese_language_resource_accepts_spacing_and_preserves_other_keys(self):
        self.page.unlink()
        path = self.write("web/locales/zh-CN.json", '{"caption":"您好, 欢迎登录","ok":"确定"}')
        self.execute("请把登录页的“您好，欢迎登录”改为“你好欢迎登录”")
        self.assertEqual(path.read_text(encoding="utf-8-sig"), '{"caption":"你好欢迎登录","ok":"确定"}')

    def test_no_match_reports_scope_with_zero_requests(self):
        self.page.unlink()
        self.assertIn("没有找到", self.execute())
        self.assertEqual(self.task["agentFiles"], 0)
        self.assertEqual(self.network, [])

    def test_rejected_preview_cannot_modify_a_literal(self):
        with self.assertRaises(Cancelled):
            self.execute(review=True, approve=lambda _: False)
        self.assertEqual(self.page.read_bytes(), BEFORE.encode("utf-8-sig"))
        self.assertEqual(self.network, [])

    def test_literal_validation_failure_never_repairs_unrelated_code(self):
        other = self.write("inventory.js", "return true")
        with patch.object(Session, "_test", return_value=False):
            original = Session._apply
            def force_checks(session, *args, **kwargs):
                from agent_tests import Recipe
                session.recipes = [Recipe("failed check", "", ())]
                return original(session, *args, **kwargs)
            with patch.object(Session, "_apply", force_checks):
                result = self.execute()
        self.assertIn("验证没有通过", result)
        self.assertIn("修改已保留", result)
        self.assertEqual(self.page.read_bytes(), AFTER.encode("utf-8-sig"))
        self.assertEqual(other.read_text(encoding="utf-8-sig"), "return true")
        self.assertEqual(self.network, [])

    def test_repeated_search_stops_with_a_useful_reason(self):
        def repeat(messages):
            self.network.append(messages)
            return '{"action":"search","query":"not-a-real-string"}'
        with self.assertRaisesRegex(AgentError, "重复查看"):
            self.execute("查找实现", read_only=True, ask=repeat)
        self.assertEqual(len(self.network), 3)
        self.assertEqual(self.page.read_bytes(), BEFORE.encode("utf-8-sig"))

    def test_long_catalog_search_includes_matches_beyond_original_page(self):
        for i in range(460):
            self.write(f"lib/{i}.ts", "export {}")
        self.write("zz-last.ts", "const label = 'needle'")
        tools = SourceTools(Project(self.root).scan(), "abc", None)
        result = tools.search({"query": "needle"})
        self.assertEqual(result["matches"][0]["path"], "zz-last.ts")
        self.assertGreater(result["scanned"], 450)
        self.assertFalse(result["more"])


if __name__ == "__main__":
    unittest.main()
