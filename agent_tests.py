"""Discover and run project checks by argument vector, with cancellation and redacted logs."""
from __future__ import annotations

import ctypes
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, replace
from pathlib import Path

from agent_workspace import AgentError, check_cancel, digest, safe_text, text_of


@dataclass(frozen=True)
class Recipe:
    kind: str
    cwd: str
    args: tuple
    marker: str = ""
    fingerprint: str = ""
    missing: str = ""
    build: bool = False
    generate: str = ""
    check: bool = False

    @property
    def label(self):
        return f"{self.cwd}   ·   {self.kind}" if self.cwd else self.kind

    def after_edit(self, project, changes):
        # Only refresh a pin when the change is ours. A concurrent edit must
        # still fail validation and must never redirect a verification command.
        for change in changes:
            if change.name == self.marker and self.fingerprint == digest(change.before):
                return replace(self, fingerprint=digest(change.after))
        return self

    def validate(self, project):
        project.check_root()
        if self.marker and digest(project.raw(self.marker)) != self.fingerprint:
            raise AgentError("测试入口文件已变化，请重新确认测试命令")
        if self.missing:
            raise AgentError("本机找不到 " + self.missing + "，请先安装或选择其他测试")
        if not self.args or not Path(self.args[0]).is_file():
            raise AgentError("测试程序路径已变化，请重新选择测试")
        if self.cwd:
            project.target(self.marker)
        return project.root / self.cwd


def _bin(name):
    # Resolve tools from PATH, never implicitly search the untrusted current directory.
    paths = os.environ.get("PATH", "").split(os.pathsep)
    for part in paths:
        if not part or not os.path.isabs(part):
            continue
        tool = Path(part) / (name + (".exe" if os.name == "nt" else ""))
        if tool.is_file() and "microsoft/windowsapps/" not in tool.as_posix().lower():
            return str(tool)
    return ""


def _python(root, override):
    if override:
        return override if Path(override).is_file() else ""
    for sub in (".venv/Scripts/python.exe", "venv/Scripts/python.exe", ".venv/bin/python"):
        path = root / sub
        if path.is_file():
            return str(path)
    return _bin("python") or _bin("python3") or _bin("py") or (
        sys.executable if not getattr(sys, "frozen", False) else "")


def _npm():
    npm = _bin("npm")
    if npm:
        return [npm]
    node = _bin("node")
    if node:
        cli = Path(node).parent / "node_modules/npm/bin/npm-cli.js"
        if cli.is_file():
            return [node, str(cli)]
    return []


