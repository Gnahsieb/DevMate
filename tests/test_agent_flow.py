"""End-to-end agent behavior in isolated scratch projects. No external APIs or installs."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest

from agent_commands import command_recipe
from agent_tests import detect, _npm, _bin, Recipe, execute
from agent_verification import jest_signature
from agent_workspace import Project, Journal, AgentError, is_test
from coding_agent import Session, SourceTools
from workbench import task_info


@unittest.skipUnless(os.name == "nt", "DPAPI")
class NativeFlow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.root = self.path / "项目"
        self.root.mkdir()
        self.store = self.path / "records"
        self.profile = dict(id="p", name="测试", root=str(self.root))
        self.messages = []
        self.progress = []

    def put(self, name, body):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(body, encoding="utf-8")
        return path

    def send(self, goal, replies=(), full=True, history=(), readonly=False, skill=""):
        project = Project(self.root, full=full).scan()
        recipes = [r for r in detect(project, python=sys.executable) if not r.missing and not r.generate]
        self.row = task_info(self.profile, "plan", goal, "", "")
        if skill:
            self.row["skill"] = skill
        actions = iter(replies)

        def answer(messages):
            self.messages.append(json.loads(messages[-1]["content"]))
            return json.dumps(next(actions), ensure_ascii=False)

        self.session = Session(self.store, self.row, project, history, "", [] if readonly else recipes,
                               read_only=readonly, review=False, retries=2, cancel=threading.Event(),
                               ask=answer, approve=lambda _: self.fail("unexpected confirmation"),
                               automatic=True, python=sys.executable,
                               status=lambda title, events: self.progress.append(title))
        self.row["answer"] = self.session.run()
        return self.row

    def plan(self, *, preserve=True, requires="source"):
        return dict(action="plan", steps=["检查实现", "核对需求和验证结果"],
                    criteria=[dict(title="对应的行为符合需求", requires=requires)], preserveTests=preserve)

    def accept(self, *refs):
        return dict(action="finish", summary="已复核项目",
                    checks=[dict(id="A1", state="passed", evidence=list(refs))])

    def edit(self, path, old, new, **rest):
        return dict(action="edit", summary="更新 " + path,
                    edits=[dict(path=path, old=old, new=new)], **rest)

    @unittest.skipUnless(_npm() and _bin("node"), "Node required")
    def test_screenshot_node_script_runs_even_when_jest_fails_and_retry_keeps_work(self):
        self.put("Web/Front/src/views/login.vue", '<h1>{{ $t("login.welcome") }}</h1>')
        label = self.put("Web/Front/src/i18n/langs/zh.js", "module.exports = {login: { welcome: '您好，欢迎登录' }}")
        self.put("Web/Front/src/api/basic/spec/spec.js", "import http from '@/utils/request'")
        self.put("Web/Front/tests/label.test.js", """const assert=require('assert')
assert.equal(require('../src/i18n/langs/zh').login.welcome,'你好欢迎登录')
console.log("standalone OK")
""")
        self.put("Web/Front/package.json", json.dumps({"name": "scratch", "version": "1.0.0",
            "scripts": {"test:unit": "node unit-fixture.js"}}))
        self.put("Web/Front/unit-fixture.js", """console.error("FAIL tests/label.test.js")
