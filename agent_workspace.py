"""Bounded, project-relative source access and recoverable edits for DevMate."""
from __future__ import annotations

import base64
import codecs
import difflib
import hashlib
import json
import os
import re
import stat
import tempfile
import uuid
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path, PureWindowsPath

from model_settings import _crypt

MAX_BYTES = 512 * 1024
MAX_FILES = 12
MAX_EDIT_BYTES = 2 * 1024 * 1024
SKIP_DIRS = frozenset("""
node_modules vendor vendor-stable __pycache__ __pypackages__ venv env dist build
out output outputs coverage logs log caches cache bin obj target artifacts release backups
release-backups wheels temp tmp data database databases secrets private credentials certificates
certs 发布包 legacy-winforms testresults generated bower_components third_party
""".split())
SOURCES = frozenset("""
.py .pyi .js .mjs .cjs .ts .mts .cts .jsx .tsx .vue .svelte .css .scss .sass .less
.html .htm .qml .qss .cs .cshtml .razor .xaml .fs .vb .java .kt .kts .swift .h .cpp
.cc .hpp .c .rs .go .rb .php .dart .lua .sql .graphql .proto .md .txt .xml .json
.toml .yaml .yml .gradle .r .scala .wxml .wxss .uvue
""".split())
MANIFESTS = frozenset("""
package.json pyproject.toml setup.cfg setup.py pytest.ini tox.ini requirements.txt
go.mod cargo.toml pom.xml cmakelists.txt agents.md conftest.py global.json
directory.build.props directory.build.targets build.gradle build.gradle.kts
""".split())
READ_ONLY = {".csproj", ".sln", ".slnx", ".fsproj", ".vbproj", ".props", ".targets"}
SENSITIVE = re.compile(
    r"(?i)(?:^|[._-])(?:env|authinfo|credentials?|secrets?|keystore|id_rsa|id_ed25519|passwords?"
    r"|service[-_]?account|private[-_]?key|api[-_]?keys?|tokens?|appsettings|connectionstrings|local.settings"
    r"|prod|production|nuget|npmrc|pypirc|usersecrets)(?:[._-]|$)"
)
DENIED = {"projects.json", "workbench.json", "settings.json", "svn-state.json",
          "launchsettings.json", "web.config", "app.config", "package-lock.json", "composer.lock",
          "pnpm-lock.yaml", "yarn.lock", "packages.lock.json", "workspace-location.txt"}
REDACTED = "[已隐藏敏感内容]"
_PRIVATE = re.compile(
    r"(?ix)(?:-----BEGIN\s+[^-]*(?:PRIVATE\ KEY|CERTIFICATE)-----"
    r"|(?:\b(?:api[_-]?key|client[_-]?secret|private[_-]?key|(?:access|refresh|auth)[_-]?token|"
    r"secret(?:key)?|token|password|passwd|pwd|authorization|connectionstring|database_url|cookie)\b"
    r"""['"]?\s*[:=]\s*['"]?[^\s'"}]{3,})"""
    r"|\bbearer\s+[\w./+-]{5,}|(?:\bsk-|\bgh[pousr]_|\bAKIA)[A-Za-z0-9_-]{10,}"
    r"|://[^/\s:@]+:[^/\s@]+@|[?&](?:key|sig|credential|secret|token)=|eyJ[\w-]{10,}\.[\w-]{8,}\.)"
)


class AgentError(ValueError):
    """A safe, actionable message that can be displayed to the user."""


class Cancelled(AgentError):
    pass


def check_cancel(cancel):
    if cancel is not None and cancel.is_set():
        raise Cancelled("已停止编程任务")


def digest(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def safe_text(value, root=None):
    """Redact whole matching lines, never try to reconstruct hidden values."""
    text = str(value)
    if root:
        pattern = r"[\\/]".join(map(re.escape, Path(root).as_posix().split("/")))
        text = re.sub(pattern, ".", text, flags=re.I)
        text = re.sub(r"(?i)\b[A-Z]:[\\/]Users[\\/][^\\/\s]+", "~", text)
    text = re.sub(r"(?s)-----BEGIN [^-]{0,64}-----.*?(?:-----END [^-]{0,64}-----|\Z)", REDACTED, text)
    return "\n".join(REDACTED if _PRIVATE.search(line) else line for line in text.split("\n"))


def _link(st):
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & 0x400)


