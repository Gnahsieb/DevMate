"""Reconstruct one chat from its own linked exchanges, including pre-chat history."""

import base64
import binascii
import html
import re
import uuid
from hashlib import sha256

from answer_steps import with_progress
from model_settings import PRESETS, _crypt


# Character budget, not a claim about the context length of a particular model.
# Preserve the current prompt in full, then take the newest complete pairs that fit.
HISTORY_CHARS = 96_000


_INLINE = re.compile(
    r"\x60([^\x60]+)\x60|\*\*([^*]+)\*\*|~~([^~]+)~~"
    r"|(?<!!)\[([^\[\]]{1,256})\]\((https?://[^\s<>\"'()\\]{1,2048})\)"
)


def inline(line):
    """Allow explicit web links but no local file handlers, embedded images or raw HTML."""
    pieces, pos = [], 0
    for match in _INLINE.finditer(line):
        pieces.append(html.escape(line[pos:match.start()], quote=False))
        if match[4]:
            url = html.escape(match[5], quote=True)
            pieces.append(f'<a href="{url}">{html.escape(match[4])}</a>')
        else:
            tag = ("code", "b", "s")[match.lastindex - 1]
            value = html.escape(match[match.lastindex], quote=False)
            pieces.append(f"<{tag}>{value}</{tag}>")
        pos = match.end()
    pieces.append(html.escape(line[pos:], quote=False))
    return "".join(pieces)


def display_html(text):
    """A small, local-only Markdown subset. No model-supplied tags or remote images."""
    parts = []
    fence = ""
    for line in text.splitlines():
        mark = re.match(r"^ {0,3}(\x60{3,}|~{3,})", line)
        if mark and (not fence or mark[1].startswith(fence)):
            fence = "" if fence else mark[1]
            continue
        if fence:
            code = html.escape(line.expandtabs(4), quote=False).replace(" ", "&nbsp;")
            parts.append("<code>" + code + "</code>")
        elif (heading := re.match(r"^(#{1,6})\s+(.+)", line)):
            size = max(16, 22 - 2 * len(heading[1]))
            parts.append(f'<span style="font-size:{size}px"><b>' + inline(heading[2]) + "</b></span>")
        else:
            parts.append(inline(re.sub(r"^(\s*)[-*+]\s+", r"\1•  ", line)))
    return '<p style="margin:0; line-height:145%">' + "<br/>".join(parts) + "</p>"


def endpoint_id(address):
    return sha256(address.rstrip("/").encode("utf-8")).hexdigest()


def same_service(row, config):
    if row.get("serviceId"):
        return row["serviceId"] == endpoint_id(config["base"])
    # Old data had a provider label but no endpoint. Custom gateways need consent.
    return any(label == row.get("provider") and base and base == config["base"]
               for label, base, _ in PRESETS.values())


def protect_material(text):
    try:
        return base64.b64encode(_crypt(text.encode("utf-8"), True)).decode("ascii")
    except (OSError, AttributeError, UnicodeError):
        raise ValueError("无法加密保存附件正文，请取消勾选保留正文后重试") from None


def _material(row):
    blob = row.get("material")
    if not blob:
        return ""
    try:
        return _crypt(base64.b64decode(blob, validate=True), False).decode("utf-8")
    except (OSError, AttributeError, ValueError, binascii.Error):
        raise ValueError("无法解密本对话早前的资料，请在原 Windows 账号下打开，或新建对话") from None


def prior_prompt(row):
    prompt = row["prompt"] or {
        "brief": "请拆解需求。", "guide": "请起草协作说明。",
        "inspect": "请检查项目。", "plan": "请根据资料规划任务。"
    }[row["mode"]]
    material = _material(row)
    if material:
        return prompt + "\n\n" + material
    if row["file"]:
        return prompt + "\n（此轮附件原文未保留，只能参考该轮问答。）"
    return prompt


def history_messages(rows, current_size, limit=HISTORY_CHARS):
    """Keep strict user/assistant alternation. Never pull context from adjacent tasks."""
    budget = max(0, limit - current_size)
    pairs = []
    for row in reversed(rows):
        question = prior_prompt(row)
        answer = with_progress(row["answer"], row["steps"], row["done"])
        if row.get("agentStatus"):
            answer += "\n[DevMate 本机执行结果] " + row["agentStatus"]
            if row.get("agentGoal"):
                answer += "\n[当时的目标] " + str(row["agentGoal"])[:320]
            if row.get("agentOutcome") == "undone":
                answer += "\n本轮改动已撤回，之前的验收结果不再有效。"
            else:
                for item in (row.get("agentChecks") or [])[:12]:
                    if isinstance(item, dict):
                        answer += "\n[历史验收] {} · {} · {}".format(
                            str(item.get("title", ""))[:150], str(item.get("state", ""))[:16],
                            str(item.get("evidence", ""))[:180])
        size = len(question) + len(answer) + 16
        if size > budget:
            break
        pairs.append((question, answer))
        budget -= size
    if rows and not pairs:
        raise ValueError("当前内容和上一轮问答超出上下文容量，请缩短输入或新建对话")
    messages = []
    for question, answer in reversed(pairs):
        messages.extend([{"role": "user", "content": question},
                         {"role": "assistant", "content": answer}])
    return messages