console.error("Your test suite must contain at least one test.")
console.error("FAIL src/api/basic/spec/spec.js")
console.error("Cannot find module '@/utils/request'")
process.exitCode=1
""")
        self.put("Service/test_never.py", "raise AssertionError('other component')")
        name = "Web/Front/src/i18n/langs/zh.js"
        cmd = "Web/Front   ·   npm run test:unit"
        first = self.send("将登录界面中的 您好，欢迎登录改成你好欢迎登录", [
            self.plan(), dict(action="search", query="您好，欢迎登录"),
            dict(action="read", files=[name]), dict(action="test", commands=[cmd]),
            self.edit(name, "您好，欢迎登录", "你好欢迎登录"), dict(action="test"),
            dict(action="diff"), dict(action="finish", status="blocked", summary="已修改，既有测试仍未通过")])
        self.assertTrue(self.messages)
        self.assertNotIn("module.exports", str(self.messages[0]))
        self.assertIn("你好欢迎登录", label.read_text(encoding="utf-8"))
        self.assertIn("原有测试仍未通过", first["agentStatus"], first["answer"])
        self.assertIn("无法解析模块 @/utils/request", first["answer"])
        self.assertNotIn("撤回改动", first["agentStatus"])
        rows = self.session.tests
        self.assertEqual([r["exitCode"] for r in rows], [1, 0, 1])
        self.assertEqual(rows[0]["round"], 0)
        self.assertEqual(rows[0]["command"], cmd)
        self.assertIn("standalone OK", rows[1]["log"])
        self.assertTrue(rows[-1]["preexisting"])
        self.assertFalse(is_test("src/api/basic/spec/spec.js"))
        other = "Web/Front   ·   node tests/label.test.js"
        again = self.send("再试一下", [
            self.plan(), dict(action="read", files=[name]), dict(action="test", commands=[other, cmd]),
            dict(action="finish", status="blocked", summary="已检查最新源码，无需重复修改")], history=[first])
        self.assertIn("无需重复修改", again["answer"])
        self.assertEqual(again["agentTests"], 2)
        self.assertEqual(again["agentFiles"], 0)
        self.assertIn("未通过", again["agentStatus"])
        record = Journal.open(self.store, first["id"])
        record.bind(self.profile)
        record.restore(manual=True)
        self.assertIn("您好，欢迎登录", label.read_text(encoding="utf-8"))

    def test_full_access_can_repair_test_configuration_and_restore(self):
        cfg = self.put("jest.config.js", "module.exports = {testMatch: ['**/*spec.js']}\n")
        project = Project(self.root).scan()
        tools = SourceTools(project, "", None)
        self.assertTrue(tools.read("jest.config.js")["readOnly"])
        with self.assertRaises(AgentError):
            tools.prepare([dict(path="jest.config.js", old="spec", new="test")])
        row = self.send("修复测试配置", [
            self.plan(preserve=False), dict(action="read", files=["jest.config.js"]),
            self.edit("jest.config.js", "**/*spec.js", "**/*.spec.js"), dict(action="test"),
            dict(action="diff"), self.accept("E3")])
        self.assertIn("**/*.spec.js", cfg.read_text())
        self.assertEqual(row["agentFiles"], 1)
        self.assertFalse(self.messages[2]["observations"][-1]["read"][0]["readOnly"])
        record = Journal.open(self.store, row["agentRun"])
        record.bind(self.profile)
        record.restore(manual=True)
        self.assertNotIn("**/*.spec.js", cfg.read_text())

    def test_changing_existing_test_revalidates_pin(self):
        name = "test_rules.py"
        self.put(name, "import unittest\nclass Rules(unittest.TestCase):\n    def test_sum(self):self.assertEqual(1+1,1)")
        row = self.send("将测试的期望值修正为2", [self.plan(preserve=False),
                        dict(action="read", files=[name]), self.edit(name, "1+1,1", "1+1,2"),
                        dict(action="test"), dict(action="diff"), self.accept("E3")])
        self.assertEqual(row["agentStatus"], "测试通过", row)
        self.assertEqual(self.session.tests[-1]["exitCode"], 0)
        self.assertIn("Ran 1 test", self.session.tests[-1]["log"])

    def test_followup_files_multiple_edits_and_plan(self):
        self.put("one.py", "x = 0")
        self.put("two.py", "y = 0")
        row = self.send("两个文件分别修复", [
            dict(action="plan", steps=["更新 one.py", "更新 two.py", "检查语法"], criteria=["两个文件正确"]),
            dict(action="read", files=["one.py", "two.py"]),
            self.edit("one.py", "x = 0", "x = 1", more=True),
            self.edit("two.py", "y = 0", "y = 1"), dict(action="test"), dict(action="diff"), self.accept("E4")])
        self.assertEqual(row["agentFiles"], 2)
        self.assertEqual(row["agentCalls"], 7)
        self.assertIn("制定计划", self.progress)
        self.assertIn("语法检查通过", row["agentStatus"])
        self.assertNotIn("测试通过", row["agentStatus"])
        self.assertIn("语法检查通过", self.progress)
        self.assertEqual(self.session.repairs, 0)

    def test_readonly_declines_commands_and_existing_tests_can_be_pinned(self):
        path = self.put("test_rules.py", "def test_val(): assert 1 + 1 == 2")
        row = self.send("解释 test_rules.py", [dict(action="test"), self.edit("test_rules.py", "2", "3"),
                                               dict(action="finish", summary="只读说明")], readonly=True)
        self.assertEqual(row["agentTests"], 0)
        self.assertEqual(row["agentFiles"], 0)
        self.send("修复代码，不要修改测试文件", [self.plan(), dict(action="read", files=["test_rules.py"]),
                                              self.edit("test_rules.py", "2", "3"),
                                              dict(action="finish", status="blocked", summary="需要修复源码")])
        self.assertTrue(path.read_text().endswith("== 2"))

    def test_targeted_script_only_runs_within_selected_project(self):
        self.put("Service/tests/math.test.js", "console.log('ok')")
        self.put("Service/worker.js", "throw new Error('must not run')")
        self.put("Service/package.json", json.dumps({"scripts":{"test:unit": "jest", "publish":"ignore"}}))
        full = Project(self.root, full=True).scan()
        normal = Project(self.root).scan()
        def make(*params, project=full, folder="Service"):
            return command_recipe(project, dict(argv=list(params), cwd=folder))
        for args in [("node","worker.js"),("npm","run","publish"),("node","-e","process.exit()"),
                     ("npm","run","test:unit","--","--config=worker.js"),("node","../test.js"),
                     ("python","-c","import os"),("node","tests/math.test.js","&","echo")]:
            with self.subTest(argv=args), self.assertRaises(AgentError):
                make(*args)
        with self.assertRaises(AgentError):
            make("node","tests/math.test.js", project=normal)
        with self.assertRaises(AgentError):
            make("node","tests/math.test.js", folder="../other")
        if _bin("node"):
            item = make("node","tests/math.test.js")
            self.assertEqual(execute(full, item, None)["log"], "ok")
        if _npm():
            item = make("npm","run","test:unit","--","--runTestsByPath","tests/math.test.js")
            self.assertEqual(item.cwd, "Service")
            self.assertTrue(item.label.endswith("--runTestsByPath tests/math.test.js"))

    @unittest.skipUnless(_bin("node"), "Node required")
    def test_model_can_run_a_single_failing_test_then_edit_and_verify(self):
        self.put("lib.js", "module.exports = 0")
        self.put("tests/answer.test.js", "require('node:assert').equal(require('../lib'), 42)")
        row = self.send("修复 lib.js 的失败测试", [
            self.plan(), dict(action="read", files=["lib.js"]),
            dict(action="run", argv=["node", "tests/answer.test.js"]),
            self.edit("lib.js", "exports = 0", "exports = 42"), dict(action="test"),
            dict(action="diff"), self.accept("E5")])
        self.assertIn("AssertionError", self.messages[3]["lastResult"])
        self.assertEqual([t["exitCode"] for t in self.session.tests], [1,0,0])
        self.assertEqual(row["agentStatus"], "测试通过")
        self.assertTrue(row["agentFiles"] == 1)

    @unittest.skipUnless(_bin("node"), "Node required")
    def test_partial_success_cannot_mask_failed_suite(self):
        self.put("tests/answer.test.js", "require('node:assert').equal(1,2)")
        self.put("tests/other.test.js", "require('node:assert').equal(1,1)")
        row = self.send("复现测试问题，运行相关检查", [
            self.plan(requires="test"), dict(action="test"), dict(action="run", argv=["node","tests/other.test.js"]),
            self.accept("E2"), dict(action="finish", status="blocked", summary="有用例未通过")])
        self.assertIn("未通过", self.messages[-1]["observations"][-1]["rejected"])
        self.assertIn("验证未通过", row["agentStatus"])
        self.assertEqual([t["exitCode"] for t in self.session.tests], [1,0])

    def test_distinct_jest_errors_not_merged(self):
        a = dict(passed=False, problem="", log="FAIL a.test.js\nCannot find module 'lib'")
        b = dict(a, log="FAIL a.test.js\nCannot find module 'api'")
        self.assertNotEqual(jest_signature(a), jest_signature(b))
        self.assertFalse(jest_signature(dict(a, log="npm error")))

    def test_live_logs_are_selectable_redacted_and_contain_final_output(self):
        project = Project(self.root).scan()
        command = Recipe("test", "", (sys.executable, "-c",
            "import time; print('started\\ntoken=abcunsafe',flush=True); time.sleep(.9); print('done')"))
        events = []
        result = execute(project, command, threading.Event(), progress=events.append)
        self.assertTrue(events)
        self.assertIn("started", events[0])
        self.assertIn("done", result["log"])
        self.assertNotIn("abcunsafe", str(events) + result["log"])
