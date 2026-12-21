"""Protocol and test discovery regressions, isolated from configured providers."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from agent_protocol import InvalidAction, action_from
from agent_tests import Recipe, execute
from agent_verification import diagnostic, jest_report, jest_signature, verification_feedback
from agent_workspace import Project
from ai_client import ChatResponse, AgentReplyIssue


class ActionProtocol(unittest.TestCase):
    def test_normalize_only_unambiguous_layout(self):
        payload = '\ufeff\x60\x60\x60JSON\n{"action":"edit","edits":[{"old":"a\nb","new":"c\td",},],}\n\x60\x60\x60'
        self.assertEqual(action_from(payload)["edits"], [dict(old="a\nb", new="c\td")])
        raw = '{"action":"read","files":["foo.py", ], }'
        self.assertEqual(action_from(raw), dict(action="read", files=["foo.py"]))
        original = dict(action="edit", edits=[dict(old='",]\\\\', new='abc,} 中文\n"\\')])
        self.assertEqual(action_from(json.dumps(original)), original)

    def test_ambiguous_or_incomplete_actions_are_never_salvaged(self):
        examples = ('{"action":"test"}{"action":"read"}', '示例 {"action":"test"}',
                    '\x60\x60\x60json\n{"action":"test"}\n\x60\x60\x60\n执行完毕',
                    '{"action":"edit","action":"test"}', '{"action":"edit","edits":[{"old":"a","old":"b"}]}',
                    '{"action":"test","commands":[,]}', '{"action":"edit","edits":[',
                    '["edit"]', '{"action":null}', '{"action":""}', '{}',
                    '{"action":"read","offset":NaN}', '{"action":"read","offset":1e999}',
                    r'{"action":"edit","new":"\ud83e"}', '""', None)
        for raw in examples:
            with self.subTest(raw=raw), self.assertRaises(InvalidAction):
                action_from(raw)

    def test_output_issue_is_distinct_from_a_transport_failure(self):
        for stream in (True, False):
            for content, reason, expected in (("  ", "stop", AgentReplyIssue.EMPTY),
                                              ('{"action":"test"}', "length", AgentReplyIssue.TRUNCATED)):
                decoder = ChatResponse(agent=True)
                body = json.dumps({"choices": [{"message":{"content":content}, "finish_reason":reason}]}).encode()
                decoder.feed((b"data: "+body+b"\n\ndata: [DONE]\n\n") if stream else body, stream)
                self.assertIs(decoder.result(), expected)
                with self.assertRaises(InvalidAction):
                    action_from(expected)
        broken = ChatResponse(agent=True)
        broken.feed(b'data: {"choices":[{"delta":{"content":"{}"}}]}\n\n',True)
        with self.assertRaisesRegex(ValueError, "连接中断"):
            broken.result()

    def test_structured_content_is_not_changed_by_reasoning_filter(self):
        payload = dict(action="edit", edits=[dict(old="<think>keep</think>", new="<strong>正文</strong>")])
        answer = "<think>hidden</think>  " + json.dumps(payload)
        decoder = ChatResponse(agent=True)
        decoder.feed(json.dumps({"choices":[{"message":{"reasoning_content":"private","content":answer}}]}).encode())
        self.assertEqual(action_from(decoder.result()), payload)

    def test_error_does_not_quote_model_or_key(self):
        for value in ('{"action": "SECRET', 'SECRET {"action":"read"}', '{"action":"read"} SECRET'):
            with self.assertRaises(InvalidAction) as exc:
                action_from(value)
            self.assertNotIn("SECRET",str(exc.exception))


class SuiteDiscovery(unittest.TestCase):
    def fixture(self):
        log = "".join(f"FAIL tests/cli-{i}.test.js\n  ● Test suite failed to run\n"
                      "    Your test suite must contain at least one test.\n" for i in range(7))
        log += ("FAIL src/client/spec.js\n  ● Test suite failed to run\n"
                "    Cannot find module '~lab/price' from 'spec.js'\n"
                "Test Suites: 8 failed, 8 total\nTests:       0 total\nSnapshots: 0 total\n")
        return dict(log=log, exitCode=1, passed=False, command="ui   ·   npm run test:unit",
                    cwd="ui", evidence="E2", problem="")

    def test_jest_zero_tests_and_actual_component_paths(self):
        row = self.fixture()
        files = {"ui/tests/cli-0.test.js","ui/src/client/spec.js","ui/package.json","ui/jest.config.js"}
        recipes = [Recipe("node tests/cli-0.test.js","ui",(),"ui/tests/cli-0.test.js")]
        result = verification_feedback(row, SimpleNamespace(files=files), recipes)
        self.assertEqual(result["jest"]["tests"], 0)
        self.assertEqual(result["jest"]["failedSuites"], 8)
        self.assertEqual(len(result["jest"]["emptySuites"]), 7)
        self.assertEqual(result["jest"]["moduleErrors"], [dict(suite="src/client/spec.js",module="~lab/price")])
        self.assertEqual(set(result["jest"]["readableFiles"]),files)
        self.assertEqual(result["jest"]["standaloneChecks"], [recipes[0].label])
        self.assertIn("实际运行 0 条用例", diagnostic(row))
        self.assertIn("7 个文件没有注册用例", diagnostic(row))
        self.assertTrue(jest_signature(row))

    def test_exit_zero_without_tests_does_not_pass(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root/"fixture.py").write_text("print('Tests:       0 total')\n", encoding="utf8")
            cmd = Recipe("fixture","",(sys.executable,"-I","-B","fixture.py"))
            row = execute(Project(root).scan(), cmd, None)
            self.assertEqual(row["exitCode"], 0)
            self.assertFalse(row["passed"])
            self.assertIn("没有检测到",row["problem"])

    def test_failed_assertions_are_not_reported_as_empty_suites(self):
        row = self.fixture()
        row["log"] = "FAIL ui/test.js\nTest Suites: 1 failed, 1 total\nTests: 1 failed, 10 passed, 11 total\n"
        self.assertEqual(jest_report(row)["tests"],11)
        self.assertEqual(jest_report(row)["emptySuites"],[])
        self.assertNotIn("0 条用例",diagnostic(row))
        self.assertFalse(jest_report(dict(row,passed=True)))
        self.assertFalse(jest_report(dict(row,log="ordinary failure\n")))