def root_path(value):
    if not value or not os.path.isabs(value) or str(value).startswith(("\\\\", "//")):
        raise AgentError("请先选择本机的项目目录")
    try:
        source = Path(os.path.abspath(value))
        if source == Path(source.anchor) or source == Path.home():
            raise AgentError("请选择具体项目目录，不能选择整个磁盘或用户目录")
        for parent in (*reversed(source.parents), source):
            info = parent.lstat()
            if _link(info) or not stat.S_ISDIR(info.st_mode):
                raise AgentError("项目目录不能包含链接或目录联接")
        return source.resolve(strict=True)
    except OSError:
        raise AgentError("无法访问项目目录，请核对路径和权限") from None


def _part(name):
    return (bool(name) and not name.startswith(".") and name == name.strip()
            and not name.endswith(".") and not PureWindowsPath(name).is_reserved()
            and not re.search(r'[<>:"|?*\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]', name)
            and not re.search(r"~\d+(?:\.|$)", name) and not SENSITIVE.search(name))


def clean_path(value, *, folder=False):
    if not isinstance(value, str) or not value or len(value) > 450:
        raise AgentError("请提供项目内的相对路径")
    parts = value.replace("\\", "/").split("/")
    if not all(_part(p) for p in parts):
        raise AgentError("此路径位于项目范围外、受保护或格式无效")
    if any(p.casefold() in SKIP_DIRS or p.casefold().startswith(("build-", "dist-"))
           for p in (parts if folder else parts[:-1])):
        raise AgentError("已排除依赖、数据、发布包和生成目录")
    if not folder:
        name = parts[-1].casefold()
        ext = Path(name).suffix
        if (name in DENIED or name.endswith((".min.js", ".min.css", ".g.cs", ".designer.cs"))
                or (ext not in SOURCES | READ_ONLY and name not in MANIFESTS)):
            raise AgentError("该文件类型不在允许的源码范围内")
    return "/".join(parts)


def is_test(path):
    # Business API modules can use "spec" for specifications, not test suites.
    if re.search(r"(?i)(?:^|/)src/api/", path):
        path = re.sub(r"(?i)(?<=/)spec(?=/)", "module", path)
    return bool(re.search(r"(?i)(?:^|/)(?:tests?|__tests__|specs?|[^/]+\.tests?)(?:/|$)"
                          r"|(?:^|/)test_[^/]+\.py$|(?:[._-](?:tests?|spec)|tests?)\.[a-z0-9]+$", path))


def is_manifest(path):
    name = Path(path).name.casefold()
    return (name in MANIFESTS or Path(name).suffix in READ_ONLY or
            bool(re.search(r"(?:^|\.)(?:config|lock|spec|settings)\.(?:[cm]?[jt]s|toml|json|ya?ml)$", name)
                 and not is_test(path)))


def read_small(path, limit=MAX_BYTES):
    try:
        meta = path.lstat()
        if _link(meta) or not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1 or meta.st_size > limit:
            raise AgentError("文件为链接、过大或无法读取")
        with path.open("rb") as stream:
            if not os.path.samestat(meta, os.fstat(stream.fileno())):
                raise AgentError("文件在读取时已变化")
            data = stream.read(limit + 1)
        if len(data) > limit or b"\0" in data:
            raise AgentError("仅支持 512 KB 以内的文本源码")
        data.decode("utf-8-sig")
        return data
    except (OSError, UnicodeError):
        raise AgentError("无法读取文件，请检查权限和 UTF-8 编码") from None


def text_of(data):
    return (data or b"").decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def ignored_names(folder):
    for name in (".gitignore", ".devmateignore"):
        path = folder / name
        try:
            path.lstat()
        except FileNotFoundError:
            continue
        except OSError:
            raise AgentError("无法核对目录中的忽略规则") from None
        try:
            for rule in text_of(read_small(path, 128 * 1024)).splitlines():
                rule = rule.strip()
                if rule and not rule.startswith(("#", "!")):
                    yield rule.lower().rstrip("/")
        except AgentError:
            raise AgentError("无法安全读取忽略规则，请检查 .gitignore 或 .devmateignore") from None


