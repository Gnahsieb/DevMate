"""No external services or real credentials. Exercise Qt HTTP on loopback only."""

import json
import sys
import tempfile
import threading
import time
import unittest
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QObject

from ai_client import ChatResponse, base_url, model_ids
from model_settings import ModelSettings
from workbench import Workbench, ai_messages, markdown, task_info


class ProtocolTests(unittest.TestCase):
    def test_url_rules(self):
        self.assertEqual(base_url(" https://example.org/v1/chat/completions/ "), "https://example.org/v1")
        self.assertEqual(base_url("http://127.0.0.1:11434/v1"), "http://127.0.0.1:11434/v1")
        self.assertEqual(base_url("http://[::1]:8100/v1/models"), "http://[::1]:8100/v1")
        for raw in ["http://example.org", "https://a:b@example.org", "file:///test", "https://host:0",
                    "https://127.0.0.1/v1?key=token", "https://bad\\host", "https://x/../api",
                    "http://localhost.example.org/v1", "https://user@h/", "https://h:99999", ""]:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                base_url(raw)

    def test_fragmented_stream_multibyte_thought_and_usage(self):
        data = ('event: message\r\n: heartbeat\r\n'
                'data: {"choices":[{"delta":{"reasoning_content":"private"}}]}\n\n'
                'data: {"choices":[{"delta":{"content":"<think>hidden"}}]}\n\n'
                'data: {"choices":[{"delta":{"content":"</think>扫码📦"}}]}\r\n\r\n'
                'data: {"choices":[{"delta":{"content":"完成"},"finish_reason":"stop"}]}\n'
                'data: {"choices":[],"usage":{}}\n\ndata: [DONE]\n\n').encode()
        response = ChatResponse()
        for n in data:
            response.feed(bytes([n]))
            self.assertNotIn("hidden", response.visible())
        self.assertNotIn("private", response.text)
        self.assertEqual(response.result(), "扫码📦完成")

    def test_plain_json_model_ids_and_incomplete_responses(self):
        self.assertEqual(model_ids(b'{"data":[{"id":"m1"},{"id":"m1"},{"id":"a:b"},{"missing":1}]}'),
                         ["m1", "a:b"])
        response = ChatResponse()
        response.feed(b'{"choices":[{"message":{"content":[{"type":"text","text":"hi"}]}}]}')
        self.assertEqual(response.result(), "hi")
        for data in [b'data: {"choices":[{"delta":{"content":"partial"}}]}\n\n',
                     b'data: {"error":{"message":"private"}}\n\n', b"<html>oops",
                     b'{"choices":[{"finish_reason":"length","message":{"content":"x"}}]}',
                     b'{"choices":[{"message":{"content":""}}]}', b'data: [DONE]']:
            with self.subTest(data=data), self.assertRaises(ValueError) as ctx:
                parser = ChatResponse()
                parser.feed(data)
                parser.result()
            self.assertNotIn("private", str(ctx.exception))

    def test_minimal_task_context(self):
        profile = {"id": "internal-123", "root": "Drive-private", "name": "private-project",
                   "components": [{"name": "后端", "path": "not-for-wire", "command": "secret-command",
                                   "app": "Visual Studio", "svn": "private-svn"}]}
        for mode in ["plan", "brief", "guide", "inspect"]:
            task = task_info(profile, mode, "输入", "", "private.md")
            result = ai_messages(profile, task, "")
            self.assertEqual([r["role"] for r in result], ["system", "user"])
            text = result[1]["content"]
            self.assertIn("输入", text)
            for word in ["internal-", "private", "not-for-wire", "secret-command"]:
                self.assertNotIn(word, str(result))
            self.assertEqual("后端" in text, mode in ("inspect", "guide"))


