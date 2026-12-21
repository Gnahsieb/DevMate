"""Reuse the VS instance that owns a solution, including manual VS launches."""
import os
import re
import sys
import threading
import time
from pathlib import Path

import psutil

# pip --target directories do not process pywin32.pth.
if not getattr(sys, "frozen", False):
    win32 = Path(__file__).parent / "vendor-stable" / "win32"
    if win32.is_dir():
        sys.path.extend([str(win32), str(win32 / "lib")])

import pythoncom
from win32com.client import dynamic


def key(path):
    return os.path.normcase(os.path.abspath(path))


def solution_projects(target):
    if target.suffix.lower() == ".csproj":
        return [target]
    if target.suffix.lower() != ".sln":
        return []
    text = target.read_text(encoding="utf-8-sig", errors="replace")
    return [(target.parent / name).resolve() for name in
            re.findall(r'^Project\("[^"]+"\)\s*=\s*"[^"]*",\s*"([^"]+\.csproj)"', text, re.M | re.I)]


def running(target, projects, processes):
    outputs = {}
    for project in projects:
        if not project.is_file():
            continue
        xml = project.read_text(encoding="utf-8-sig", errors="replace")
        name = re.search(r"<AssemblyName>([^<]+)</AssemblyName>", xml, re.I)
        assembly = name[1].strip() if name and "$" not in name[1] else project.stem
        outputs.setdefault(assembly.lower(), []).append(key(project.parent / "bin") + os.sep)
    for proc in processes:
        exe = proc.get("exe")
        args = proc.get("cmdline") or []
        name = (proc.get("name") or "").lower()
        if name == "iisexpress.exe":
            opts = {k.lower(): v.strip('"') for k, _, v in (a.partition(":") for a in args[1:])}
            cfg = opts.get("/config")
            if cfg and key(cfg).startswith(key(target.parent / ".vs") + os.sep):
                site = opts.get("/site", "").lower()
                if not site or any(p.stem.lower() == site for p in projects):
                    return True
            if "/path" in opts and any(key(opts["/path"]) == key(p.parent) for p in projects):
                return True
        if name == "dotnet.exe":
            if any(key(a) in {key(p) for p in projects} for a in args[1:] if a.lower().endswith(".csproj")) and "run" in args:
                return True
            exe = next((a for a in args[1:] if a.lower().endswith(".dll")), None)
        if exe and os.path.isabs(exe):
            for folder in outputs.get(Path(exe).stem.lower(), []):
                if key(exe).startswith(folder):
                    return True
    return False


def find_instance(target, processes):
    table = pythoncom.GetRunningObjectTable()
    ctx = pythoncom.CreateBindCtx(0)
    seen = set()
    busy = False
    for item in table:
        try:
            name = item.GetDisplayName(ctx, None)
        except pythoncom.com_error:
            continue
        if not name.startswith("!VisualStudio.DTE."):
            continue
        try:
            dte = dynamic.Dispatch(table.GetObject(item).QueryInterface(pythoncom.IID_IDispatch))
            solution = dte.Solution
            path = solution.FullName
            if path and key(path) == key(target):
                return dte
            if target.suffix.lower() == ".csproj" and solution.IsOpen:
                if any(p.FullName and key(p.FullName) == key(target) for p in solution.Projects):
                    return dte
            if path:
                seen.add(name.rsplit(":", 1)[-1])
        except (pythoncom.com_error, AttributeError):
            busy = True
    for proc in processes:
        if (proc.get("name") or "").lower() != "devenv.exe" or str(proc["pid"]) in seen:
            continue
        args = proc.get("cmdline")
        if not args or any(key(a) == key(target) for a in args if os.path.isabs(a)):
            busy = True
    if busy:
        raise RuntimeError("VS 正在加载或权限不同，请稍后重试并确认两者权限一致")
    return None


def snapshot():
    rows = []
    for proc in psutil.process_iter(["pid", "name", "exe"]):
        row = proc.info
        if (row["name"] or "").lower() in ("devenv.exe", "dotnet.exe", "iisexpress.exe"):
            try:
                row["cmdline"] = proc.cmdline()
            except psutil.Error:
                row["cmdline"] = None
        rows.append(row)
    return rows


_lock = threading.Lock()
_checking = set()
_pending = {}


def _observe_start(target, projects, deadline):
    # Release the click guard as soon as the process appears, even for short runs.
    while time.monotonic() < deadline:
        time.sleep(1)
        if _pending.get(target) != deadline:
            return
        if running(target, projects, snapshot()):
            break
    with _lock:
        if _pending.get(target) == deadline:
            _pending.pop(target, None)


def start(target, launch):
    target = Path(target).resolve()
    with _lock:
        if target in _checking:
            return "正在检查启动状态"
        _checking.add(target)
    try:
        return _start(target, launch)
    finally:
        with _lock:
            _checking.discard(target)


def _start(target, launch):
    processes = snapshot()
    projects = solution_projects(target)
    dte = find_instance(target, processes)
    if running(target, projects, processes):
        _pending.pop(target, None)
        return "已在运行"
    if dte is not None:
        try:
            if dte.Debugger.CurrentMode != 1:  # dbgDesignMode
                _pending.pop(target, None)
                return "已在调试中"
            if dte.Solution.SolutionBuild.BuildState == 2:  # vsBuildStateInProgress
                return "正在编译，请稍候"
        except (pythoncom.com_error, AttributeError) as exc:
            raise RuntimeError("VS 正忙，暂时无法读取运行状态") from exc
    if time.monotonic() < _pending.get(target, 0):
        return "正在启动，请稍候"
    if dte is None:
        launch()
    else:
        try:
            dte.ExecuteCommand("Debug.StartWithoutDebugging", "")
        except pythoncom.com_error as exc:
            raise RuntimeError("VS 暂时无法启动，请检查解决方案是否加载完成") from exc
    deadline = time.monotonic() + 30
    _pending[target] = deadline
    threading.Thread(target=_observe_start, args=(target, projects, deadline), daemon=True).start()
    return "已发送启动命令" if dte is None else "已在现有 VS 中请求启动"