def excluded(path, rules):
    for base, patterns in rules:
        if not path.startswith(base):
            continue
        tail = path[len(base):].casefold()
        for pat in patterns:
            value = tail if "/" in pat else tail.split("/")[-1]
            pat = pat.lstrip("/")
            if fnmatchcase(value, pat) or ("**/" in pat and fnmatchcase(value, pat.replace("**/", ""))):
                return True
    return False


class Project:
    """A single canonical root. All model-supplied names are revalidated at use time."""

    def __init__(self, root, scope="", *, full=False):
        self.full = full
        self.base = root_path(root)
        self.scope = clean_path(scope, folder=True) if scope else ""
        self.root = self.base / self.scope
        self.prefix = self.scope + "/" if self.scope else ""
        self.files = {}
        self.cutoff = False
        self.check_root()

    def check_root(self):
        if root_path(self.root) != self.root:
            raise AgentError("项目位置有变化，请重新选择目录")
        current, prefix, rules = self.base, "", []
        for name in Path(self.scope).parts:
            rules.append((prefix, tuple(ignored_names(current))))
            if excluded(prefix + name, rules):
                raise AgentError("所选组件位于已忽略的目录中")
            current /= name
            prefix += name + "/"
        return rules

    def scan(self, cancel=None):
        outer_rules = self.check_root()
        paths = {}
        stack = [("", outer_rules)]
        count = 0
        while stack:
            check_cancel(cancel)
            prefix, inherited = stack.pop()
            folder = self.root / prefix
            try:
                if _link(folder.lstat()):
                    continue
                rules = inherited + [(self.prefix + prefix, tuple(ignored_names(folder)))]
                children = []
                with os.scandir(folder) as it:
                    for entry in it:
                        count += 1
                        if count > 60000 or len(paths) >= 15000:
                            self.cutoff = True
                            stack.clear()
                            children.clear()
                            break
                        if count % 64 == 0:
                            check_cancel(cancel)
                        if not _part(entry.name):
                            continue
                        name = prefix + entry.name
                        try:
                            directory = entry.is_dir(follow_symlinks=False)
                            name = clean_path(name, folder=directory)
                            if excluded(self.prefix + name, rules):
                                continue
                            st = entry.stat(follow_symlinks=False)
                            # Windows DirEntry omits nlink. Recheck with a handle before indexing a source.
                            if not directory and not st.st_nlink:
                                st = os.lstat(entry.path)
                        except (AgentError, OSError):
                            continue
                        if _link(st):
                            continue
                        if directory and name.count("/") < 18:
                            children.append((name + "/", rules))
                        elif stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_size <= MAX_BYTES:
                            paths[name] = st.st_size
                stack.extend(sorted(children, reverse=True))
            except OSError:
                if not prefix:
                    raise AgentError("无法列出项目文件") from None
        self.files = dict(sorted(paths.items()))
        return self

    def target(self, name, *, new=False, writing=False):
        name = clean_path(name)
        if writing and is_manifest(name) and not self.full:
            raise AgentError("测试配置、构建清单和项目约定仅供读取")
        rules = self.check_root()
        current = self.root
        prefix = ""
        missing = False
        for part in name.split("/"):
            if not missing:
                rules.append((self.prefix + prefix, tuple(ignored_names(current))))
            prefix += part
            if excluded(self.prefix + prefix, rules):
                raise AgentError("该文件已被项目忽略")
            current /= part
            if not missing:
                try:
                    st = current.lstat()
                except FileNotFoundError:
                    missing = True
                except OSError:
                    raise AgentError("无法核对目标文件") from None
                else:
                    if (_link(st) or (prefix != name and not stat.S_ISDIR(st.st_mode))
                            or (prefix == name and (not stat.S_ISREG(st.st_mode) or st.st_nlink != 1))):
                        raise AgentError("不允许访问链接或特殊文件")
            prefix += "/"
        if missing and not new:
            raise AgentError("项目中找不到该文件，请先搜索后读取")
        return current

    def raw(self, path, *, allow_new=False, writing=False):
        target = self.target(path, new=allow_new, writing=writing)
        if allow_new and not target.exists():
            return None
        return read_small(target)