class _Manager(QObject):
    current = {"id": "a", "name": "演示", "root": "private-root", "components": []}


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, body, status=200, stream=False):
        with suppress(OSError):
            self.send_response(status)
            self.send_header("Content-Type", "text/event-stream" if stream else "application/json")
            if status == 307:
                self.send_header("Location", "/leak")
            self.end_headers()
            self.wfile.write(body)

    def do_GET(self):
        self.server.requests.append((self.path, self.headers.get("Authorization"), None))
        self._send(b'{"data":[{"id":"a"},{"id":"b"}]}')

    def do_POST(self):
        received = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append((self.path, self.headers.get("Authorization"), received))
        model = received["model"]
        if model in ("401", "429", "500", "307") and self.path != "/leak":
            self._send(b'{"error":{"message":"SECRET-response"}}', int(model))
        elif model == "empty":
            self._send(b'{"choices":[{"message":{}}]}')
        elif model == "slow":
            self.server.release.wait(3)
            self._send(b'{"choices":[{"message":{"content":"late"}}]}')
        elif model == "plain":
            self._send(b'{"choices":[{"message":{"content":"OK"}}]}')
        elif model in ("coding-fixture", "legacy-json", "feature-rejected", "recover-empty", "recover-length"):
            if model == "legacy-json" and "response_format" in received:
                self._send(b'{"error":{"message":"unknown response_format SECRET-response"}}', 422)
                return
            if model == "feature-rejected":
                self._send(b'{"error":{"message":"invalid model SECRET-response"}}', 400)
                return
            if model == "recover-empty" and len(self.server.requests) == 1:
                self._send(b'{"choices":[{"message":{"content":"  "},"finish_reason":"stop"}]}')
                return
            if model == "recover-length" and len(self.server.requests) == 1:
                self._send(b'{"choices":[{"message":{"content":"partial"},"finish_reason":"length"}]}')
                return
            messages = received["messages"]
            try:
                info = json.loads(messages[-1]["content"])
            except ValueError:
                self._send(json.dumps({"choices":[{"message":{"content":"[[DEVMATE_EDIT_PROJECT]]"}}]}).encode())
                return
            facts = info["plan"]["evidence"]
            if not info["plan"]["steps"]:
                action = dict(action="plan", steps=["读文件", "修改返回值", "复查差异"],
                              criteria=[dict(title="按要求修正计算", requires="source")])
            elif not facts and not info["round"]:
                action = dict(action="read", files=["calc.py"])
            elif not info["round"]:
                action = {"action": "edit", "summary": "修改返回值",
                          "edits": [{"path": "calc.py", "old": "return 0", "new": "return 2"}]}
            elif info["verificationNeeded"]:
                action = dict(action="test")
            elif info["plan"]["reviewNeeded"]:
                action = dict(action="diff")
            else:
                action = dict(action="finish", summary="修改返回值并核对差异",
                              checks=[dict(id="A1", state="passed", evidence=list(facts))])
            self._send(json.dumps({"choices": [{"message": {"content": json.dumps(action)}}]}).encode())
        else:
            data = json.dumps({"choices": [{"delta": {"content": "两项\n- [ ] 扫码\n- [ ] 复核"}}]},
                              ensure_ascii=False)
            self._send(f"data: {data}\n\ndata: [DONE]\n\n".encode(), stream=True)