def detect(project, cancel=None, python=""):
    recipes = []
    files = project.files
    py_dirs, node_dirs, net, fallback, configs = {}, {}, [], [], {}
    for name in files:
        check_cancel(cancel)
        cwd, _, leaf = name.rpartition("/")
        token = leaf.lower()
        if token not in ("package.json", "pyproject.toml", "pytest.ini", "setup.cfg", "go.mod", "cargo.toml") and not token.endswith((".csproj", ".fsproj", ".vbproj")):
            if re.fullmatch(r"(?:test.*|.+_test)\.py", token):
                parent = re.split(r"(?i)(?:^|/)tests?(?:/|$)", cwd, maxsplit=1)[0]
                py_dirs.setdefault(parent, name)
            if re.search(r"(?:\.test|^test[-._].*|^test)\.[cm]?js$", token) or (
                    re.search(r"(?:^|/)tests?(?:/|$)", cwd) and token.endswith((".js", ".mjs", ".cjs"))):
                parent = re.split(r"(?i)(?:^|/)tests?(?:/|$)", cwd, maxsplit=1)[0]
                node_dirs.setdefault(parent, []).append(name)
            continue
        if len(configs) >= 140:
            break
        try:
            raw = project.raw(name)
        except AgentError:
            continue
        content = text_of(raw)
        configs[name] = (digest(raw), content[:60000])
        mark = (name, digest(raw))
        if token == "package.json":
            try:
                value = json.loads(content)
                scripts = value.get("scripts", {}) if isinstance(value, dict) else {}
            except (ValueError, RecursionError):
                continue
            if not isinstance(scripts, dict):
                continue
            for script in ("test:unit", "test:ci", "test", "test:run", "test:integration"):
                value = scripts.get(script)
                if not isinstance(value, str) or not value.strip() or "no test specified" in value.lower():
                    continue
                if re.search(r"(?i)(?:--watch\b|--ui\b|:watch\b)", value):
                    continue
                args = ["run", script]
                if re.fullmatch(r"vitest(?:\s+--\S+)*", value.strip()) and "--run" not in value:
                    args.extend(["--", "--run"])
                tool = _npm()
                recipes.append(Recipe("npm " + " ".join(args), cwd, tuple(tool + args), *mark,
                                      missing="" if tool else "npm"))
                break
        elif token.endswith(("csproj", "fsproj", "vbproj")):
            args = (leaf, "--no-restore", "--nologo")
            if re.search(r"(?i)(?:tests?|specs?)\.(?:cs|fs|vb)proj$", leaf) or re.search(
                    r"(?i)Microsoft\.NET\.Test\.Sdk|<IsTestProject>\s*true|xunit|nunit|MSTest\.TestFramework", content):
                net.append((cwd, args, mark))
            else:
                fallback.append((cwd, args, mark))
        elif token == "go.mod":
            tool = _bin("go")
            recipes.append(Recipe("go test ./...", cwd, (tool, "test", "./..."), *mark, missing="" if tool else "Go"))
        elif token == "cargo.toml":
            tool = _bin("cargo")
            recipes.append(Recipe("cargo test --offline", cwd, (tool, "test", "--offline"), *mark, missing="" if tool else "Cargo"))
    for cwd, args, mark in net or fallback[:6]:
        tool = _bin("dotnet")
        action = "test" if net else "build"
        recipes.append(Recipe(f"dotnet {action} {args[0]} --no-restore", cwd,
                              (tool, action, *args), *mark, missing="" if tool else ".NET SDK", build=not net))
    for cwd, samples in node_dirs.items():
        tool = _bin("node")
        if any(r.cwd == cwd and r.kind.startswith("npm ") for r in recipes):
            # Standalone assertions in tests/*.test.js are executable scripts.
            # Running them with Jest alone can incorrectly report an empty suite.
            for sample in samples[:48]:
                check_cancel(cancel)
                if not re.search(r"(?i)(?:^|/)tests?/.*\.test\.[cm]?js$", sample):
                    continue
                try:
                    raw = project.raw(sample)
                except AgentError:
                    continue
                source = text_of(raw)
                if (not re.search(r"""['"](?:node:)?assert(?:/strict)?['"]""", source)
                        or re.search(r"\b(?:test|it|describe|suite)(?:\.\w+)?\s*\(|\b(?:jest|vitest)\b", source)):
                    continue
                rel = sample[len(cwd) + 1:] if cwd else sample
                recipes.append(Recipe("node " + rel, cwd, (tool, rel), sample, digest(raw),
                                      missing="" if tool else "Node.js"))
            continue
        sample = samples[0]
        try:
            raw = project.raw(sample)
        except AgentError:
            continue
        recipes.append(Recipe("node --test", cwd, (tool, "--test"), sample, digest(raw),
                              missing="" if tool else "Node.js"))
    for cwd, sample in py_dirs.items():
        prefix = cwd + "/" if cwd else ""
        tool = _python(project.root / cwd, python)
        try:
            raw = project.raw(sample)
        except AgentError:
            continue
        rel = sample[len(prefix):]
        start = rel.split("/")[0] if "/" in rel else "."
        pytest = (prefix + "pytest.ini" in configs
                  or "pytest" in configs.get(prefix + "pyproject.toml", ("", ""))[1]
                  or bool(re.search(r"(?m)^(?:def test_|import pytest|from pytest)", text_of(raw))))
        args = (("-m", "pytest", "-q") if pytest else
                ("-m", "unittest", "discover", "-s", start, "-p", "*test*.py"))
        recipes.append(Recipe("python " + " ".join(args), cwd, (tool, "-B", *args), sample,
                              digest(raw), missing="" if tool else "Python"))
    if not node_dirs and not any(r.kind.startswith("npm ") for r in recipes) and any(
            p.endswith((".js", ".cjs", ".mjs")) for p in files):
        tool = _bin("node")
        recipes.append(Recipe("新增单元测试 · node --test", "", (tool, "--test"),
                              missing="" if tool else "Node.js", generate="node:test"))
    if not py_dirs and any(p.endswith(".py") for p in files):
        tool = _python(project.root, python)
        recipes.append(Recipe("新增单元测试 · python -m unittest discover", "",
                              (tool, "-B", "-m", "unittest", "discover"),
                              missing="" if tool else "Python", generate="unittest"))
    return sorted(recipes, key=lambda r: (bool(r.generate), r.build, bool(r.missing), r.cwd, r.kind))[:32]