def encode_source(before, text):
    if before and b"\r\n" in before:
        text = text.replace("\n", "\r\n")
    data = (codecs.BOM_UTF8 if before and before.startswith(codecs.BOM_UTF8) else b"") + text.encode()
    if len(data) > MAX_BYTES or b"\0" in data or REDACTED in text:
        raise AgentError("无法写入过大的文件、二进制内容或脱敏占位符")
    return data


@dataclass(frozen=True)
class Change:
    name: str
    before: bytes | None
    after: bytes | None


def compact_diff(changes):
    sections = []
    added = removed = 0
    for change in changes:
        if change.before == change.after:
            continue
        old = text_of(change.before).splitlines()
        new = text_of(change.after).splitlines()
        # Keep diff generation bounded even on repetitive or minified sources.
        if max(len(old), len(new)) > 16000:
            raise AgentError("单个文件超过 16000 行，请缩小本次修改范围")
        lines = list(difflib.unified_diff(old, new, "a/" + change.name, "b/" + change.name, lineterm=""))
        plus = sum(line.startswith("+") for line in lines[2:])
        minus = sum(line.startswith("-") for line in lines[2:])
        added += plus
        removed += minus
        sections.append(dict(path=change.name, added=plus, removed=minus,
                             diff="\n".join(lines[2:]) or "文件结尾或编码发生变化",
                             created=change.before is None))
    return dict(files=sections, added=added, removed=removed)


def _check(project, change):
    if project.raw(change.name, allow_new=True, writing=True) != change.before:
        raise AgentError("文件已被其他程序修改，未覆盖 " + change.name)


def _replace(project, change):
    _check(project, change)
    target = project.target(change.name, new=True, writing=True)
    if change.after is None:
        if change.before is not None:
            target.unlink()
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    project.target(change.name, new=True, writing=True)
    fd, raw = tempfile.mkstemp(prefix=".devmate-", suffix=".tmp", dir=target.parent)
    temp = Path(raw)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(change.after)
            stream.flush()
            os.fsync(stream.fileno())
        if change.before is not None:
            os.chmod(temp, stat.S_IMODE(target.stat().st_mode))
        _check(project, change)
        if change.before is None:
            if os.name == "nt":
                temp.rename(target)  # Windows rename will not replace an existing file.
            else:
                os.link(temp, target)
        else:
            temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


def apply_changes(project, changes, cancel=None):
    for change in changes:
        _check(project, change)
    done = []
    try:
        for change in changes:
            check_cancel(cancel)
            _replace(project, change)
            done.append(change)
    except (AgentError, OSError) as exc:
        incomplete = []
        for change in reversed(done):
            try:
                _replace(project, Change(change.name, change.after, change.before))
            except (AgentError, OSError):
                incomplete.append(change.name)
        if incomplete:
            raise AgentError("写入中断，以下文件有冲突，请检查备份 " + "、".join(incomplete)) from None
        if isinstance(exc, AgentError):
            raise
        raise AgentError("写入失败，请确认文件未被锁定且当前账户有权限") from None


