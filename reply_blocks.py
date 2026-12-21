"""Turn a model reply into ordered, local-only presentation blocks and safe file suggestions."""
import re
from pathlib import PurePosixPath

from answer_steps import fence_marker, task_lines
from conversation import display_html, inline

FILE_INSTRUCTIONS = (
    '用 Markdown 排版。代码放入注明语言的围栏代码块。用户要求文件时，为每个文件输出一个完整代码块，'
    '起始行形如 ```python filename="main.py"，文件名仅用基础名称，块内仅含完整文件内容。'
    'Word 和 PDF 文件用 markdown 代码块并指定 .docx 或 .pdf 文件名，Excel 用 tsv 代码块指定 .xlsx 文件名，'
    '第一行是表头。正文含三个反引号时外层用四个。工作台从内容生成文件，不要编造下载链接、路径或使用 Base64。'
)

EXTENSIONS = {
    "python": "py", "javascript": "js", "typescript": "ts", "csharp": "cs", "c#": "cs",
    "c++": "cpp", "shell": "sh", "bash": "sh", "zsh": "sh", "powershell": "ps1",
    "pwsh": "ps1", "kotlin": "kt", "golang": "go", "rust": "rs", "ruby": "rb",
    "markdown": "md", "text": "txt", "plaintext": "txt", "yaml": "yaml", "batch": "bat",
    "dockerfile": "", "vue": "vue", "html": "html", "json": "json", "sql": "sql",
}
TEXT_TYPES = frozenset(EXTENSIONS.values()) | frozenset(
    "tsv csv txt md mdx java c h cc hpp go xml svg scss css less sass yml jsonc jsonl toml "
    "js jsx mjs cjs tsx dart scala swift php fs vb lua pl r ini conf config log vue "
    "cmd ps1 sh qml csproj sln cshtml razor gradle tex rst diff patch graphql "
    "proto properties env gitignore svelte wxml wxss kt kts pyw sql htm ipynb "
    "xaml makefile dockerfile".split()
)
DOCUMENT_TYPES = frozenset(("pdf", "docx", "xlsx"))
HEADER_NAME = re.compile(
    r'(?:^|[\s{])(?:file(?:name)?|path|title|文件名?)\s*[:=：]\s*(?:"([^"]+)"|'
    r"'([^']+)'|`([^`]+)`|([^\s}]+))", re.I)
BAD_CHARS = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]')
DEVICE = re.compile(r"(?i)^(?:con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]|conin\$|conout\$) *(?:\.|$)")
SPECIAL_NAMES = {"dockerfile": "Dockerfile", "makefile": "Makefile", ".gitignore": ".gitignore"}
MAX_PARTS = 160  # limit the number of delegates on an unusually fragmented model reply
MAX_FILES = 64


def safe_filename(suggestion, fallback):
    """Names never supply an output directory or an executable target to launch."""
    leaf = suggestion.strip(" `\"'").replace("\\", "/").rsplit("/", 1)[-1].strip()
    if leaf.lower() == ".gitignore":
        return ".gitignore"
    leaf = BAD_CHARS.sub("_", leaf).strip(" .") or fallback
    if leaf.lower() in SPECIAL_NAMES:
        return SPECIAL_NAMES[leaf.lower()]
    if DEVICE.match(leaf):
        leaf = "_" + leaf
    stem, dot, ext = leaf.rpartition(".")
    if not dot or ext.lower() not in TEXT_TYPES | DOCUMENT_TYPES:
        ext = "txt" if dot else (PurePosixPath(fallback).suffix[1:] or "txt")
        stem = leaf
    return (stem[:96].rstrip(" .") or "文件") + "." + ext


def _file_info(info, preceding):
    info = info.strip()[:512]
    tag = info.split(maxsplit=1)[0].strip("{}.").lower() if info else ""
    name = ""
    if match := HEADER_NAME.search(info):
        name = next((v for v in match.groups() if v), "")
        if match.start() == 0:
            tag = ""
    elif ":" in tag and not tag.startswith(("http:", "https:")):
        language, _, name = info.partition(":")
        tag = language.casefold()
    elif re.fullmatch(r'[^`\s]+\.[a-zA-Z0-9]{1,12}', info):
        name, tag = info, ""
    elif re.fullmatch(r'[\w#+.-]+\s+[^`\s]+\.[a-zA-Z0-9]{1,12}', info):
        name = info.split(maxsplit=1)[1]
    if not name and preceding:
        label = preceding.strip().strip("*# `:：")
        label = re.sub(r'^(?:[0-9]+[.、)]\s*)?(?:文件名?|路径|file(?:name)?)?\s*[:：]?\s*', '', label, flags=re.I)
        if re.fullmatch(r"[\w./\\+@-]{1,140}\.[A-Za-z0-9]{1,12}", label.strip("`")):
            name = label.strip("`")
    tag = tag if re.fullmatch(r"[\w+#.-]{1,28}", tag) else ""
    if tag in {"file", "filename", "文件"}:
        tag = ""
    return tag, name


def _intent(prompt):
    """Fallback only for an explicit request when the provider omitted filename metadata."""
    if not re.search(r"文件|下载|导出|另存|保存为|生成|给我|写一|返回|提供|输出|创建|generate|download|save|create|export", prompt, re.I):
        return ""
    candidates = re.findall(r"[\w+.-]{1,96}\.[A-Za-z0-9]{1,12}(?![a-zA-Z0-9])", prompt)
    for name in reversed(candidates):
        if name.rsplit(".", 1)[-1].lower() in DOCUMENT_TYPES | TEXT_TYPES:
            return re.sub(r"^.*(?:保存为|生成|命名为|返回|名为|文件名|输出|创建|给我|一个)", "", name)
    for pattern, ext in ((r"docx|word|文档文件", "docx"), (r"xlsx|excel", "xlsx"),
                         (r"pdf", "pdf"), (r"markdown|\.md\b", "md"), (r"csv", "csv")):
        if re.search(pattern, prompt, re.I):
            return "回复." + ext
    return "回复.md" if re.search(r"返回文件|提供文件|下载文件|给我一个文件|生成文件", prompt) else ""


