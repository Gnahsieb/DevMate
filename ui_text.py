"""Locate a requested UI literal locally without a model call or direct writes."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

from agent_workspace import AgentError, REDACTED, check_cancel, digest, is_manifest, is_test, safe_text, text_of


_UI = frozenset((".vue .uvue .jsx .tsx .html .htm .js .ts .mjs .cjs .json .qml .xaml "
                 ".razor .cshtml .svelte .dart .swift .wxml .xml .cs .kt .java .php .py").split())
LOGIN_PATH = re.compile(r"log[-_]?in|sign[-_]?in|登录|登入", re.I)
LANG_PATH = re.compile(r"(?:^|[/_.-])(?:lang(?:uage)?s?|locales?|i18n|zh|zhcn|strings|messages)(?:[/_.-]|$)", re.I)
_CONTEXT = re.compile(r"^(?:请(?:你)?\s*)?(?:帮我\s*)?(?:直接|麻烦)?\s*(?:将|把)\s*"
                      r"(?:(?P<where>(?:(?:前端|网页端|手机端|移动端|PC端|Web端|App端|看板)\s*)?"
                      r"(?:登录|登入)(?:界面|页面|页|窗口|框))\s*(?:中|里|上)?的?\s*"
                      r"(?:(?:欢迎语|提示语|文[字案]|标题)\s*(?:从|[：:])\s*)?)?"
                      r"(?P<old>.+?)\s*(?:修改[成为]|改[成为]|替换[成为]|换[成为]|变[成为])\s*(?P<new>.+)$", re.I)
_QUOTES = {'"': '"', "'": "'", '“': '”', '「': '」', '‘': '’', '\x60': '\x60'}
_LITERAL = re.compile(r"[\u3400-\u9fffA-Za-z0-9，,。？?！!：:、（）()· /_+\-]{1,80}")


def _unquote(text):
    text = text.strip()
    if len(text) >= 2 and _QUOTES.get(text[0]) == text[-1]:
        return text[1:-1], True
    return text, False


@dataclass(frozen=True)
class Replacement:
    old: str
    new: str
    location: str


def replacement(prompt):
    line = prompt.strip()
    if len(line) > 220 or "\n" in line:
        return None
    match = _CONTEXT.fullmatch(line)
    if not match:
        return None
    source, quoted = _unquote(match["old"])
    target, explicit = _unquote(match["new"].removesuffix("。"))
    location = match["where"] or ""
    if not (location or (quoted and explicit)):
        return None
    if not all(_LITERAL.fullmatch(s) and s.strip() == s for s in (source, target)):
        return None
    if not re.search(r"[\u3400-\u9fff]", source) or source == target:
        return None
    # Multi-step or conditional instructions must go to the normal coding loop.
    if not explicit and re.search(r"并|同时|然后|不用|不要|如果|顺便|测试|运行|再把|改成|替换|[？?]|"
                                  r"其他|其它|只改|别动|不要|差异|确认后|看一下|试试|就好|即可", target):
        return None
    return Replacement(source, target, location)


def _markup_value(text, first, last, path):
    """Require a complete displayed text node or a string literal, never an identifier."""
    left = text[:first].rstrip()
    right = text[last:].lstrip()
    if not left or not right:
        return False
    line = left.rsplit("\n", 1)[-1].lstrip()
    if line.startswith(("//", "/*", "*", "<!--", "#")) or "<!--" in line:
        return False
    if left.rfind("<!--") > left.rfind("-->") or left.rfind("/*") > left.rfind("*/"):
        return False
    if left[-1] == ">" and right[0] == "<":
        return True
    if left[-1] not in "\"'\x60" or left[-1] != right[0] or right[1:].lstrip().startswith(":"):
        return False
    if Path(path).suffix.lower() == ".json":
        return bool(LANG_PATH.search(path) or LOGIN_PATH.search(path) or LOGIN_PATH.search(line))
    return True


def _component(where, name):
    if re.match(r"(前端|网页端|PC端|Web端)", where, re.I):
        return bool(re.search(r"(?:^|/)(?:web|front(?:end)?|pc)(?:/|$)", name, re.I))
    if re.match(r"(手机端|移动端|App端)", where, re.I):
        return bool(re.search(r"(?:^|/)(?:app|mobile|uni-app)(?:/|$)", name, re.I))
    if where.startswith("看板"):
        return bool(re.search(r"(?:^|/)(?:kanban|看板)(?:/|$)", name, re.I))
    return True


def locate(tools, request):
    """Find a unique literal across all eligible UI sources, including layout variations."""
    words = re.split(r"(\s*[,，]\s*|[ \t]+)", request.old)
    expr = re.compile("".join(re.escape(w) if not i % 2 else
                              r"[ \t]*[,，][ \t]*" if w.strip() else r"[ \t]+"
                              for i, w in enumerate(words)))
    hits, already, nearby = [], [], []
    budget = 128 * 1024 * 1024
    partial = tools.project.cutoff
    count = 0
    for name in tools.ranked:
        check_cancel(tools.cancel)
        scoped = tools.project.prefix + name
        if (Path(name).suffix.lower() not in _UI or is_test(name) or is_manifest(name)
                or not _component(request.location, scoped)):
            continue
        if budget < tools.project.files[name]:
            partial = True
            break
        relevant = not request.location or LOGIN_PATH.search(scoped) or LANG_PATH.search(scoped)
        try:
            data = tools.project.raw(name)
        except AgentError:
            if relevant:
                partial = True
            continue
        budget -= len(data)
        count += 1
        text = text_of(data)
        if "-----BEGIN " in text:
            continue
        if not relevant:
            # A login view can be named e.g. auth/index.vue or pages/entry.vue. An
            # isolated greeting on an unrelated page only counts as a possible lead.
            if not LOGIN_PATH.search(text.replace(request.old, "").replace(request.new, "")):
                found = expr.search(text)
                if found and len(nearby) < 5:
                    nearby.append((name, text.count("\n", 0, found.start()) + 1))
                continue
        for found in expr.finditer(text):
            start, end = found.span()
            line = text.count("\n", 0, start) + 1
            next_line = text.find("\n", end)
            raw_line = text[text.rfind("\n", 0, start)+1:next_line if next_line != -1 else None]
            if REDACTED in safe_text(raw_line, tools.project.base):
                continue
            if _markup_value(text, start, end, scoped):
                hits.append((name, line, found[0], digest(data)))
            elif len(nearby) < 5:
                nearby.append((name, line))
            if len(hits) >= 8:
                return hits, already, nearby, count, partial
        if not hits and request.new in text:
            index = text.index(request.new)
            if _markup_value(text, index, index + len(request.new), scoped):
                already.append((name, text.count("\n", 0, index) + 1))
        if len(nearby) < 5 and LOGIN_PATH.search(scoped) and not expr.search(text):
            fragment = next((w.strip() for w in reversed(words) if len(w.strip()) >= 2), "")
            if fragment and fragment in text:
                nearby.append((name, text.count("\n", 0, text.index(fragment)) + 1))
    return hits, already, nearby, count, partial