def _seal(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
    try:
        payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
        tmp.write_bytes(_crypt(payload, True))
        tmp.replace(path)
    except (OSError, UnicodeError):
        raise AgentError("无法加密保存改动记录，请检查工作区写入权限和磁盘空间") from None
    finally:
        tmp.unlink(missing_ok=True)


def record_path(store, key):
    if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{32}", key):
        raise AgentError("无效的改动记录")
    return Path(store) / (key + ".dat")


def project_tag(root, project_id):
    key = os.path.normcase(str(root)) + "\0" + str(project_id)
    return digest(key.encode("utf-8"))[:32]


def marker_path(store, root, project_id, key):
    tag = project_tag(root, project_id)
    return record_path(store, key).with_name(tag + "." + key + ".pending")


def pending_record(store, project, project_id):
    tag = project_tag(project.base, project_id)
    for file in sorted(Path(store).glob(tag + ".*.pending"), reverse=True):
        key = file.name.split(".")[1]
        if re.fullmatch("[a-f0-9]{32}", key) and record_path(store, key).is_file():
            return key
    return ""


def _b64(data):
    return base64.b64encode(data).decode("ascii") if data is not None else None


def _unb64(data):
    return base64.b64decode(data, validate=True) if data is not None else None


class Journal:
    """An encrypted write-ahead record of exactly the files this run owns."""

    def __init__(self, store, key, project, project_id):
        self.path = record_path(store, key)
        self.project = project
        self.data = dict(base=str(project.base), scope=project.scope, projectId=project_id, key=key, full=project.full,
                         state="started", entries={}, tests=[], events=[], status="", label="")

    @classmethod
    def open(cls, store, key):
        path = record_path(store, key)
        try:
            info = path.lstat()
            if _link(info) or info.st_size > 16 * 1024 * 1024:
                raise ValueError
            data = json.loads(_crypt(path.read_bytes(), False))
            if data["key"] != key or not isinstance(data["entries"], dict):
                raise ValueError
            record = cls.__new__(cls)
            record.data, record.path, record.project = data, path, None
            return record
        except (OSError, KeyError, TypeError, ValueError):
            raise AgentError("找不到改动记录，或当前 Windows 账户无法解密备份") from None

    def bind(self, profile):
        if profile.get("id") != self.data["projectId"] or root_path(profile.get("root")) != Path(self.data["base"]):
            raise AgentError("项目或根目录已变更，请切换回原项目再撤回")
        self.project = Project(self.data["base"], self.data["scope"], full=self.data.get("full") is True)

    def changes(self):
        return [Change(name, _unb64(v["old"]), _unb64(v["new"])) for name, v in self.data["entries"].items()]

    def persist(self, state):
        self.data["state"] = state
        _seal(self.path, self.data)
        if state == "writing":
            self.marker().touch()
        elif state in ("undone", "reverted"):
            self.acknowledge()

    def marker(self):
        return marker_path(self.path.parent, self.data["base"], self.data["projectId"], self.data["key"])

    def acknowledge(self):
        self.marker().unlink(missing_ok=True)

    def check_ownership(self):
        for change in self.changes():
            if self.project.raw(change.name, allow_new=True, writing=True) != change.after:
                raise AgentError("检测到外部修改，未覆盖 " + change.name)

    def apply(self, changes, cancel):
        self.check_ownership()
        current = self.data["entries"]
        entries = dict(current)
        for change in changes:
            prev = current.get(change.name)
            entries[change.name] = dict(old=prev["old"] if prev else _b64(change.before),
                                        new=_b64(change.after), prior=digest(change.before))
        if len(entries) > MAX_FILES or sum(len(v["new"] or "") for v in entries.values()) > MAX_EDIT_BYTES * 4 // 3:
            raise AgentError("本次改动超过 12 个文件或 2 MB，请拆分任务")
        self.data["entries"] = entries
        try:
            self.persist("writing")
        except Exception:
            self.data["entries"] = current
            raise
        apply_changes(self.project, changes, cancel)
        for change in changes:
            self.project.files[change.name] = len(change.after)
        self.persist("applied")

    def restore(self, *, manual=False):
        if self.data["state"] in ("reverted", "undone"):
            raise AgentError("本次修改已经撤回")
        conflicts = []
        reverse = []
        writing = self.data["state"] == "writing"
        for change in self.changes():
            try:
                now = self.project.raw(change.name, allow_new=True, writing=True)
                if now == change.before:
                    continue
                if now != change.after and not (writing and digest(now) == self.data["entries"][change.name]["prior"]):
                    conflicts.append(change.name)
                    continue
                reverse.append(Change(change.name, now, change.before))
            except (OSError, AgentError):
                conflicts.append(change.name)
        if manual and conflicts:
            raise AgentError("以下文件有后续修改，已取消撤回以保留现状 " + "、".join(conflicts))
        apply_changes(self.project, reverse)
        self.persist("conflict" if conflicts else ("undone" if manual else "reverted"))
        if conflicts:
            raise AgentError("已保留外部改动，需手动核对 " + "、".join(conflicts))

    def view(self):
        info = compact_diff(self.changes())
        info.update(state=self.data["state"], tests=self.data["tests"], events=self.data["events"],
                    project=self.data.get("project", ""),
                    label=self.data["label"], status=self.data["status"], key=self.data["key"],
                    scope=self.data["scope"] or ".", canUndo=bool(info["files"]) and
                    self.data["state"] in ("applied", "writing", "conflict", "completed", "retained"))
        return info
