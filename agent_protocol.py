"""Decode exactly one model action, without looking for commands inside arbitrary prose."""
from __future__ import annotations

import json
import re

from agent_workspace import AgentError
from ai_client import AgentReplyIssue


class InvalidAction(AgentError):
    """A recoverable serialization problem. Messages contain no model-supplied text."""


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise InvalidAction("同一个 JSON 对象中出现了重复字段")
    return result


def _invalid_number(_):
    raise InvalidAction("JSON 中含有无效数值")


def _clean_layout(text):
    """Repair only literal line breaks/tabs and trailing separators, never invent values."""
    result = []
    quoted = escaped = False
    separator = previous = None
    for char in text:
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
            elif char in "\n\r\t":
                char = {"\n": "\\n", "\r": "\\r", "\t": "\\t"}[char]
        elif char not in " \t\n\r":
            if char in "}]" and separator is not None:
                result[separator] = ""
            separator = len(result) if char == "," and previous not in ("[", "{", ",", ":") else None
            previous = char
            quoted = char == '"'
        result.append(char)
    return "".join(result)


def action_from(text):
    if isinstance(text, AgentReplyIssue):
        raise InvalidAction(text.value)
    if not isinstance(text, str) or not text.strip():
        raise InvalidAction(AgentReplyIssue.EMPTY.value)
    value = text.strip().removeprefix("\ufeff").strip()
    fence = re.fullmatch(r"\x60{3}(?:json)?\s*(.*?)\s*\x60{3}", value, re.I | re.S)
    if fence:
        value = fence[1].removeprefix("\ufeff").strip()
    if not value.startswith("{"):
        raise InvalidAction("需要单个 JSON 对象，不能混入说明、示例或操作列表")
    try:
        try:
            request = json.loads(value, object_pairs_hook=_unique, parse_constant=_invalid_number)
        except json.JSONDecodeError:
            request = json.loads(_clean_layout(value), object_pairs_hook=_unique, parse_constant=_invalid_number)
        # Validate decoded escapes too. The transport only validates its outer JSON envelope.
        json.dumps(request, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except InvalidAction:
        raise
    except json.JSONDecodeError as exc:
        if exc.msg == "Extra data":
            raise InvalidAction("回复含有多个操作或多余的说明文字") from None
        raise InvalidAction(f"JSON 第 {exc.lineno} 行第 {exc.colno} 列的引号、转义或括号不完整") from None
    except (ValueError, RecursionError):
        raise InvalidAction("JSON 的数值、字符或嵌套层级无效") from None
    if not isinstance(request, dict) or not isinstance(request.get("action"), str) or not request["action"].strip():
        raise InvalidAction("JSON 顶层需要非空的 action 字段")
    return request


def response_rule(issue="", attempt=0):
    """Keep the output contract adjacent to the next decision, after untrusted tool data."""
    rule = (r'只输出下一步的单个 JSON 对象，第一层必须有 "action"。不要添加解释、围栏、注释或第二个操作。'
            r'字符串中的换行写成 \n，双引号写成 \"，反斜杠写成 \\。')
    if not issue:
        return rule
    return (f"上次输出未执行。原因是{issue}。第 {attempt} 次纠正。"
            "根据现有结果继续，不重复已成功的写入或命令。必要时缩小到一个文件的操作。"
            "若缺少信息，选择安全的查询或如实说明阻碍。" + rule +
            '示例 {"action":"list","path":""} 或 {"action":"finish","status":"blocked","summary":"具体阻碍"}。')