class ConversationIndex:
    """The existing file is newest first. Only link to older turns in the same project."""

    def __init__(self, rows):
        self.by_id = {}
        self.parents = {}
        self.roots = {}
        self.depth = {}
        for row in reversed(rows):
            key = row["id"]
            previous = self.by_id.get(row.get("previousId"))
            if (previous and row.get("answer") and previous.get("answer")
                    and previous["projectId"] == row["projectId"] and previous["id"] != key):
                parent = previous["id"]
                self.parents[key] = parent
                self.roots[key] = self.roots[parent]
                self.depth[key] = self.depth[parent] + 1
            else:
                self.roots[key] = key
                self.depth[key] = 1
            self.by_id[key] = row
        referenced = set(self.parents.values())
        self.heads = [row["id"] for row in rows if row["id"] not in referenced]

    def turns(self, key):
        path, seen = [], set()
        while key in self.by_id and key not in seen:
            seen.add(key)
            row = self.by_id[key]
            if not row.get("answer"):
                break
            path.append(row)
            key = self.parents.get(key)
        return path[::-1]

    def summary(self, key):
        last = self.by_id[key]
        first = self.by_id[self.roots[key]]
        alias = last.get("threadTitle")
        rank = last.get("pinRank")
        rank = rank if type(rank) is int and 0 < rank < 2**53 else 0
        title = alias.strip() if isinstance(alias, str) and alias.strip() else first["title"]
        return dict(id=key, rootId=first["id"], title=title, project=last["project"],
                    projectId=last["projectId"], mode=first["mode"], created=last["created"],
                    chat=bool(last.get("answer")), count=self.depth[key], pinned=bool(rank), pinRank=rank)

    def project_groups(self, profiles):
        """Join by stable ID, including renamed projects. Keep orphaned history reachable."""
        groups = {p["id"]: dict(p, rows=[], archived=False) for p in profiles if p["linked"]}
        unassigned = dict(id="", index=-1, linked=False, draft=False, archived=False,
                          name="未关联项目", rows=[])
        for recent, key in enumerate(self.heads):
            record = self.summary(key)
            project_id = record["projectId"]
            if project_id in groups:
                group = groups[project_id]
                record["project"] = group["name"]
            elif record["project"]:
                group = groups.setdefault(project_id, dict(id=project_id, name=record["project"],
                                          index=-1, linked=False, draft=False, archived=True, rows=[]))
            else:
                group = unassigned
            group["rows"].append(dict(record, recent=recent))
        result = list(groups.values())
        if unassigned["rows"]:
            result.append(unassigned)
        for group in result:
            group["rows"].sort(key=lambda row: -row["pinRank"])  # ties stay newest first
        return result

    def matching(self, query):
        query = query.strip().casefold()
        found = set()
        for key, row in self.by_id.items():
            if self.parents.get(key) in found or any(
                    query in row.get(field, "").casefold()
                    for field in ("title", "prompt", "answer", "project", "file", "model")):
                found.add(key)
        return [key for key in self.heads if key in found or query in self.summary(key)["title"].casefold()]

    def exclusive_ids(self, key):
        """A fork created by an older build may still need a shared prefix."""
        if key not in self.heads:
            return set()
        ids = {row["id"] for row in self.turns(key)}
        for other in self.heads:
            if other != key and self.roots[other] == self.roots[key]:
                ids.difference_update(row["id"] for row in self.turns(other))
        return ids

    def without_turn(self, items, head, target):
        """Edit one path. Clone a shared suffix only if it needs a different predecessor."""
        if head not in self.heads:
            return None
        path = self.turns(head)
        if not any(row["id"] == target for row in path):
            return None
        exclusive = self.exclusive_ids(head)
        remaining = [row for row in path if row["id"] != target]
        rewritten = []
        previous = None
        for row in remaining:
            key = row["id"]
            is_last = row is remaining[-1]
            if key not in exclusive and not is_last and self.parents.get(key) == previous:
                previous = key
                continue
            new = dict(row)
            if key not in exclusive:
                new["id"] = uuid.uuid4().hex
            new.pop("previousId", None)
            if previous:
                new["previousId"] = previous
            if is_last:
                for attr in ("threadTitle", "pinRank"):
                    new.pop(attr, None)
                    if attr in self.by_id[head]:
                        new[attr] = self.by_id[head][attr]
            rewritten.append(new)
            previous = new["id"]
        result = []
        for item in items:
            if item["id"] == head:
                result.extend(reversed(rewritten))
            if item["id"] not in exclusive:
                result.append(item)
        return result, previous or ""