def related(recipes, files):
    """Run the nearest component's checks. Never substitute another application's tests."""
    groups = {}
    for recipe in recipes:
        groups.setdefault(recipe.cwd, []).append(recipe)
    selected = set()
    for name in files:
        matching = [p for p in groups if not p or name.startswith(p + "/")]
        if matching:
            selected.add(max(matching, key=len))
        elif "/" not in name:
            selected.update(groups)
        else:
            siblings = [p for p in groups if p.split("/")[0] == name.split("/")[0]]
            if len(siblings) == 1:
                selected.update(siblings)
    return [r for r in recipes if r.cwd in selected]


def file_check(project, name, python=""):
    """A syntax check does not count as a unit test. No user code is imported."""
    name = str(name)
    path = project.target(name)
    rel = "./" + name
    suffix = path.suffix.lower()
    if suffix == ".py":
        tool = _python(project.root, python)
        args = ("-I", "-B", "-c", "import sys,tokenize;fn=sys.argv[1];compile(tokenize.open(fn).read(),fn,'exec')", rel)
        label = "Python 语法检查 " + name
    elif suffix in (".cjs", ".js", ".mjs"):
        tool = _bin("node")
        args = ("--check", rel)
        label = "node --check " + name
    else:
        return None
    if not tool:
        return None
    return Recipe(label, "", (tool, *args), name, digest(project.raw(name)), check=True)


