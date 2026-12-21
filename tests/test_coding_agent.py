"""Synthetic workspaces only. No real credentials, repositories or test servers."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_workspace import (AgentError, Cancelled, Change, Journal, Project, apply_changes,
                             clean_path, compact_diff, safe_text)
from agent_tests import Recipe, detect, execute
from coding_agent import SourceTools, Session, action_from
from conversation import history_messages
from workbench import task_info


class Folder(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name) / "示例工程"
        self.root.mkdir()
        self.store = self.root.parent / "records"
        self.profile = dict(id="demo", root=str(self.root), name="示例", components=[])
        self.cancel = threading.Event()

    def put(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
        return path

    def tools(self):
        return SourceTools(Project(self.root).scan(), "修复 app.py", self.cancel)


class WorkspaceTests(Folder):
    def test_scope_and_workspace_ignore_rules_apply_to_search_and_write(self):
        self.put(".devmateignore", "Web/Front/ignored/**\n/Web/Front/review.py\n**/secretfile.py\n")
        self.put("Web/.gitignore", "Front/reports/*.json\n")
        self.put("Web/Front/.gitignore", "code/nested.py\n")
        for name in ("ignored/inside.py", "review.py", "reports/user.json", "code/nested.py",
                     "secretfile.py", "node_modules/lib.js", "dist/app.js", "data/workbench.json",
                     ".env", "appsettings.json", "credentials.json", "ok.py"):
            self.put("Web/Front/" + name, "visible")
        project = Project(self.root, "Web/Front").scan()
        self.assertEqual(list(project.files), ["ok.py"])
        tools = SourceTools(project, "", None)
        self.assertEqual(len(tools.search({"query": "visible"})["matches"]), 1)
        for name in ("ignored/new.py", "review.py", "reports/new.json", "code/nested.py", "secretfile.py"):
            with self.assertRaises(AgentError):
                project.target(name, new=True, writing=True)

    def test_host_paths_devices_data_streams_and_dot_directories_rejected(self):
        for name in ("../a.py", "C:/outside.py", r"\\srv\share\test.js", r"nested\..\file.py",
                     "x.py:h.py", "x/./y.js", "./foo.js", "/x.js", "NUL.py", "COM2.js",
                     "logs/run.py", "a/.svn/cache.js", "a.py ", "x~/../hello.py", "SCRIPT~1.js",
                     ".git/config", "publish.exe", "test.py\n", "private/key.py", "x/.ssh/f.py"):
            with self.subTest(name=name), self.assertRaises(AgentError):
                clean_path(name)

    def test_reject_hardlinks_and_binary_and_skip_large_source(self):
        f = self.put("a.py", "ALPHA")
        os.link(f, self.root/"other.py")
        self.put("too_big.py", b"a"*600000)
        self.put("bad.py", b"a\0b")
        self.put("latin.py", b"\xff")
        project = Project(self.root).scan()
        self.assertNotIn("other.py", project.files)
        self.assertNotIn("too_big.py", project.files)
        for file in ("other.py", "bad.py", "latin.py"):
            with self.assertRaises(AgentError):
                project.raw(file)

    def test_new_ignore_rule_is_checked_before_write(self):
        f = self.put("app.py", "one")
        t = self.tools()
        t.read("app.py")
        changes = t.prepare([dict(path="app.py", old="one", new="two")])
        self.put(".devmateignore", "app.py\n")
        with self.assertRaises(AgentError):
            apply_changes(t.project, changes)
        self.assertEqual(f.read_text(), "one")

    def test_read_is_scoped_bounded_and_masks_secrets_in_search_too(self):
        self.put("app.py", 'API_KEY = "abcunsafe"\nrun()\nend()\n')
        t = self.tools()
        doc = t.read({"path":"app.py", "end":2})
        self.assertTrue(doc["truncated"])
        self.assertNotIn("abcunsafe", doc["content"])
        self.assertNotIn("end()", doc["content"])
        self.assertFalse(t.search({"query":"abcunsafe"})["matches"])
        self.assertNotIn("abcunsafe", safe_text("Authorization: Bearer abcunsafe"))
        with self.assertRaises(AgentError):
            t.prepare([dict(path="app.py",old="end()",new="pass")])
        with self.assertRaises(AgentError):
            t.read("../app.py")

    def test_exact_replacements_prevent_overlaps_ambiguity_unread_and_deletions(self):
        f = self.put("app.py", "a=1\nb=1\nc=3\n")
        self.put("test_app.py", "assert True")
        self.put("package.json", "{}")
        t = self.tools()
        with self.assertRaises(AgentError):
            t.prepare([dict(path="app.py", old="c=3", new="c=4")])
        t.read("app.py")
        for edits in [
            [dict(path="app.py", old="=1", new="=9")],
            [dict(path="app.py", old="c=3", new="1"), dict(path="app.py", old="=3", new="=2")],
            [dict(path="app.py", old="a=1\nb=1\nc=3\n", new="")],
            [dict(path="app.py", old="", new="overwritten")],
            [dict(path="test_app.py", old="True", new="False")],
            [dict(path="package.json", old="{}", new='{"scripts":{}}')],
        ]:
            with self.assertRaises(AgentError):
                t.prepare(edits)
        self.assertEqual(f.read_text(), "a=1\nb=1\nc=3\n")

    def test_combined_nonoverlapping_edits_and_external_change(self):
        self.put("app.py", b"\xef\xbb\xbfa=1\r\nb=1\r\n")
        t = self.tools()
        t.read("app.py")
        changes = t.prepare([dict(path="app.py", old="a=1", new="a=2"),
                             dict(path="app.py", old="b=1", new="b=2"),
                             dict(path="lib/helper.py", old="", new="test\n")])
        self.assertEqual(changes[0].after, b"\xef\xbb\xbfa=2\r\nb=2\r\n")
        self.assertEqual(len(compact_diff(changes)["files"]), 2)
        self.put("app.py", "local edits")
        with self.assertRaises(AgentError):
            apply_changes(t.project, changes)
        self.assertFalse((self.root/"lib/helper.py").exists())
        with self.assertRaises(AgentError):
            t.prepare([dict(path="app.py", old="a=1", new="a=2")])

    def test_transaction_restores_previous_writes_when_second_file_fails(self):
        import agent_workspace as ws
        first = self.put("a.py", "a")
        second = self.put("b.py", "b")
        changes = [Change("a.py", b"a", b"c"), Change("b.py", b"b", b"d")]
        original = ws._replace
        def fail_second(project, change):
            if change.name == "b.py":
                raise PermissionError
            original(project, change)
        with patch.object(ws, "_replace", side_effect=fail_second):
            with self.assertRaises(AgentError):
                apply_changes(Project(self.root), changes)
        self.assertEqual(first.read_bytes(), b"a")
        self.assertEqual(second.read_bytes(), b"b")

    def test_model_json_may_be_fenced_but_extra_prose_is_not_executed(self):
        self.assertEqual(action_from('```json\n{"action":"read"}\n```')["action"], "read")
        for sample in ("unstructured answer", "[]", 'prefix {"action":"edit"}', '{"action":3}'):
            with self.assertRaises(AgentError):
                action_from(sample)


class TestExecution(Folder):
    def test_detect_monorepo_and_pin_manifest_content(self):
        self.put("Backend/Server.Tests.csproj", "<Project/>")
        self.put("Web/Front/package.json", json.dumps({"scripts": {"test:unit": "vitest"}}))
        self.put("Kanban/package.json", json.dumps({"scripts": {"test": "echo no test specified"}}))
        self.put("Mobile/package.json", json.dumps({"scripts": {"test": "jest --watch"}}))
        self.put("Service/tests/test_go.py", "import unittest")
        project = Project(self.root).scan()
        recipes = detect(project)
        self.assertEqual({r.cwd for r in recipes}, {"Backend", "Web/Front", "Service"})
        target = next(r for r in recipes if r.cwd == "Web/Front")
        self.assertEqual(target.args[-1], "--run")
        self.put("Web/Front/package.json", "{}")
        with self.assertRaisesRegex(AgentError, "入口文件已变化"):
            target.validate(project)

    def test_no_test_project_does_not_claim_dotnet_tests(self):
        self.put("app.csproj", "<Project/>")
        recipe, = detect(Project(self.root).scan())
        self.assertTrue(recipe.build)
        self.assertIn("dotnet build", recipe.kind)

    def test_environment_log_redaction_nonzero_empty_timeout_cancel(self):
        project = Project(self.root)
        def run(code, limit=8):
            return execute(project, Recipe("python", "", (sys.executable, "-B", "-c", code)), self.cancel, limit)
        with patch.dict(os.environ, DEV_MATE_PRIVATE_TOKEN="test-secret"):
            result = run("import os; assert 'DEV_MATE_PRIVATE_TOKEN' not in os.environ; print('password=abcunsafe'); raise SystemExit(3)")
        self.assertFalse(result["passed"])
        self.assertNotIn("abcunsafe", result["log"])
        self.assertEqual(result["exitCode"], 3)
        self.assertFalse(run("print('Ran 0 tests in 0.000s')")["passed"])
        self.assertIn("超时", run("import time; time.sleep(10)", .3)["problem"])
        self.cancel.set()
        with self.assertRaises(Cancelled):
            run("print('unreachable')")

    def test_cancel_stops_descendants(self):
        project = Project(self.root)
        self.put("child.py", "import time,pathlib\npathlib.Path('started').touch()\ntime.sleep(.8)\npathlib.Path('leaked').touch()")
        command = (sys.executable, "-c", "import subprocess,sys,time;subprocess.Popen([sys.executable, 'child.py']);time.sleep(10)")
        def stop():
            limit = time.monotonic() + 4
            while not (self.root/"started").exists() and time.monotonic() < limit:
                time.sleep(.02)
            self.cancel.set()
        worker = threading.Thread(target=stop)
        worker.start()
        self.addCleanup(worker.join)
        with self.assertRaises(Cancelled):
            execute(project, Recipe("python", "", command), self.cancel, 8)
        self.assertTrue((self.root/"started").exists())
        time.sleep(.9)
        self.assertFalse((self.root/"leaked").exists())


@unittest.skipUnless(sys.platform == "win32", "Encrypted change journal uses Windows DPAPI")
class AgentRunTests(Folder):
    def setUp(self):
        super().setUp()
        self.initial = b"\xef\xbb\xbfdef add(a, b):\r\n    return 0\r\n"
        self.source = self.put("calc.py", self.initial)
        self.put("test_calc.py", "import unittest\nfrom calc import add\nclass Test(unittest.TestCase):\n    def test_add(self): self.assertEqual(add(2,3), 5)\n")
        self.project = Project(self.root).scan()
        self.commands = detect(self.project, python=sys.executable)
        self.replies = []
        self.calls = []
        self.approved = []
        self.task = task_info(self.profile, "plan", "修复加法", "", "")

    def edit(self, old, new):
        return dict(action="edit", summary="修复加法", edits=[dict(path="calc.py", old=old, new=new)])

    def start_actions(self):
        return [dict(action="plan", steps=["读取实现", "修正计算", "测试和复查"],
                     criteria=[dict(title="加法计算正确", requires="source")]),
                dict(action="read", files=["calc.py"])]

    def finish_actions(self, evidence):
        return [dict(action="diff"), dict(action="finish", summary="完成核对",
                checks=[dict(id="A1", state="passed", evidence=[evidence])])]

    def run_loop(self, **options):
        def ask(messages):
            self.calls.append(json.loads(messages[-1]["content"]))
            value = self.replies.pop(0)
            if isinstance(value, Exception):
                raise value
            return json.dumps(value)
        args = dict(read_only=False, review=False, retries=1, cancel=self.cancel, ask=ask,
                    approve=lambda report: self.approved.append(report) or True, status=lambda *_: None)
        args.update(options)
        self.session = Session(self.store, self.task, self.project, [], "", self.commands, **args)
        return self.session.run()

    def test_repair_real_python_test_review_reload_undo_and_metadata(self):
        self.replies = [dict(action="search", query="def add"), *self.start_actions(),
                        self.edit("return 0","return a-b"), dict(action="test"),
                        self.edit("return a-b","return a+b"), dict(action="test"), *self.finish_actions("E4")]
        answer = self.run_loop(review=True)
        self.assertIn("AssertionError", self.calls[5]["lastResult"])
        self.assertIn("return a-b", str(self.calls[4]["observations"][-1]))
        self.assertEqual(self.task["agentChecks"][0]["state"], "passed")
        self.assertEqual(len(self.approved), 2)
        self.assertEqual(self.source.read_bytes(), self.initial.replace(b"return 0", b"return a+b"))
        self.assertIn("自动修复 1 次", self.task["agentStatus"])
        self.assertIn("测试通过", history_messages([dict(self.task,answer=answer)], 0)[1]["content"])
        record = Journal.open(self.store, self.task["id"])
        self.assertNotIn(b"return a+b", record.path.read_bytes())
        self.assertEqual([r["exitCode"] for r in record.view()["tests"]], [1, 0])
        with self.assertRaises(AgentError):
            record.bind(dict(self.profile, id="another"))
        record.bind(self.profile)
        record.restore(manual=True)
        self.assertEqual(self.source.read_bytes(), self.initial)
        with self.assertRaises(AgentError):
            record.restore(manual=True)

    def test_exhausted_retries_keep_edits_with_manual_undo(self):
        self.replies = [*self.start_actions(), self.edit("return 0","return a-b"), dict(action="test"),
                        self.edit("return a-b","return a*b"), dict(action="test"), self.edit("return a*b","return a+b")]
        self.run_loop()
        self.assertIn(b"return a*b", self.source.read_bytes())
        self.assertEqual(self.task["agentTests"], 2)
        self.assertEqual(self.session.journal.data["state"], "retained")
        self.assertIn("已保留修改", self.task["agentStatus"])
        self.assertTrue(self.session.journal.view()["canUndo"])
        self.session.journal.restore(manual=True)
        self.assertEqual(self.source.read_bytes(), self.initial)

    def test_network_failure_after_edit_preserves_work_and_undo(self):
        self.replies = [*self.start_actions(), self.edit("return 0","return a-b"), AgentError("接口中断")]
        self.assertIn("接口中断", self.run_loop())
        self.assertIn(b"return a-b", self.source.read_bytes())
        self.assertNotIn("测试通过", self.task["agentStatus"])
        self.session.journal.restore(manual=True)
        self.assertEqual(self.source.read_bytes(), self.initial)

    def test_reject_second_review_restores_all_edits(self):
        self.replies = [*self.start_actions(), self.edit("return 0","return a-b"), dict(action="test"),
                        self.edit("return a-b","return a+b")]
        decisions = iter([True, False])
        with self.assertRaises(Cancelled):
            self.run_loop(review=True, approve=lambda _: next(decisions))
        self.assertEqual(self.source.read_bytes(), self.initial)

    def test_no_model_shell_command_or_write_in_readonly_mode(self):
        self.replies = [dict(action="exec", command="invalid"), self.edit("return 0","return a+b"),
                        dict(action="finish",summary="只读结论")]
        self.assertEqual(self.run_loop(read_only=True), "只读结论")
        self.assertEqual(self.task["agentFiles"], 0)
        self.assertFalse(self.session.tests)
        self.assertEqual(self.source.read_bytes(), self.initial)

    def test_unverified_change_and_manual_undo_preserves_external_edit(self):
        self.commands = []
        item = self.edit("return 0","return a+b")
        item["edits"].append(dict(path="lib/new.py", old="", new="value=2\n"))
        self.replies = [*self.start_actions(), item, *self.finish_actions("E2")]
        self.run_loop()
        self.assertIn("未运行测试", self.task["agentStatus"])
        self.source.write_text("local edits")
        record = self.session.journal
        with self.assertRaisesRegex(AgentError, "后续修改"):
            record.restore(manual=True)
        self.assertTrue((self.root / "lib/new.py").is_file())
        self.assertEqual(self.source.read_text(), "local edits")
        self.source.write_bytes(self.initial.replace(b"return 0", b"return a+b"))
        record.restore(manual=True)
        self.assertFalse((self.root / "lib/new.py").exists())

    def test_review_cannot_overwrite_simultaneous_user_change(self):
        self.replies = [*self.start_actions(), self.edit("return 0","return a+b")]
        def change(_):
            self.source.write_text("local edits")
            return True
        self.run_loop(review=True, approve=change)
        self.assertEqual(self.session.journal.data["state"], "conflict")
        self.assertEqual(self.source.read_text(), "local edits")

    def test_cancelling_before_approval_writes_nothing(self):
        self.replies = [*self.start_actions(), self.edit("return 0","return a+b")]
        with self.assertRaises(Cancelled):
            self.run_loop(review=True, approve=lambda _: False)
        self.assertFalse(self.session.journal.path.exists())
        self.assertEqual(self.source.read_bytes(), self.initial)

    def test_create_and_run_new_python_test_then_undo(self):
        (self.root/"test_calc.py").unlink()
        self.project = Project(self.root).scan()
        self.commands = detect(self.project, python=sys.executable)
        self.assertEqual(self.commands[0].generate, "unittest")
        item = self.edit("return 0","return a+b")
        item["edits"].append(dict(path="test_devmate.py", old="", new=(
            "from calc import add\nimport unittest\nclass Verify(unittest.TestCase):\n"
            "    def test_add(self): self.assertEqual(add(2,3), 5)\n")))
        self.replies = [*self.start_actions(), item, dict(action="test"), *self.finish_actions("E3")]
        self.run_loop()
        self.assertEqual(self.task["agentStatus"], "测试通过")
        self.session.journal.restore(manual=True)
        self.assertFalse((self.root/"test_devmate.py").exists())
        self.assertEqual(self.source.read_bytes(), self.initial)

    def test_interrupted_journal_is_discoverable_and_can_be_rolled_back(self):
        from agent_workspace import pending_record
        key = self.task["id"]
        journal = Journal(self.store, key, self.project, "demo")
        journal.apply([Change("calc.py", self.initial, b"new contents")], None)
        self.assertEqual(pending_record(self.store, self.project, "demo"), key)
        self.assertFalse(pending_record(self.store, self.project, "other"))
        recovered = Journal.open(self.store, key)
        recovered.bind(self.profile)
        recovered.restore(manual=True)
        self.assertEqual(self.source.read_bytes(), self.initial)
        self.assertFalse(pending_record(self.store, self.project, "demo"))


if __name__ == "__main__":
    unittest.main()