@unittest.skipUnless(sys.platform == "win32", "Application uses Windows DPAPI")
class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.base = f"http://127.0.0.1:{cls.server.server_port}/v1"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(2)

    def setUp(self):
        self.server.requests = []
        self.server.release = threading.Event()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.manager = _Manager()
        self.w = Workbench(self.folder, self.manager)
        self.models = self.w.models
        self.feedback, self.probes = [], []
        self.w.notice.connect(lambda kind, msg: self.feedback.append((kind, msg)))
        self.models.checked.connect(lambda *args: self.probes.append(args))
        self.secret = "fake-unit-credential"

    def until(self, predicate, seconds=5):
        limit = time.monotonic() + seconds
        while not predicate():
            self.app.processEvents()
            if time.monotonic() > limit:
                self.fail(f"Timed out. Feedback {self.feedback!r}")
            time.sleep(.005)

    def configure(self, name="a"):
        self.assertFalse(self.models.save("custom", self.base, name, self.secret, False))

    def test_window_authorization_is_specific_to_project_model_recipe_and_permission(self):
        self.configure()
        root = self.folder / "example"
        root.mkdir()
        self.manager.current = dict(self.manager.current, root=str(root))
        recipe = root / "test_rules.py"
        recipe.write_text("import unittest\n", encoding="utf-8")
        agent = self.w.agent
        self.addCleanup(agent.shutdown)

        def scan(route):
            agent.preferences(route)
            agent.inspect("")
            self.until(lambda: agent.scan.get("ready"))
            return agent.scan["trusted"]

        self.assertFalse(scan("read"))
        self.assertTrue(agent.rememberAccess(0, 1))
        self.assertTrue(scan("read"))
        self.assertFalse(scan("write"))
        self.assertTrue(agent.rememberAccess(0, 2))
        self.assertTrue(scan("write"))
        self.assertTrue(scan("review"))
        self.assertTrue(scan("test"))
        self.configure("different")
        self.assertFalse(scan("write"))
        self.configure()
        self.manager.current = dict(self.manager.current, id="second")
        self.assertFalse(scan("write"))
        self.manager.current = dict(self.manager.current, id="a")
        self.assertTrue(scan("write"))
        recipe.write_text("import unittest\n# different input\n", encoding="utf-8")
        self.assertFalse(scan("write"))
        self.assertTrue(agent.scan["changed"])
        agent.revokeAccess()
        self.assertFalse(agent.preferences("write")["saved"])
        self.assertEqual(self.server.requests, [])

    def test_local_edit_and_offline_slash_command_do_not_require_model_selection(self):
        root = self.folder/"local"
        root.mkdir()
        target = root/"login.html"
        target.write_text("<h1>您好，欢迎登录</h1>", encoding="utf-8")
        self.manager.current = dict(self.manager.current, root=str(root))
        agent = self.w.agent
        self.addCleanup(agent.shutdown)
        prompt = "将登录界面中的   您好，欢迎登录改成你好欢迎登录"
        self.assertEqual(self.w.command(prompt, "", False)["route"], "auto")
        self.assertFalse(self.w.command(prompt, "", False)["local"])
        command = self.w.command("/replace " + prompt, "", False)
        self.assertEqual(command["route"], "write")
        self.assertTrue(command["local"])
        self.assertTrue(self.w.command("/test", "", False)["local"])
        self.assertFalse(self.w.command("添加新功能", "", False)["local"])
        agent.inspect("")
        self.until(lambda: agent.scan.get("ready"))
        agent.start(prompt, "", "", 0, False, False, 2, "replace")
        self.until(lambda: not self.w.busy)
        self.assertEqual(target.read_text(encoding="utf-8"), "<h1>你好欢迎登录</h1>")
        row = self.w.item(self.w.history[0]["id"])
        self.assertEqual((row["agentCalls"], row["model"]), (0, "本地执行"))
        self.assertEqual(self.server.requests, [])

    def test_auto_tool_request_is_not_a_chat_answer_and_never_runs_a_chat_command(self):
        self.configure("slow")
        requested = []
        self.w.workspaceRequested.connect(requested.append)
        for skill in ("auto", "chat"):
            self.w.submit("plan", "给这一页加一行", "", "", False, False, skill)
            self.until(lambda: self.w._pending is not None)
            self.w._client.cancel()
            self.w._answer("[[DEVMATE_EDIT_PROJECT]]", "")
            if skill == "auto":
                self.assertFalse(self.w.history)
        self.server.release.set()
        self.assertEqual(requested, ["write"])
        self.assertEqual(len(self.w.history), 1)
        self.assertEqual(self.w.item(self.w.history[0]["id"])["skill"], "chat")

    def test_auto_keeps_the_same_attachment_folder_history_and_request(self):
        self.configure("coding-fixture")
        root = self.folder / "project"
        child = root / "Service"
        child.mkdir(parents=True)
        self.manager.current = dict(self.manager.current, root=str(root))
        target = child / "calc.py"
        target.write_bytes(b"def calc(): return 0\n")
        (root / "secret_other.py").write_text("outside_scope = 'DO_NOT_SEND'", encoding="utf-8")
        source = self.folder / "brief.md"
        source.write_text("把结果调整到二", encoding="utf-8")
        self.addCleanup(self.w.agent.shutdown)
        events, routes, previews = [], [], []
        self.w.busyChanged.connect(lambda: events.append(self.w.busy))
        self.w.previewChanged.connect(lambda: previews.append(self.w.preview))
        self.w.workspaceRequested.connect(routes.append)
        self.w.submit("plan", "照附件执行", str(source), "", True, True, "auto", "Service")
        self.until(lambda: not self.w.busy, 12)
        self.assertEqual(routes, ["write"])
        self.assertEqual(events, [True, False])
        self.assertNotIn("DEVMATE_EDIT_PROJECT", str(previews))
        self.assertEqual(target.read_bytes(), b"def calc(): return 2\n")
        submitted = [req[2]["messages"] for req in self.server.requests]
        self.assertNotIn("response_format", self.server.requests[0][2])
        self.assertTrue(all(payload["response_format"] == {"type":"json_object"}
                            for _, _, payload in self.server.requests[1:]))
        self.assertNotIn("calc.py", str(submitted[0]))
        self.assertNotIn("return 0", str(submitted[:2]))
        self.assertNotIn("DO_NOT_SEND", str(submitted))
        self.assertNotIn("secret_other", str(submitted))
        self.assertTrue(all("把结果调整到二" in str(msg) for msg in submitted))
        row = self.w.item(self.w.history[0]["id"])
        self.assertEqual(row["agentScope"], "Service")
        self.assertEqual(row["agentOutcome"], "completed")
        self.assertEqual(row["agentCalls"], len(submitted))
        self.assertEqual(row["agentChecks"][0]["state"], "passed")
        self.assertNotIn("把结果调整到二", self.w._path.read_text(encoding="utf-8"))
        self.assertNotIn("_auto", row)
        new = Workbench(self.folder, self.manager)
        self.assertEqual(new.item(row["id"])["agentChecks"], row["agentChecks"])

    def fixture_turn(self, model):
        self.configure(model)
        root = self.folder / "example"
        root.mkdir(exist_ok=True)
        path = root / "calc.py"
        path.write_bytes(b"def calc(): return 0\n")
        self.manager.current = dict(self.manager.current, root=str(root))
        self.addCleanup(self.w.agent.shutdown)
        self.w.agent.runTask("更新返回值", "", "", "write", "", "")
        self.until(lambda: not self.w.busy, 12)
        return path

    def test_incompatible_server_downgrade_is_scoped_to_that_model(self):
        path = self.fixture_turn("legacy-json")
        self.assertEqual(path.read_bytes(), b"def calc(): return 2\n")
        self.assertIn("response_format", self.server.requests[0][2])
        self.assertTrue(all("response_format" not in body for _, _, body in self.server.requests[1:]))
        first = self.w.item(self.w.history[0]["id"])
        self.assertEqual(first["agentCalls"], len(self.server.requests))
        self.assertNotIn("SECRET-response", str(first))
        position = len(self.server.requests)
        self.fixture_turn("coding-fixture")
        self.assertIn("response_format", self.server.requests[position][2])

    def test_generic_http_400_is_not_retried_as_a_format_error(self):
        path = self.fixture_turn("feature-rejected")
        self.assertEqual(path.read_bytes(), b"def calc(): return 0\n")
        self.assertEqual(len(self.server.requests),1)
        self.assertIn("HTTP 400",str(self.feedback))
        self.assertNotIn("SECRET-response",str(self.feedback))

    def test_structured_empty_and_truncated_replies_use_a_corrective_turn(self):
        for model in ("recover-empty", "recover-length"):
            with self.subTest(model=model):
                self.server.requests.clear()
                path = self.fixture_turn(model)
                self.assertEqual(path.read_bytes(), b"def calc(): return 2\n")
                row = self.w.item(self.w.history[0]["id"])
                self.assertEqual(row["agentFormatRetries"],1)
                self.assertEqual(row["agentOutcome"],"completed")
                self.assertIn("上次输出未执行",self.server.requests[1][2]["messages"][0]["content"])
                self.assertNotIn("上次输出未执行",self.server.requests[2][2]["messages"][0]["content"])
                self.assertTrue(all("response_format" in body for _,_,body in self.server.requests))

    def test_ordinary_project_reply_does_not_open_files_or_use_the_literal_shortcut(self):
        self.configure("plain")
        root = self.folder / "demo"
        root.mkdir()
        self.manager.current = dict(self.manager.current, root=str(root))
        page = root / "login.html"
        page.write_text("<h1>您好，欢迎登录</h1>", encoding="utf-8")
        self.w.submit("plan", "把登录页的您好，欢迎登录改成你好欢迎登录", "", "", True, True, "auto")
        self.until(lambda: not self.w.busy)
        self.assertEqual(len(self.server.requests), 1)
        self.assertNotIn("response_format", self.server.requests[0][2])
        self.assertNotIn("login.html", str(self.server.requests))
        self.assertNotIn("<h1>", str(self.server.requests))
        self.assertEqual(page.read_text(encoding="utf-8"), "<h1>您好，欢迎登录</h1>")
        row = self.w.item(self.w.history[0]["id"])
        self.assertEqual(row["answer"], "OK")
        self.assertNotIn("agentRun", row)
        self.assertNotIn("_auto", row)

    def test_changed_project_before_tool_handoff_aborts_without_access(self):
        self.configure("slow")
        root = self.folder / "demo"
        root.mkdir()
        self.manager.current = dict(self.manager.current, root=str(root))
        self.w.submit("plan", "再试一下", "", "", True, True, "auto")
        self.until(lambda: self.w._pending is not None)
        self.w._client.cancel()
        self.manager.current = dict(self.manager.current, id="different")
        self.w._answer("[[DEVMATE_EDIT_PROJECT]]", "")
        self.server.release.set()
        self.assertFalse(self.w.busy)
        self.assertFalse(self.w.agent.active)
        self.assertFalse(self.w.history)
        self.assertIn("已切换", self.feedback[-1][1])

    def test_probe_no_credentials_on_changed_host_and_no_history(self):
        self.configure()
        self.models.probe("custom", self.base, "", "", False, True)
        self.until(lambda: not self.models.checking)
        self.assertEqual(self.probes[-1][-1], ["a", "b"])
        self.assertEqual(self.server.requests[-1][:2], ("/v1/models", "Bearer " + self.secret))
        self.models.probe("custom", self.base + "/other", "plain", "", False, False)
        self.until(lambda: not self.models.checking)
        self.assertEqual(self.probes[-1][0], "success")
        path, key, data = self.server.requests[-1]
        self.assertEqual(path, "/v1/other/chat/completions")
        self.assertIsNone(key)
        self.assertNotIn("private", str(data))
        self.assertFalse(self.w.history)

    def test_streaming_disabled_in_profile_and_probe(self):
        args = ("custom", self.base, "plain", "", False)
        self.models.probe(*args, False, False)
        self.until(lambda: not self.models.checking)
        self.assertFalse(self.server.requests[-1][-1]["stream"])
        self.assertFalse(self.models.save(*args, False))
        new = Workbench(self.folder, self.manager)
        self.assertFalse(new.models.profile("custom")["stream"])
        new.submit("plan", "单次回复", "")
        self.until(lambda: not new.busy)
        self.assertFalse(self.server.requests[-1][-1]["stream"])
        self.assertEqual(new.item(new.history[0]["id"])["answer"], "OK")

    def test_encrypted_reload_clear_key_switch_forget_and_conflict(self):
        old = ModelSettings(self.folder, self.w)
        self.configure()
        self.assertTrue(old.save("custom", self.base, "conflict", "", False))
        raw = (self.folder / "ai-models.dat").read_bytes()
        self.assertNotIn(self.secret.encode(), raw)
        self.assertNotIn(self.base.encode(), raw)
        m = ModelSettings(self.folder, self.w)
        self.assertTrue(m.profile("custom")["hasKey"])
        self.assertNotIn(self.secret, str(m.profile("custom")) + str(m.choices))
        self.assertFalse(m.save("custom", self.base, "b", "", False))
        self.assertEqual(m.snapshot()["key"], self.secret)
        self.assertEqual([r["model"] for r in m.choices], ["b", "a"])
        m.select("custom", "a")
        self.assertEqual(m.model, "a")
        m.select("", "")
        self.assertFalse(m.active)
        self.assertFalse(m.save("custom", self.base, "b", "", True))
        self.assertFalse(m.profile("custom")["hasKey"])
        self.assertFalse(m.forget("custom"))
        self.assertFalse(ModelSettings(self.folder, self.w).choices)

    def test_stream_attachment_task_export_and_local_fallback_by_choice(self):
        self.configure()
        source = self.folder / "private-file.md"
        source.write_text("入库验收", encoding="utf-8")
        self.w.submit("brief", "整理", str(source))
        self.until(lambda: not self.w.busy)
        path, token, data = self.server.requests[-1]
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(token, "Bearer " + self.secret)
        self.assertTrue(data["stream"])
        self.assertEqual(data["model"], "a")
        self.assertIn("入库验收", data["messages"][-1]["content"])
        self.assertNotIn("private", str(data))
        self.assertEqual(len(self.w.history), 1)
        uid = self.w.history[0]["id"]
        self.assertEqual(self.w.explanation(uid), "两项")
        row = self.w.toggle(uid, 1)
        self.assertEqual(markdown(row), "两项\n- [ ] 扫码\n- [x] 复核\n")
        self.assertNotIn(self.secret, (self.folder / "workbench.json").read_text(encoding="utf-8"))
        after = Workbench(self.folder, self.manager)
        self.assertEqual(after.item(uid)["steps"], ["扫码", "复核"])
        after.models.select("", "")
        after.submit("plan", "离线", "")
        self.until(lambda: not after.busy)
        self.assertEqual(len(self.server.requests), 1)
        self.assertEqual(len(after.history), 2)

    def test_http_errors_and_redirects_never_commit(self):
        for name in ("307", "401", "429", "500", "empty"):
            self.configure(name)
            self.w.submit("plan", "检查错误", "")
            self.until(lambda: not self.w.busy)
            kind, msg = self.feedback[-1]
            self.assertEqual(kind, "error")
            self.assertNotIn("SECRET", msg)
            self.assertNotIn(self.secret, msg)
            if name.isdigit():
                self.assertIn(name, msg)
        self.assertEqual(len(self.server.requests), 5)
        self.assertEqual(self.w.history, [])

    def test_followup_uses_full_thread_and_not_unretained_documents(self):
        self.configure("plain")
        doc = self.folder / "sample.md"
        doc.write_text("仅首轮的附件", encoding="utf-8")
        self.w.submit("brief", "原始问题", str(doc))
        self.until(lambda: not self.w.busy)
        first = self.w.history[0]["id"]
        doc.unlink()
        self.w.submit("plan", "本轮补充", "", first)
        self.until(lambda: not self.w.busy)
        sent = self.server.requests[-1][2]["messages"]
        self.assertIn("原始问题", sent[1]["content"])
        self.assertNotIn("仅首轮的附件", str(sent))
        self.assertEqual([m["content"] for m in sent[2:]], ["OK", "本轮补充"])
        self.assertEqual([m["role"] for m in sent], ["system", "user", "assistant", "user"])
        second = self.w.history[0]["id"]
        self.assertEqual(self.w.item(second)["previousId"], first)
        self.w.submit("plan", "第三问", "", second)
        self.until(lambda: not self.w.busy)
        final = self.server.requests[-1][2]["messages"]
        self.assertIn("原始问题", final[1]["content"])
        self.assertEqual([m["content"] for m in final[2:]], ["OK", "本轮补充", "OK", "第三问"])
        self.assertEqual(len(self.w.history), 1)
        self.assertEqual(self.w.history[0]["count"], 3)
        self.assertEqual(self.w.history[0]["title"], "原始问题")
        self.manager.current = dict(self.manager.current, id="other")
        self.w.submit("plan", "不跨项目", "", first)
        self.assertFalse(self.w.busy)
        self.assertEqual(len(self.server.requests), 3)

    def test_direct_agent_runs_from_first_turn_scoped_trace_and_undo(self):
        self.configure("coding-fixture")
        root = self.folder / "project"
        child = root / "Service"
        child.mkdir(parents=True)
        self.manager.current = dict(self.manager.current, root=str(root))
        path = child / "calc.py"
        path.write_bytes(b"def calc(): return 0\n")
        outside = root / "calc.py"
        outside.write_bytes(b"def outside(): return 0\n")
        attachment = self.folder / "outline.md"
        attachment.write_text("输入目标为二", encoding="utf8")
        agent = self.w.agent
        self.addCleanup(agent.shutdown)
        dialogs, traces = [], []
        agent.showReport.connect(dialogs.append)
        agent.traceReady.connect(lambda k, items: traces.append((k,items)))
        self.assertEqual(agent.access, "full")
        agent.runTask("更新返回值", str(attachment), "", "write", "", "Service")
        self.until(lambda: not self.w.busy)
        self.assertFalse(dialogs)
        self.assertFalse(agent.reviewing)
        self.assertFalse(agent.scan)
        self.assertEqual(path.read_bytes(), b"def calc(): return 2\n")
        self.assertEqual(outside.read_bytes(), b"def outside(): return 0\n")
        self.assertNotIn("outside()", str(self.server.requests))
        self.assertIn("输入目标为二", str(self.server.requests))
        self.assertNotIn("输入目标为二", self.w._path.read_text(encoding="utf8"))
        key = self.w.history[0]["id"]
        self.assertEqual(self.w.item(key)["agentAdded"], 1)
        self.assertNotIn("events", self.w.item(key))
        agent.loadTrace(key)
        self.until(lambda: bool(traces))
        self.assertEqual(traces[0][0], key)
        self.assertTrue(any(r["title"]=="已写入修改" for r in traces[0][1]))
        agent.undoRun(key)
        self.until(lambda: not agent.loading)
        self.assertEqual(path.read_bytes(), b"def calc(): return 0\n")

    def test_readonly_policy_applies_on_worker_and_blocks_test(self):
        self.configure("coding-fixture")
        root = self.folder / "project"
        root.mkdir()
        path = root / "calc.py"
        path.write_bytes(b"def calc(): return 0\n")
        self.manager.current = dict(self.manager.current, root=str(root))
        agent = self.w.agent
        self.addCleanup(agent.shutdown)
        agent.setAccess("read")
        agent.runTask("更新返回值", "", "", "write", "", "")
        self.until(lambda: not self.w.busy)
        self.assertEqual(path.read_bytes(), b"def calc(): return 0\n")
        self.assertIn("只读", self.feedback[-1][1])
        agent.runTask("", "", "", "test", "test", "")
        self.assertFalse(self.w.busy)
        self.assertIn("只读", self.feedback[-1][1])
        self.manager.current = dict(self.manager.current, id="other")
        self.assertEqual(agent.access, "full")
        self.manager.current = dict(self.manager.current, id="a")
        self.assertEqual(agent.access, "read")

    def test_coding_review_keeps_worktree_until_granted_and_undo_survives_restart(self):
        self.configure("coding-fixture")
        root = self.folder / "project"
        root.mkdir()
        self.manager.current = dict(self.manager.current, root=str(root))
        path = root / "calc.py"
        path.write_bytes(b"def calc(): return 0\n")
        (root / ".env").write_text("fixture_key=NOT_FOR_MODEL")
        agent = self.w.agent
        self.addCleanup(agent.shutdown)
        agent.inspect("")
        self.until(lambda: agent.scan.get("ready"))
        index = next(i for i, t in enumerate(agent.scan["tests"]) if not t["commands"])
        agent.start("更新返回值", "", "", index, False, True, 2)
        self.until(lambda: agent.reviewing)
        self.assertNotIn("NOT_FOR_MODEL", str(self.server.requests))
        self.assertNotIn(str(root), str(self.server.requests))
        self.assertIn("return 0", str(self.server.requests))
        self.assertEqual(path.read_bytes(), b"def calc(): return 0\n")
        agent.decide(True)
        self.until(lambda: not self.w.busy)
        self.assertEqual(path.read_bytes(), b"def calc(): return 2\n")
        new = Workbench(self.folder, self.manager)
        key = new.history[0]["id"]
        self.assertEqual(new.item(key)["agentStatus"], "已修改 · 未运行测试")
        new.agent.inspectRun(key, False)
        self.until(lambda: not new.agent.loading)
        self.assertEqual(new.agent.report["files"][0]["path"], "calc.py")
        new.agent.undo()
        self.until(lambda: not new.agent.loading)
        self.assertEqual(path.read_bytes(), b"def calc(): return 0\n")
        self.assertEqual(new.item(key)["agentStatus"], "已撤回修改")
        self.assertTrue(new.removeConversation(key))
        self.assertFalse(list((self.folder / "agent-runs").rglob("*.dat")))

    def test_coding_requires_current_scan_and_cannot_follow_project_switch(self):
        self.configure("coding-fixture")
        root = self.folder / "project"
        root.mkdir()
        self.manager.current = dict(self.manager.current, root=str(root))
        agent = self.w.agent
        self.addCleanup(agent.shutdown)
        agent.inspect("")
        self.until(lambda: agent.scan.get("ready"))
        self.manager.current = dict(self.manager.current, id="other")
        agent.start("测试项目隔离", "", "", 0, False, False, 1)
        self.assertFalse(self.w.busy)
        self.assertFalse(self.server.requests)
        self.assertIn("已切换", self.feedback[-1][-1])

    def test_sidebar_edits_survive_reload_and_never_change_the_sent_prompt(self):
        self.configure("plain")
        self.manager.sidebarProfiles = [dict(id="a", index=0, name="改名的项目", linked=True, draft=False)]
        self.w.submit("plan", "初始需求", "")
        self.until(lambda: not self.w.busy)
        first = self.w.history[0]["id"]
        self.assertFalse(self.w.renameThread(first, "   "))
        self.assertFalse(self.w.renameThread(first, "x" * 101))
        self.assertTrue(self.w.renameThread(first, "  收藏的清单  "))
        self.assertTrue(self.w.setPinned(first, True))
        self.w.submit("plan", "补充要求", "", first)
        self.until(lambda: not self.w.busy)
        second = self.w.history[0]["id"]
        self.assertFalse(self.w.removeConversation(first))
        self.assertNotIn("收藏的清单", str(self.server.requests[-1][2]["messages"]))
        self.assertEqual(self.w.history[0]["project"], "改名的项目")
        self.assertEqual(self.w.item(first)["project"], "演示")
        self.assertEqual(self.w.matching("收藏"), [second])
        self.assertEqual(self.w.matching("改名"), [second])
        reopened = Workbench(self.folder, self.manager)
        row = reopened.projectGroups[0]["rows"][0]
        self.assertEqual(row["title"], "收藏的清单")
        self.assertTrue(row["pinned"])
        self.assertEqual(row["count"], 2)
        self.assertTrue(reopened.setPinned(second, False))
        self.assertEqual(reopened.removeTurn(second, second), {"ok": True, "id": first})
        restored = Workbench(self.folder, self.manager)
        self.assertFalse(restored.threadInfo(first)["pinned"])
        self.assertEqual(restored.threadInfo(first)["title"], "收藏的清单")
        self.assertEqual(restored.item(first)["prompt"], "初始需求")
        self.assertTrue(restored.removeConversation(first))
        self.assertFalse(Workbench(self.folder, self.manager).history)

    def test_reopen_document_thread_and_continue_after_switch(self):
        self.configure("plain")
        doc = self.folder / "private.md"
        doc.write_text("资料代号乙九", encoding="utf-8")
        self.w.submit("brief", "拆解", str(doc), "", True, True)
        self.until(lambda: not self.w.busy)
        first = self.w.history[0]["id"]
        doc.unlink()
        self.assertNotIn("资料代号乙九", (self.folder / "workbench.json").read_text(encoding="utf-8"))
        self.w.submit("plan", "无关对话", "")
        self.until(lambda: not self.w.busy)
        self.assertNotIn("资料代号乙九", str(self.server.requests[-1]))
        another = Workbench(self.folder, self.manager)
        self.assertEqual(len(another.history), 2)
        another.submit("plan", "代号是什么", "", first)
        self.until(lambda: not another.busy)
        self.assertEqual(len(another.history), 2)
        current = another.history[0]["id"]
        payload = self.server.requests[-1][2]["messages"]
        self.assertIn("资料代号乙九", payload[1]["content"])
        self.assertNotIn("无关对话", str(payload))
        self.assertNotIn("private.md", str(payload))
        self.assertEqual(another.matching("代号是什么"), [current])
        self.assertTrue(another.conversation(current)[0]["remembered"])
        self.assertNotIn("material", another.conversation(current)[0])
        self.assertTrue(another.removeConversation(current))
        self.assertEqual(len(another.history), 1)
        self.assertEqual(another.history[0]["title"], "无关对话")
        self.assertFalse(another.item(first))

    def test_endpoint_change_requires_confirmation(self):
        self.configure("plain")
        self.w.submit("plan", "仅当前对话", "")
        self.until(lambda: not self.w.busy)
        first = self.w.history[0]["id"]
        self.assertFalse(self.w.changedService(first))
        self.assertFalse(self.models.save("custom", self.base+"/new", "plain", "", False))
        self.assertTrue(self.w.changedService(first))
        self.w.submit("plan", "下一问", "", first)
        self.assertFalse(self.w.busy)
        self.assertEqual(len(self.server.requests), 1)
        self.w.submit("plan", "下一问", "", first, True, False)
        self.until(lambda: not self.w.busy)
        self.assertEqual(len(self.server.requests), 2)
        self.assertEqual(self.w.history[0]["count"], 2)
        self.assertFalse(self.w.changedService(self.w.history[0]["id"]))

    def test_cancel_and_error_do_not_append_to_chat(self):
        self.configure("plain")
        self.w.submit("plan", "已完成", "")
        self.until(lambda: not self.w.busy)
        first = self.w.history[0]["id"]
        self.configure("slow")
        self.w.submit("plan", "已取消", "", first)
        self.until(lambda: len(self.server.requests) == 2)
        self.w.cancel()
        self.server.release.set()
        self.configure("500")
        self.w.submit("plan", "接口失败", "", first)
        self.until(lambda: not self.w.busy)
        self.assertEqual(self.w.history[0]["id"], first)
        self.configure("plain")
        self.w.submit("plan", "重发", "", first)
        self.until(lambda: not self.w.busy)
        request = self.server.requests[-1][2]["messages"]
        self.assertEqual([m["content"] for m in request[1:]], ["已完成", "OK", "重发"])

    def test_stop_network_timeout_and_retry(self):
        self.configure("slow")
        self.w.submit("plan", "取消", "")
        self.until(lambda: self.server.requests)
        self.w.cancel()
        self.assertFalse(self.w.busy)
        self.assertFalse(self.w.history)
        self.w.submit("plan", "超时", "")
        self.until(lambda: len(self.server.requests) == 2)
        self.w._client._limit.start(30)
        self.until(lambda: not self.w.busy)
        self.assertIn("超时", self.feedback[-1][1])
        self.server.release.set()
        self.configure("plain")
        self.w.submit("plan", "重试", "")
        self.until(lambda: not self.w.busy)
        self.assertEqual(len(self.w.history), 1)
        self.assertEqual(self.w.item(self.w.history[0]["id"])["answer"], "OK")

    def test_live_progress_timing_idle_and_cancel(self):
        self.configure("slow")
        self.w.submit("plan", "等待", "")
        self.until(lambda: self.server.requests)
        self.assertEqual(self.w.progressText, "已等待")
        self.assertTrue(self.w._ticker.isActive())
        self.w._elapsed = 63
        self.assertEqual(self.w.progressText, "已等待")
        self.w._elapsed = 0
        self.w._preview("写到一半\n```python\nabc")
        self.assertEqual(self.w.progressText, "正在生成回复")
        self.assertEqual(self.w.previewBody["count"], 0)
        self.assertEqual(self.w.previewBody["parts"][-1]["kind"], "code")
        self.w.cancel()
        self.server.release.set()
        self.assertFalse(self.w._ticker.isActive())
        self.assertEqual((self.w.elapsedSeconds, self.w.progressText, self.w.preview), (0, "", ""))
        self.assertFalse(self.w.history)

    def test_duration_and_model_file_guidance_survive_reload(self):
        self.configure("plain")
        self.w.submit("plan", "整理成一份 PDF 文件", "")
        self.until(lambda: not self.w.busy)
        self.assertIn("filename=", self.server.requests[0][2]["messages"][0]["content"])
        new = Workbench(self.folder, self.manager)
        record = new.conversation(new.history[0]["id"])[0]
        self.assertGreaterEqual(record["durationMs"], 0)
        self.assertEqual(record["body"]["parts"][-1]["filename"], "回复.pdf")
        self.assertFalse(new.progressText)

    def test_save_file_uses_stored_answer_and_explicit_destination(self):
        row = task_info(self.manager.current, "plan", "生成文件", "", "")
        row.update(answer='```js filename="../../demo.js"\n  x = 1\n```')
        self.assertTrue(self.w._commit([row]))
        target = self.folder / "chosen.js"
        with patch("workbench.QFileDialog.getSaveFileName", return_value=("", "")):
            self.assertFalse(self.w.saveReplyFile(row["id"], 0))
        self.assertFalse(target.exists())
        with patch("workbench.QFileDialog.getSaveFileName", return_value=(str(target), "")) as choose:
            self.assertTrue(self.w.saveReplyFile(row["id"], 0))
            self.assertEqual(choose.call_args.args[2], "demo.js")
            self.assertFalse(self.w.saveReplyFile(row["id"], 42))
            self.assertFalse(self.w.saveReplyFile("unknown", 0))
            self.assertEqual(choose.call_count, 1)
        self.assertEqual(target.read_bytes(), b"  x = 1\n")

    def test_stop_during_file_read_then_send_new_task(self):
        self.configure("plain")
        release = threading.Event()
        with patch("workbench.read_brief", side_effect=lambda _: release.wait(3) and "旧资料"):
            self.w.submit("brief", "", "sample.md")
            self.w.cancel()
            self.w.submit("plan", "新任务", "")
            release.set()
            self.until(lambda: not self.w.busy)
        self.assertEqual(len(self.server.requests), 1)
        self.assertNotIn("旧资料", str(self.server.requests))
        self.assertEqual(self.w.history[0]["title"], "新任务")


if __name__ == "__main__":
    unittest.main()