def _windows_run(argv, cwd, output, env, tick):
    """Assign before resume so even early descendants are owned and killed on close."""
    import _winapi
    import msvcrt
    from ctypes import wintypes as w

    class Basic(ctypes.Structure):
        _fields_ = [("process", ctypes.c_int64), ("job", ctypes.c_int64), ("flags", w.DWORD),
                    ("min", ctypes.c_size_t), ("max", ctypes.c_size_t), ("count", w.DWORD),
                    ("affinity", ctypes.c_size_t), ("priority", w.DWORD), ("schedule", w.DWORD)]

    class Limits(ctypes.Structure):
        _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)

    def call(name, result, types, *args):
        fn = getattr(kernel, name)
        fn.argtypes = types
        fn.restype = result
        return fn(*args)

    job = call("CreateJobObjectW", w.HANDLE, (ctypes.c_void_p, w.LPCWSTR), None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    process = thread = None
    assigned = False
    try:
        limits = Limits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not call("SetInformationJobObject", w.BOOL, (w.HANDLE, w.INT, ctypes.c_void_p, w.DWORD),
                    job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            raise ctypes.WinError(ctypes.get_last_error())
        with open(os.devnull, "rb") as empty:
            inp, out = [msvcrt.get_osfhandle(f.fileno()) for f in (empty, output)]
            startup = subprocess.STARTUPINFO()
            startup.dwFlags |= subprocess.STARTF_USESTDHANDLES
            startup.hStdInput, startup.hStdOutput, startup.hStdError = inp, out, out
            startup.lpAttributeList = {"handle_list": [inp, out]}
            try:
                os.set_handle_inheritable(inp, True)
                os.set_handle_inheritable(out, True)
                process, thread, _, _ = _winapi.CreateProcess(
                    argv[0], subprocess.list2cmdline(argv), None, None, True,
                    subprocess.CREATE_NO_WINDOW | 0x4, env, str(cwd), startup)
            finally:
                os.set_handle_inheritable(inp, False)
                os.set_handle_inheritable(out, False)
        assigned = call("AssignProcessToJobObject", w.BOOL, (w.HANDLE, w.HANDLE), job, process)
        if not assigned or call("ResumeThread", w.DWORD, (w.HANDLE,), thread) == 0xFFFFFFFF:
            raise ctypes.WinError(ctypes.get_last_error())
        while _winapi.WaitForSingleObject(process, 100) == 258:
            tick()
        return _winapi.GetExitCodeProcess(process)
    finally:
        if process and not assigned:
            _winapi.TerminateProcess(process, 1)
        _winapi.CloseHandle(job)
        if process:
            _winapi.WaitForSingleObject(process, 4000)
            _winapi.CloseHandle(process)
        if thread:
            _winapi.CloseHandle(thread)


def _run(argv, cwd, output, env, tick):
    if os.name == "nt":
        return _windows_run(argv, cwd, output, env, tick)
    with subprocess.Popen(argv, cwd=cwd, stdout=output, stderr=subprocess.STDOUT,
                          stdin=subprocess.DEVNULL, env=env, start_new_session=True) as proc:
        try:
            while proc.poll() is None:
                tick()
                time.sleep(.1)
            return proc.returncode
        finally:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def test_environment():
    block = re.compile(r"(?i)KEY|SECRET|TOKEN|PASSWORD|CREDENTIAL|AUTH|^PYTHON|^QT_|^QML|_PYI_|_MEIPASS|NODE_OPTIONS|^VIRTUAL_ENV")
    env = {k: v for k, v in os.environ.items() if not block.search(k)}
    if getattr(sys, "frozen", False):
        bundle = os.path.normcase(str(sys._MEIPASS))
        env["PATH"] = os.pathsep.join(p for p in env.get("PATH", "").split(os.pathsep)
                                      if not os.path.normcase(p).startswith(bundle))
    env.update(CI="1", NO_COLOR="1", FORCE_COLOR="0", PYTHONDONTWRITEBYTECODE="1",
               PYTHONUTF8="1", PYTHONIOENCODING="utf-8", DOTNET_CLI_TELEMETRY_OPTOUT="1",
               DOTNET_NOLOGO="1", DOTNET_CLI_UI_LANGUAGE="en", NPM_CONFIG_AUDIT="false",
               PROJECT_MANAGER_DISABLE_AUTO_SVN="1", PROJECT_MANAGER_DISABLE_PET="1")
    return env


class RunLimit(Exception):
    pass


def _decode_log(raw, root):
    text = raw.decode("utf-8", "replace")
    if "\ufffd" in text and os.name == "nt":
        text = raw.decode("gb18030", "replace")
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text).replace("\r\n", "\n").strip()
    return safe_text(text, root)


def execute(project, recipe, cancel, timeout=180, progress=None):
    check_cancel(cancel)
    cwd = recipe.validate(project)
    start = time.monotonic()

    last_read = start
    last_size = 0

    def tick():
        nonlocal last_read, last_size
        check_cancel(cancel)
        if time.monotonic() - start >= timeout:
            raise RunLimit("运行超时，已停止测试进程树")
        size = os.fstat(output.fileno()).st_size
        if progress and size != last_size and time.monotonic() - last_read >= .45:
            last_read, last_size = time.monotonic(), size
            # Read through a separate handle, never move the child's file offset.
            with open(output.name, "rb") as reader:
                reader.seek(max(0, size - 6000))
                raw = reader.read(6000)
            if size > 6000:
                raw = raw.partition(b"\n")[2]
            raw = raw.rpartition(b"\n")[0]
            if raw:
                progress(_decode_log(raw, project.base)[-1800:])
        if size > 12 * 1024 * 1024:
            raise RunLimit("测试输出过多，已停止本次执行")

    fail = ""
    code = None
    try:
        with tempfile.NamedTemporaryFile(mode="w+b", delete_on_close=False) as output:
            try:
                code = _run(recipe.args, cwd, output, test_environment(), tick)
            except RunLimit as exc:
                fail = str(exc)
            check_cancel(cancel)
            length = output.seek(0, os.SEEK_END)
            output.seek(max(0, length - 56000))
            raw = output.read(56000)
    except OSError:
        raise AgentError("无法启动或管理测试进程，请核对 " + recipe.kind + " 的环境和权限") from None
    text = _decode_log(raw, project.base)[-14000:]
    if not fail and not recipe.build and not recipe.check:
        if (re.search(r"(?im)(?:^Ran 0 tests?\b|^# tests 0\b|^ℹ tests 0\b|^no tests? (?:ran|found|collected)"
                      r"|no test is available|no test files|^total tests:\s*0\b|未找到任何测试)", text)
                or (code == 0 and re.search(r"(?im)^Tests:\s*0\s+total\b", text))
                or (recipe.kind.startswith("dotnet test") and code == 0
                    and not re.search(r"(?i)passed!|total tests:\s*[1-9]|test run successful|已通过|测试总数", text))):
            fail = "没有检测到已执行的测试，请检查测试命令和依赖"
        elif code == 0 and not text and recipe.kind.startswith("npm "):
            fail = "测试脚本没有输出，无法确认是否执行了测试"
    return dict(command=recipe.label, exitCode=code, passed=code == 0 and not fail,
                seconds=round(time.monotonic() - start, 1), build=recipe.build, check=recipe.check, problem=fail, log=text)