def _unique(name, taken):
    key = name.casefold()
    if key not in taken:
        taken.add(key)
        return name
    file = PurePosixPath(name)
    number = 2
    while True:
        candidate = f"{file.stem}-{number}{file.suffix}"
        if candidate.casefold() not in taken:
            taken.add(candidate.casefold())
            return candidate
        number += 1


def _cells(line):
    return [v.strip().replace(r"\|", "|") for v in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def table_rows(lines, pos=0):
    if pos + 1 >= len(lines) or "|" not in lines[pos] or "|" not in lines[pos+1]:
        return []
    headers, markers = _cells(lines[pos]), _cells(lines[pos+1])
    if (len(headers) != len(markers) or len(headers) > 32
            or not all(re.fullmatch(r":?-{2,}:?", v) for v in markers)):
        return []
    rows = [headers]
    for line in lines[pos+2:]:
        if "|" not in line or fence_marker(line):
            break
        cells = _cells(line)
        if len(cells) > len(headers):
            break
        rows.append(cells + [""] * (len(headers)-len(cells)))
    return rows


def _prose(lines):
    """Only escaped inline markup enters the rich-text renderer."""
    collected = []

    def flush():
        text = "".join(collected).strip("\r\n")
        collected.clear()
        if text.strip():
            return [{"kind": "text", "html": display_html(text)}]
        return []

    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if rows := table_rows(lines, i):
            yield from flush()
            yield {"kind": "table", "rows": [[inline(cell) for cell in row] for row in rows]}
            i += len(rows) + 1
        elif re.fullmatch(r"-{3,}|\*{3,}|_{3,}", line):
            yield from flush()
            yield {"kind": "rule"}
            i += 1
        elif line.startswith(">"):
            yield from flush()
            quote = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quote.append(lines[i].strip()[1:].lstrip())
                i += 1
            yield {"kind": "quote", "html": display_html("\n".join(quote))}
        else:
            collected.append(lines[i])
            i += 1
    yield from flush()


def _parts(text, steps):
    lines = text.splitlines(keepends=True)
    indexes = {body: idx for idx, body in enumerate(steps)}
    tracked = {i: indexes[body] for i, body in task_lines(lines) if body in indexes}
    i, start = 0, 0
    while i < len(lines):
        mark = fence_marker(lines[i])
        if not mark and i not in tracked:
            i += 1
            continue
        yield from _prose(lines[start:i])
        if mark:
            previous = next((s for s in reversed(lines[max(0, i-3):i]) if s.strip()), "")
            language, name = _file_info(mark[2], previous)
            begin = end = i + 1
            while end < len(lines):
                close = fence_marker(lines[end])
                if close and close[0] == mark[0] and close[1] >= mark[1] and not close[2].strip():
                    break
                end += 1
            yield dict(kind="code", language=language, suggestion=name, value="".join(lines[begin:end]),
                       closed=end < len(lines))
            i = end + 1
        else:
            yield dict(kind="step", step=tracked[i], value=steps[tracked[i]])
            i += 1
        start = i
    yield from _prose(lines[start:])


def parse_reply(text, steps=(), prompt="", *, streaming=False):
    """Preserve order and unmodified source bytes. Never expose unfinished downloads."""
    parts = []
    for part in _parts(text, steps):
        if len(parts) >= MAX_PARTS:
            return dict(parts=[{"kind": "plain", "value": text}], files=[], count=0)
        parts.append(part)
    snippets = [part for part in parts if part["kind"] == "code"]
    hint = _intent(prompt) if not streaming else ""
    files, taken = [], set()
    for index, part in enumerate(snippets):
        tag = part["language"]
        ext = EXTENSIONS.get(tag, tag if tag in TEXT_TYPES else "txt")
        base = SPECIAL_NAMES.get(tag) or ("代码" + (f"-{index+1}" if index else "") + "." + (ext or "txt"))
        suggestion = part.pop("suggestion")
        if not suggestion and len(snippets) == 1 and hint:
            suggestion = hint if hint != "回复.md" or tag in ("md", "markdown", "text", "") else base
        name = _unique(safe_filename(suggestion, base), taken)
        language = tag or PurePosixPath(name).suffix[1:] or "text"
        part.update(filename=name, language=language, named=bool(suggestion), ordinal=index,
                    lines=max(1, len(part["value"].splitlines())))
        if part["closed"] and not streaming and len(files) < MAX_FILES:
            files.append({k: part[k] for k in ("filename", "language", "named", "ordinal", "lines", "value")})
    if (not snippets and hint and text.strip()
            and not re.search(r"\]\((?:sandbox:|file:|/mnt/data/)", text, re.I)):
        name = safe_filename(hint, "回复.md")
        candidate = dict(filename=name, language="text", named=True, ordinal=0,
                         lines=len(text.splitlines()), value=text)
        files.append(candidate)
        parts.append(dict(candidate, kind="download"))
    return dict(parts=parts, files=files, count=len(files))


def for_display(parsed):
    """The raw file bytes are recovered from history only when saving."""
    return dict(parts=parsed["parts"], count=parsed["count"])
