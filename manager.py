import copy
import base64
import ctypes
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import uuid
import hashlib
import tempfile
import zipfile
from collections import deque
from contextlib import contextmanager
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen

from PySide6.QtCore import QObject, Property, Signal, Slot, QUrl, QTimer
from PySide6.QtGui import QDesktopServices, QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtWidgets import QApplication
from svn_support import agent_message, repository_url, tortoise_proc, tortoise_registry_error, working_copy
from workbench import Workbench
import vs_start


BASE = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
DATA = BASE / "data"
PROJECTS = DATA / "projects.json"
SETTINGS = DATA / "settings.json"
SVN_STATE = DATA / "svn-state.json"
NAMES = ["后端", "Service", "前端", "手机端", "看板"]
DEFAULTS = [
    ("后端", "Visual Studio", r"Web\Backend", ""),
    ("Service", "Visual Studio", "Service", ""),
    ("前端", "VS Code", r"Web\Front", "npm run dev"),
    ("手机端", "HBuilderX", "App", ""),
    ("看板", "VS Code", "Kanban", "npm run dev"),
]
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NEW_CONSOLE = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
NEW_PROCESS_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
SCAN_EXCLUDES = {".git", ".svn", ".idea", ".vscode", "node_modules", "bin", "obj", "dist", "build", "发布包", "__pycache__"}
KNOWN_DIRECTORIES = {
    "web\\backend": {"name": "后端", "app": "Visual Studio", "command": "", "publishScript": ""},
    "service": {"name": "WCS", "app": "Visual Studio", "command": "", "publishScript": ""},
    "web\\front": {"name": "前端", "app": "VS Code", "command": "npm run dev", "publishScript": "build:prod"},
    "app": {"name": "APP", "app": "HBuilderX", "command": "", "publishScript": ""},
    "kanban": {"name": "看板", "app": "VS Code", "command": "npm run dev", "publishScript": "build"},
}


class PublishCancelled(Exception):
    pass


def fresh_profile():
    return {"id": str(uuid.uuid4()), "name": "新项目", "root": "", "components": [
        {"name": n, "app": a, "path": p, "command": c, "open": True, "run": False}
        for n, a, p, c in DEFAULTS], "isDraft": True}


def normalize(raw):
    result, seen = [], set()
    for entry in raw if isinstance(raw, list) else [raw]:
        entries = entry.get("value", []) if isinstance(entry, dict) and "value" in entry else [entry]
        for profile in entries:
            if not isinstance(profile, dict) or not profile.get("id") or profile["id"] in seen:
                continue
            seen.add(profile["id"])
            profile = copy.deepcopy(profile)
            components = profile.get("components")
            if isinstance(components, list):
                profile["components"] = [c for c in components if isinstance(c, dict)]
            else:
                profile["components"] = [
                    {"name": n, "app": a, "path": p, "command": command, "open": True, "run": False}
                    for n, a, p, command in DEFAULTS
                ]
            result.append(profile)
    return result


def safe_name(value):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip(" .") or "未命名"


def target_path(profile, component):
    path = Path(component.get("path", ""))
    return path if path.is_absolute() else Path(profile["root"]) / path


def node_requirement(target):
    for filename in (".nvmrc", ".node-version"):
        try:
            lines = (target / filename).read_text(encoding="utf-8-sig").splitlines()
        except (OSError, ValueError):
            continue
        for line in lines:
            version = line.split("#", 1)[0].strip()
            if version:
                return version
    try:
        package = json.loads((target / "package.json").read_text(encoding="utf-8-sig"))
        engines = package.get("engines", {}) if isinstance(package, dict) else {}
        required = engines.get("node", "") if isinstance(engines, dict) else ""
        return required.strip() if isinstance(required, str) else ""
    except (OSError, ValueError):
        return ""


def find_nvm():
    executable = shutil.which("nvm.exe")
    if executable:
        return Path(executable)
    homes = [os.getenv("NVM_HOME")]
    if sys.platform == "win32":
        import winreg

        for hive, key in ((winreg.HKEY_CURRENT_USER, "Environment"), (winreg.HKEY_LOCAL_MACHINE,
                          r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")):
            try:
                with winreg.OpenKey(hive, key) as registry_key:
                    homes.append(os.path.expandvars(winreg.QueryValueEx(registry_key, "NVM_HOME")[0]))
            except OSError:
                pass
    homes.extend(str(Path(directory) / "nvm") for name in ("APPDATA", "LOCALAPPDATA", "PROGRAMFILES")
                 if (directory := os.getenv(name)))
    homes.append(r"C:\nvm")
    return next((path for home in homes if home and (path := Path(home) / "nvm.exe").is_file()), None)


def nvm_settings(nvm):
    try:
        lines = nvm.with_name("settings.txt").read_text(encoding="utf-8-sig").splitlines()
    except (OSError, ValueError):
        return {}
    result = {}
    for line in lines:
        key, delimiter, value = line.partition(":")
        if delimiter:
            result[key.strip()] = os.path.expandvars(value.strip())
    return result


def node_version(value):
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:\+[\w.-]+)?", value, re.I)
    return tuple(map(int, match.groups())) if match else None


def node_version_text(version):
    return ".".join(map(str, version)) if version else ""


def node_range(requirement):
    version = r"v?(?:\d+|[x*])(?:\.(?:\d+|[x*])){0,2}(?:\+[\w.-]+)?"
    alternatives = []
    for interval in requirement.lower().split("||"):
        interval = re.sub(rf"({version})\s+-\s+({version})", r">=\1 <=\2", interval)
        interval = re.sub(r"([<>]=?|[=~^])\s+", r"\1", interval)
        bounds = []
        for token in interval.split():
            match = re.fullmatch(rf"(<=|>=|<|>|=|~>?|\^)?({version})", token)
            if not match:
                raise ValueError("无法识别 Node 版本要求：" + requirement)
            operator, partial = match.groups()
            digits = re.match(r"v?(\d+(?:\.\d+){0,2})", partial)
            parts = [int(value) for value in digits[1].split(".")] if digits else []
            if not parts:
                if operator in ("<", ">"):
                    bounds.append(("<", (0, 0, 0)))
                continue
            size = len(parts)
            lower = tuple(parts + [0] * (3 - size))
            ceiling = list(lower)
            if operator == "^":
                significant = next((i for i, value in enumerate(parts) if value), size - 1)
            elif operator in ("~", "~>"):
                significant = min(size - 1, 1)
            else:
                significant = size - 1
            ceiling[significant] += 1
            upper = tuple(ceiling[:significant + 1] + [0] * (2 - significant))
            if operator in ("~", "~>", "^") or (operator in (None, "=") and size < 3):
                bounds.extend(((">=", lower), ("<", upper)))
            elif operator == ">" and size < 3:
                bounds.append((">=", upper))
            elif operator == "<=" and size < 3:
                bounds.append(("<", upper))
            else:
                bounds.append((operator or "=", lower))
        alternatives.append(bounds)
    return alternatives


def matches_node_range(version, alternatives):
    from operator import eq, ge, gt, le, lt

    compare = {"=": eq, ">": gt, ">=": ge, "<": lt, "<=": le}
    return any(all(compare[operator](version, bound) for operator, bound in bounds) for bounds in alternatives)


def npm_cli(node):
    return node.parent / "node_modules/npm/bin/npm-cli.js"


def nvm_nodes(nvm, settings):
    root = Path(settings.get("root") or nvm.parent)
    try:
        return {version: node for folder in root.glob("v*")
                if (version := node_version(folder.name)) and (node := folder / "node.exe").is_file()
                and npm_cli(node).is_file()}
    except OSError:
        return {}


def active_node():
    path = shutil.which("node.exe")
    if not path or sys.platform != "win32":
        return None, None
    # Inspect the executable without starting a process on the QML thread.
    api = ctypes.windll.version
    filename = ctypes.c_wchar_p(path)
    size = api.GetFileVersionInfoSizeW(filename, None)
    if not size:
        return Path(path), None
    data = ctypes.create_string_buffer(size)
    if not api.GetFileVersionInfoW(filename, 0, size, data):
        return Path(path), None
    info, length = ctypes.c_void_p(), ctypes.c_uint()
    if not api.VerQueryValueW(data, ctypes.c_wchar_p("\\"), ctypes.byref(info), ctypes.byref(length)) or length.value < 16:
        return Path(path), None
    fields = ctypes.cast(info, ctypes.POINTER(ctypes.c_uint32))
    return Path(path), (fields[2] >> 16, fields[2] & 0xffff, fields[3] >> 16)


def installed_node_versions():
    nvm = find_nvm()
    node, version = active_node()
    available = nvm_nodes(nvm, nvm_settings(nvm)) if nvm else {}
    for folder in (DATA / "node-runtimes").glob("v*"):
        cached_version = node_version(folder.name)
        cached_node = folder / "node.exe"
        if cached_version and cached_node.is_file() and npm_cli(cached_node).is_file():
            available.setdefault(cached_version, cached_node)
    if version and node and npm_cli(node).is_file():
        available.setdefault(version, node.resolve())
    return nvm, version, available


def node_alias(requirement):
    return requirement in ("node", "latest", "lts") or requirement.startswith("lts/")


@lru_cache(maxsize=1)
def local_node_versions():
    resource = Path(getattr(sys, "_MEIPASS", BASE)) / "qml" / "assets" / "node-versions.json"
    try:
        values = json.loads(resource.read_text(encoding="utf-8"))
        return tuple(sorted({node_version(value) for value in values
                             if isinstance(value, str) and re.fullmatch(r"\d+\.\d+\.\d+", value)}, reverse=True))
    except (OSError, ValueError, TypeError):
        return ()


def resolve_node_version(requirement, available):
    alias = requirement.lower() if node_alias(requirement.lower()) else ""
    allowed = node_range(requirement) if not alias else []
    if not alias:
        installed = [version for version in available if matches_node_range(version, allowed)]
        if installed:
            return max(installed)
        exact = node_version(requirement)
        if exact:
            return exact
    if alias.startswith("lts"):
        raise RuntimeError("本地版本列表不包含 LTS 标签，请在组件配置中选择具体 Node 版本")
    candidates = [version for version in local_node_versions()
                  if alias or matches_node_range(version, allowed)]
    if not candidates:
        raise RuntimeError("没有找到匹配的 Node.js 版本：" + requirement)
    return max(candidates)


def component_environment(profile, component, runtime=None):
    target = target_path(profile, component)
    info = {"hasPackage": False, "needsInit": False, "nodeVersion": "", "nodeRequirement": "",
            "activeNodeVersion": "", "nodeVersionMissing": False, "nvmAvailable": False}
    if not profile.get("root") or not component.get("path") or not (target / "package.json").is_file():
        return info
    nvm, active_version, available = runtime if runtime is not None else installed_node_versions()
    requirement = str(component.get("nodeVersionOverride") or "").strip() or node_requirement(target)
    info.update(hasPackage=True, needsInit=not (target / "node_modules").is_dir(),
                nodeVersion=requirement, nodeRequirement=requirement, nvmAvailable=bool(nvm),
                activeNodeVersion=node_version_text(active_version))
    try:
        if node_alias(requirement.lower()):
            info["nodeVersionMissing"] = not available
        else:
            allowed = node_range(requirement)
            info["nodeVersionMissing"] = not any(matches_node_range(version, allowed) for version in available)
    except ValueError:
        info["nodeVersionMissing"] = True
    return info


def find_project(path):
    if path.is_file() and path.suffix.lower() == ".csproj":
        return path
    root = path.parent if path.is_file() else path
    candidates = [p for p in root.rglob("*.csproj") if not any(x.lower() in ("bin", "obj", "test", "tests") for x in p.parts)]
    preferred = [p for p in candidates if re.search(r"(Web\.Host|Api|Service|Host)$", p.stem, re.I)]
    for p in preferred + candidates:
        try:
            content = p.read_text(encoding="utf-8-sig")
            if "Microsoft.NET.Sdk.Web" in content or re.search(r"<OutputType>Exe</OutputType>", content, re.I):
                return p
        except OSError:
            pass
    raise RuntimeError("未找到可运行的 .csproj，请将路径设为入口项目文件")


def ide_target(component, path):
    if component.get("app") == "Visual Studio" and path.is_dir():
        files = sorted(path.glob("*.sln")) or sorted(path.rglob("*.sln")) or sorted(path.rglob("*.csproj"))
        return files[0] if files else path
    return path


IDE_FILES = {"Visual Studio": "devenv.exe", "VS Code": "Code.exe", "HBuilderX": "HBuilderX.exe"}


def find_ide(app):
    if app == "VS Code":
        code_command = shutil.which("code.cmd")
        options = [shutil.which("Code.exe"),
                   Path(code_command).parent.parent / "Code.exe" if code_command else None,
                   Path(os.getenv("LOCALAPPDATA", "")) / "Programs/Microsoft VS Code/Code.exe",
                   Path(os.getenv("PROGRAMFILES", "")) / "Microsoft VS Code/Code.exe"]
    elif app == "HBuilderX":
        options = [shutil.which("HBuilderX.exe"), Path(os.getenv("LOCALAPPDATA", "")) / "Programs/HBuilderX/HBuilderX.exe",
                   Path(r"D:\HBuilderX\HBuilderX.exe"), Path(r"C:\HBuilderX\HBuilderX.exe")]
    else:
        pf86 = Path(os.getenv("ProgramFiles(x86)", r"C:\Program Files (x86)"))
        vswhere = pf86 / "Microsoft Visual Studio/Installer/vswhere.exe"
        if vswhere.exists():
            try:
                result = external_run([str(vswhere), "-products", "*", "-utf8", "-find", r"Common7\IDE\devenv.exe"],
                                      capture_output=True, encoding="utf-8-sig", timeout=5, creationflags=CREATE_NO_WINDOW)
                for path in result.stdout.splitlines():
                    if Path(path).is_file():
                        return path
            except (OSError, UnicodeError, subprocess.TimeoutExpired):
                pass
        options = [shutil.which("devenv.exe")]
    return next((str(p) for p in options if p and Path(p).is_file()), None)


def external_environment():
    """Build an environment that does not point external apps at bundled DLLs."""
    env = dict(os.environ)
    if not getattr(sys, "frozen", False):
        return env
    keys = ("PYTHONHOME", "PYTHONPATH", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH",
            "QML2_IMPORT_PATH", "QML_IMPORT_PATH", "_MEIPASS2")
    for key in keys:
        env.pop(key, None)
    bundle = Path(getattr(sys, "_MEIPASS", "")).resolve()
    path_parts = []
    for value in env.get("PATH", "").split(os.pathsep):
        try:
            candidate = Path(value).resolve()
            if bundle and (candidate == bundle or bundle in candidate.parents):
                continue
        except (OSError, ValueError):
            pass
        path_parts.append(value)
    env["PATH"] = os.pathsep.join(path_parts)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def external_popen(command, cwd=None, creationflags=0):
    return subprocess.Popen([str(item) for item in command], cwd=str(cwd) if cwd else None,
                            env=external_environment(), close_fds=True, creationflags=creationflags)


def external_run(command, cwd=None, **kwargs):
    return subprocess.run([str(item) for item in command], cwd=str(cwd) if cwd else None,
                          env=external_environment(), **kwargs)


@contextmanager
def shell_apartment():
    ole = ctypes.windll.ole32
    result = ole.CoInitializeEx(None, 2)
    # Qt may already have selected a different COM apartment on this thread.
    if result < 0 and result & 0xffffffff != 0x80010106:
        raise OSError(f"COM 初始化失败（0x{result & 0xffffffff:08X}）")
    try:
        yield
    finally:
        if result >= 0:
            ole.CoUninitialize()


def shell_execute(verb, program, args, cwd):
    parameters = subprocess.list2cmdline([str(arg) for arg in args]) or None
    execute = ctypes.windll.shell32.ShellExecuteW
    execute.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p,
                        ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_int]
    execute.restype = ctypes.c_ssize_t
    with shell_apartment():
        return execute(None, verb, str(program), parameters, str(cwd) if cwd else None, 1)


def start_elevated(program, args, cwd, label):
    result = shell_execute("runas", program, args, cwd)
    if result <= 32:
        if result == 5:
            raise RuntimeError(label + "：Windows 拒绝了管理员启动（代码 5）。请从管理员 PowerShell 启动 DevMate 后重试")
        raise RuntimeError("管理员启动 " + label + " 失败（代码 " + str(result) + "）")


def shell_open(program, args=None, cwd=None, label="目标"):
    result = shell_execute("open", program, args or [], cwd)
    if result <= 32:
        raise OSError("打开" + label + "失败（Windows Shell 代码 " + str(result) + "）")


def open_in_explorer(folder):
    # Resolve the desktop view's Shell object so Explore runs in the existing
    # Explorer session, without starting a child explorer.exe.
    script = """
$ErrorActionPreference = 'Stop'
try {
    $shell = New-Object -ComObject Shell.Application
    $hwnd = 0
    $desktop = $shell.Windows().FindWindowSW(0, 0, 8, [ref]$hwnd, 1)
    if (!$desktop) { throw 'Explorer desktop session unavailable' }
    $desktop.Document.Application.Explore($env:PROJECT_MANAGER_EXPLORE_PATH)
} catch {
    [Console]::OutputEncoding = [Text.Encoding]::UTF8
    [Console]::WriteLine($_.Exception.Message)
    exit 1
}
"""
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    env = external_environment()
    env["PROJECT_MANAGER_EXPLORE_PATH"] = str(folder)
    result = subprocess.run(
        [str(powershell), "-NoProfile", "-NonInteractive", "-STA", "-EncodedCommand",
         base64.b64encode(script.encode("utf-16-le")).decode("ascii")],
        cwd=powershell.parent, env=env, creationflags=CREATE_NO_WINDOW,
        capture_output=True, timeout=12,
    )
    if result.returncode:
        detail = result.stdout.decode("utf-8", errors="replace").strip()
        try:
            shell = ctypes.OleDLL("shell32")
            item = ctypes.c_void_p()
            with shell_apartment():
                try:
                    shell.SHParseDisplayName(ctypes.c_wchar_p(str(folder)), None, ctypes.byref(item), 0, None)
                    shell.SHOpenFolderAndSelectItems(item, 0, None, 0)
                finally:
                    if item:
                        ctypes.windll.ole32.CoTaskMemFree(item)
        except OSError as exc:
            raise OSError(detail or f"无法连接桌面资源管理器（退出码 0x{result.returncode & 0xffffffff:08X}）") from exc


def is_administrator():
    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def open_visual_studio(ide, target, run, elevated):
    args = [str(target)]
    if run:
        args += ["/Command", "Debug.StartWithoutDebugging"]
    if elevated and not is_administrator():
        start_elevated(ide, args, Path(ide).parent, "Visual Studio")
    else:
        external_popen([ide, *args], Path(ide).parent)


class Manager(QObject):
    profilesChanged = Signal()
    currentChanged = Signal()
    themeChanged = Signal()
    petEnabledChanged = Signal()
    reminderSettingsChanged = Signal()
    statusChanged = Signal()
    logChanged = Signal()
    publishingChanged = Signal()
    statusReady = Signal(str)
    logReady = Signal(str)
    finishReady = Signal(str)
    svnChanged = Signal()
    svnMessageReady = Signal(str)
    svnFinished = Signal(str)
    launchChanged = Signal()
    launchDone = Signal()
    mainWindowRequested = Signal()
    feedback = Signal(str, str)
    directoryCandidatesChanged = Signal()
    publishJobsChanged = Signal()
    publishJobLogReady = Signal(str, str)
    publishJobFinished = Signal(str, str)
    runJobsChanged = Signal()
    runViewChanged = Signal()
    runStarted = Signal()
    runJobRequested = Signal(object, object, int)
    runJobFinished = Signal(str, object, str)
    runJobListening = Signal(str, object, str, int)
    initJobsChanged = Signal()
    initJobUpdate = Signal(str, str, str)
    initJobFinished = Signal(str, str)
    nodeCatalogChanged = Signal()

    def __init__(self):
        super().__init__()
        DATA.mkdir(exist_ok=True)
        self._workbench = Workbench(DATA, self)
        self._workbench.notice.connect(self.feedback)
        try:
            self._profiles = normalize(json.loads(PROJECTS.read_text(encoding="utf-8-sig")))
        except (OSError, ValueError):
            self._profiles = []
        if not self._profiles:
            self._profiles = [fresh_profile()]
        self._index = 0
        try:
            settings = json.loads(SETTINGS.read_text(encoding="utf-8-sig"))
            theme = settings.get("theme")
        except (OSError, ValueError):
            settings = {}
            theme = None
        self._theme = theme if theme in ("白色", "数码宝贝") else "白色"
        paths = settings.get("idePaths")
        self._ide_paths = {app: paths[app] for app in IDE_FILES
                           if isinstance(paths, dict) and isinstance(paths.get(app), str)}
        self._pet_enabled = bool(settings.get("petEnabled", True))
        self._drink_reminder_enabled = bool(settings.get("drinkReminderEnabled", False))
        self._drink_interval = max(5, min(240, int(settings.get("drinkInterval", 45))))
        self._stand_reminder_enabled = bool(settings.get("standReminderEnabled", False))
        self._stand_interval = max(5, min(240, int(settings.get("standInterval", 60))))
        self._status = "就绪"
        self._log = ""
        self._publish_jobs = {}
        self._publish_view_key = ""
        self._publish_lock = threading.Lock()
        self._run_jobs = {}
        self._run_view_key = ""
        self._run_lock = threading.Lock()
        self._run_log_timer = QTimer(self)
        self._run_log_timer.setInterval(150)
        self._run_log_timer.timeout.connect(self._refresh_run_logs)
        self._init_jobs = {}
        self._node_setup_lock = threading.Lock()
        self._initialized_nodes = {}
        self._node_catalog = [{"version": node_version_text(version)} for version in local_node_versions()]
        self._svn_busy = False
        self._svn_message = ""
        self._svn_profile_id = ""
        self._svn_state = self._read_svn_state()
        self._launch_busy = False
        self._directory_candidates = []
        self.statusReady.connect(self.set_status)
        self.publishJobLogReady.connect(self._set_publish_job_log)
        self.publishJobFinished.connect(self._finish_publish_job)
        self.runJobsChanged.connect(self.runViewChanged)
        self.runJobRequested.connect(self._start_run_job)
        self.runJobFinished.connect(self._finish_run_job)
        self.runJobListening.connect(self._set_run_job_listening)
        self.initJobUpdate.connect(self._update_init_job)
        self.initJobFinished.connect(self._finish_init_job)
        self.svnMessageReady.connect(self._set_svn_message)
        self.svnFinished.connect(self._finish_svn)
        self.launchDone.connect(self._finish_launch)

    @Property(QObject, constant=True)
    def workbench(self):
        return self._workbench

    @Property(str, constant=True)
    def windowTitle(self):
        # Keep the legacy launcher's window contract, including existing automation.
        if getattr(sys, "frozen", False) and Path(sys.executable).name == "项目管理器.exe":
            return "项目管理器"
        return "DevMate"

    @Property("QVariantList", notify=profilesChanged)
    def sidebarProfiles(self):
        return [dict(id=p["id"], name=p["name"], draft=bool(p.get("isDraft")),
                     linked=bool(p.get("root")), index=i) for i, p in enumerate(self._profiles)]

    @Property("QVariantList", notify=profilesChanged)
    def profiles(self):
        return [{"name": p["name"], "draft": bool(p.get("isDraft"))} for p in self._profiles]

    @Slot("QVariant", result=int)
    def profileIndex(self, project_id):
        return next((i for i, p in enumerate(self._profiles) if p["id"] == project_id), -1)

    @Property("QVariantMap", notify=currentChanged)
    def current(self):
        profile = copy.deepcopy(self._profiles[self._index])
        runtime = installed_node_versions() if profile.get("root") else None
        for component in profile.get("components", []):
            component.update(component_environment(profile, component, runtime))
        return profile

    @Property("QStringList", notify=currentChanged)
    def nodeVersions(self):
        try:
            _, _, available = installed_node_versions()
            return [node_version_text(v) for v in sorted(available, reverse=True)]
        except Exception:
            return []

    @Property(int, notify=currentChanged)
    def currentIndex(self):
        return self._index

    @Slot(result="QVariantList")
    def nodeCatalogSnapshot(self):
        # QML sequence properties re-read their getter on each indexed access.
        return self.nodeCatalog

    @Property("QVariantList", notify=nodeCatalogChanged)
    def nodeCatalog(self):
        _, _, installed = installed_node_versions()
        rows = {item["version"]: dict(item) for item in self._node_catalog}
        for version in installed:
            value = node_version_text(version)
            rows.setdefault(value, {"version": value})
        for value, item in rows.items():
            item["installed"] = node_version(value) in installed
            item["label"] = value + (" · 已安装" if item["installed"] else " · 自动下载")
        return sorted(rows.values(), key=lambda row: node_version(row["version"]), reverse=True)

    @Property(str, notify=themeChanged)
    def theme(self):
        return self._theme

    @Property(bool, notify=petEnabledChanged)
    def petEnabled(self):
        return self._pet_enabled

    @Property(bool, notify=reminderSettingsChanged)
    def drinkReminderEnabled(self):
        return self._drink_reminder_enabled

    @Property(int, notify=reminderSettingsChanged)
    def drinkInterval(self):
        return self._drink_interval

    @Property(bool, notify=reminderSettingsChanged)
    def standReminderEnabled(self):
        return self._stand_reminder_enabled

    @Property(int, notify=reminderSettingsChanged)
    def standInterval(self):
        return self._stand_interval

    @Property(str, notify=statusChanged)
    def status(self):
        return self._status

    @Property(str, notify=logChanged)
    def log(self):
        return self._log

    @Property(bool, notify=publishingChanged)
    def publishing(self):
        return any(job.get("running") for job in self._publish_jobs.values())

    @Property("QVariantMap", notify=publishJobsChanged)
    def publishStates(self):
        return {key: {"running": bool(job.get("running")), "status": job.get("status", "")}
                for key, job in self._publish_jobs.items()}

    @Property("QVariantMap", notify=publishJobsChanged)
    def publishView(self):
        job = self._publish_jobs.get(self._publish_view_key)
        if not job:
            return {"key": "", "running": False, "status": "", "phase": "stopped", "url": "", "log": "",
                    "profileName": "", "componentName": "", "startedMs": 0, "finishedMs": 0}
        return {"key": self._publish_view_key, "running": bool(job.get("running")),
                "status": job.get("status", ""), "log": job.get("log", ""),
                "profileName": job.get("profileName", ""), "componentName": job.get("componentName", ""),
                "startedMs": job.get("startedMs", 0), "finishedMs": job.get("finishedMs", 0)}

    @Property("QVariantMap", notify=runJobsChanged)
    def runStates(self):
        return {key: {"running": bool(job.get("running")), "status": job.get("status", ""),
                      "phase": job.get("phase", "stopped"), "url": job.get("url", "")}
                for key, job in self._run_jobs.items()}

    @Property("QVariantMap", notify=runViewChanged)
    def runView(self):
        job = self._run_jobs.get(self._run_view_key)
        if not job:
            return {"key": "", "running": False, "status": "", "log": "",
                    "profileName": "", "componentName": "", "command": "",
                    "startedMs": 0, "finishedMs": 0}
        return {"key": self._run_view_key, "running": bool(job.get("running")),
                "status": job.get("status", ""), "phase": job.get("phase", "stopped"),
                "url": job.get("url", ""),
                "log": job.get("log", ""),
                "profileName": job.get("profileName", ""), "componentName": job.get("componentName", ""),
                "command": job.get("command", ""), "startedMs": job.get("startedMs", 0),
                "finishedMs": job.get("finishedMs", 0)}

    @Property("QVariantMap", notify=initJobsChanged)
    def initStates(self):
        return {key: {"running": bool(job.get("running")), "status": job.get("status", ""),
                      "log": job.get("log", "")}
                for key, job in self._init_jobs.items()}

    @Property("QVariantList", notify=directoryCandidatesChanged)
    def directoryCandidates(self):
        return copy.deepcopy(self._directory_candidates)

    @Property("QVariantMap", notify=currentChanged)
    def svnConfig(self):
        p = self._profiles[self._index]
        config = p.get("svn", {})
        path = config.get("path") or p.get("root", "")
        return {"path": path, "enabled": config.get("enabled", True),
                "autoUpdate": config.get("autoUpdate", True),
                "url": repository_url(path) if path and Path(path).exists() else ""}

    @Property(bool, notify=svnChanged)
    def svnBusy(self):
        return self._svn_busy

    @Property(str, notify=svnChanged)
    def svnMessage(self):
        return self._svn_message

    @Property(bool, notify=launchChanged)
    def launchBusy(self):
        return self._launch_busy

    def _read_svn_state(self):
        try:
            return json.loads(SVN_STATE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    @Slot(str, bool, bool)
    def setSvnConfig(self, path, enabled, auto_update):
        p = self._profiles[self._index]
        p["svn"] = {"path": path.strip(), "enabled": enabled, "autoUpdate": auto_update}
        if not p.get("isDraft"):
            self.save_profiles()
        self.currentChanged.emit()
        self.set_status("SVN 设置已保存")

    @Slot()
    def updateSvn(self):
        self._start_svn_update(copy.deepcopy(self._profiles[self._index]))

    def auto_update_svn(self):
        if os.getenv("PROJECT_MANAGER_DISABLE_AUTO_SVN") == "1":
            return
        today = datetime.now().strftime("%Y-%m-%d")
        for p in self._profiles:
            config = p.get("svn", {})
            path = config.get("path") or p.get("root", "")
            if (not p.get("isDraft") and config.get("enabled", True)
                    and config.get("autoUpdate", True) and path
                    and working_copy(path) and self._svn_state.get(p["id"]) != today):
                self._start_svn_update(copy.deepcopy(p), automatic=True)
                break

    def _start_svn_update(self, profile, automatic=False):
        if self._svn_busy:
            self.set_status("SVN 更新正在进行，请稍候")
            return
        path = Path(profile.get("svn", {}).get("path") or profile.get("root", ""))
        if not path.is_dir() or not working_copy(path):
            self.set_status("该方案目录不是 SVN 工作副本")
            return
        program = tortoise_proc()
        if not program:
            self.set_status("未找到 TortoiseSVN，请安装 TortoiseSVN 或配置 svn.exe")
            return
        registry_error = tortoise_registry_error()
        if registry_error:
            self.set_status(registry_error)
            return
        self._svn_busy = True
        self._svn_profile_id = profile["id"]
        self._svn_message = profile["name"] + "：正在更新~"
        self.svnChanged.emit()
        self.set_status(self._svn_message)
        def work():
            try:
                proc = subprocess.Popen([program, "/command:update", "/path:" + str(path), "/closeonend:1"], cwd=path)
                code = proc.wait()
                result = profile["name"] + ("：SVN 更新窗口已关闭" if code == 0 else "：SVN 更新窗口异常结束（代码 " + str(code) + "）")
            except Exception as exc:
                result = profile["name"] + "：SVN 更新启动失败：" + str(exc)
            self.svnFinished.emit(result)
        threading.Thread(target=work, daemon=True).start()
        self._svn_state[profile["id"]] = datetime.now().strftime("%Y-%m-%d")
        SVN_STATE.write_text(json.dumps(self._svn_state, ensure_ascii=False, indent=2), encoding="utf-8")

    def _set_svn_message(self, message):
        self._svn_message = message
        self.svnChanged.emit()

    def _finish_svn(self, message):
        self._svn_busy = False
        self._svn_message = message
        self.svnChanged.emit()
        self.set_status(message)
        QTimer.singleShot(300, self.auto_update_svn)

    @Slot(int, result=str)
    def svnCommitMessage(self, component_index):
        p = self._profiles[self._index]
        if 0 <= component_index < len(p["components"]):
            path = target_path(p, p["components"][component_index])
            return agent_message(path)
        return ""

    @Slot(int, str)
    def svnCommit(self, component_index, message):
        p = self._profiles[self._index]
        if not 0 <= component_index < len(p["components"]):
            return
        path = target_path(p, p["components"][component_index])
        program = tortoise_proc()
        if not path.is_dir() or not working_copy(path) or not program:
            self.set_status("无法打开 SVN 提交：目录或 TortoiseSVN 不可用")
            return
        registry_error = tortoise_registry_error()
        if registry_error:
            self.set_status(registry_error)
            return
        args = [program, "/command:commit", "/path:" + str(path)]
        if message.strip():
            log_file = DATA / ("svn-commit-" + safe_name(p["id"]) + ".txt")
            log_file.write_text(message.strip(), encoding="utf-8-sig")
            args.append("/logmsgfile:" + str(log_file))
        subprocess.Popen(args, cwd=path)
        self.set_status("已打开 " + p["components"][component_index]["name"] + " 的 SVN 提交窗口，请确认文件和日志")

    @Slot(str)
    def svnBrowse(self, action):
        if action not in ("repostatus", "log", "repobrowser"):
            return
        p = self._profiles[self._index]
        path = Path(p.get("svn", {}).get("path") or p.get("root", ""))
        program = tortoise_proc()
        if not path.is_dir() or not working_copy(path) or not program:
            self.set_status("无法打开 SVN 窗口：目录或 TortoiseSVN 不可用")
            return
        registry_error = tortoise_registry_error()
        if registry_error:
            self.set_status(registry_error)
            return
        subprocess.Popen([program, "/command:" + action, "/path:" + str(path)], cwd=path)
        labels = {"repostatus": "改动窗口", "log": "提交历史", "repobrowser": "仓库浏览器"}
        self.set_status("已打开 SVN " + labels[action])

    def set_status(self, value):
        self._status = value
        self.statusChanged.emit()
        errors = ("失败", "无法", "不是 SVN", "未找到", "请填写", "拒绝", "异常", "错误")
        if any(word in value for word in errors):
            self.feedback.emit("error", "操作失败！")
        elif not value.startswith("正在"):
            if "发布成功" in value:
                self.feedback.emit("success", "发布成功！")
            elif "更新窗口已关闭" in value:
                self.feedback.emit("success", "更新成功！")
            elif "已保存" in value or "设置已保存" in value:
                self.feedback.emit("success", "保存成功！")
            elif "已删除" in value:
                self.feedback.emit("success", "删除成功！")
            elif "已打开" in value:
                self.feedback.emit("success", "打开成功！")
            elif "已处理" in value:
                self.feedback.emit("success", "执行成功！")
            elif "已切换" in value or "已开启" in value or "已关闭" in value:
                self.feedback.emit("success", "设置成功！")
            elif "完成" in value:
                self.feedback.emit("success", "操作成功！")

    def save_profiles(self):
        saved = [{k: v for k, v in p.items() if k != "isDraft"} for p in self._profiles if not p.get("isDraft")]
        temp = PROJECTS.with_suffix(".json.tmp")
        temp.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(PROJECTS)

    @Slot(int)
    def select(self, index):
        if 0 <= index < len(self._profiles):
            self._index = index
            self.currentChanged.emit()

    @Slot(result=bool)
    def add(self):
        from PySide6.QtWidgets import QFileDialog
        chosen = QFileDialog.getExistingDirectory(None, "选择新项目总目录", str(BASE))
        if not chosen:
            return False
        profile = fresh_profile()
        profile["root"] = chosen
        profile["name"] = Path(chosen).name or "新项目"
        if self._profiles[self._index].get("isDraft"):
            self._profiles[self._index] = profile
        else:
            self._profiles.append(profile)
            self._index = len(self._profiles) - 1
        self._scan_directory(Path(chosen))
        self.profilesChanged.emit()
        self.currentChanged.emit()
        return True

    @Slot()
    def cancelDraft(self):
        if not self._profiles[self._index].get("isDraft"):
            return
        self._profiles.pop(self._index)
        if not self._profiles:
            self._profiles.append(fresh_profile())
        self._index = min(self._index, len(self._profiles) - 1)
        self.profilesChanged.emit()
        self.currentChanged.emit()

    @Slot()
    def deleteCurrent(self):
        self._profiles.pop(self._index)
        if not self._profiles:
            self._profiles.append(fresh_profile())
        self._index = min(self._index, len(self._profiles) - 1)
        self.save_profiles()
        self.profilesChanged.emit()
        self.currentChanged.emit()
        self.set_status("方案已删除")

    @Slot(str, str)
    def editProfile(self, name, root):
        p = self._profiles[self._index]
        p["name"], p["root"] = name, root
        self.profilesChanged.emit()
        self.currentChanged.emit()

    @Slot(int, str, "QVariant")
    def editComponent(self, index, key, value):
        components = self._profiles[self._index]["components"]
        if 0 <= index < len(components) and key in ("open", "run", "elevated", "name", "app", "path", "command", "publishScript", "nodeVersionOverride"):
            components[index][key] = value
            self.currentChanged.emit()

    @Slot(str, str, str, str, result=bool)
    def addComponent(self, name, path, app, command):
        profile = self._profiles[self._index]
        name, path = name.strip(), path.strip()
        if not name or not path:
            self.set_status("请填写组件名称和路径")
            return False
        app = app if app in ("Visual Studio", "VS Code", "HBuilderX") else "VS Code"
        command = command.strip()
        if app == "VS Code" and not command:
            command = "npm run dev"
        profile["components"].append({"name": name, "app": app,
                                      "path": path, "command": command,
                                      "publishScript": "", "open": True, "run": False})
        if not profile.get("isDraft"):
            self.save_profiles()
        self.currentChanged.emit()
        return True

    @Slot(result=str)
    def chooseComponentDirectory(self):
        from PySide6.QtWidgets import QFileDialog
        profile = self._profiles[self._index] if self._profiles else {}
        root = profile.get("root") or str(BASE)
        return QFileDialog.getExistingDirectory(None, "选择组件目录", root)

    @Slot(str, result=bool)
    def componentHasPackage(self, path):
        if not path.strip():
            return False
        return (target_path(self._profiles[self._index], {"path": path.strip()}) / "package.json").is_file()

    @Slot(int, str)
    def setComponentNodeVersion(self, index, version):
        components = self._profiles[self._index]["components"]
        if 0 <= index < len(components):
            components[index]["nodeVersionOverride"] = str(version or "").strip()
            if not self._profiles[self._index].get("isDraft"):
                self.save_profiles()
            self.currentChanged.emit()

    @Slot(int, result=bool)
    def removeComponent(self, index):
        profile = self._profiles[self._index]
        components = profile["components"]
        if not 0 <= index < len(components):
            return False
        indices = [i for i in range(len(components)) if i != index]
        if not self._remap_component_jobs(profile, indices):
            return False
        components.pop(index)
        if not profile.get("isDraft"):
            self.save_profiles()
        self.currentChanged.emit()
        self.set_status("组件已删除")
        return True

    def _component_busy(self, index):
        key = self._profiles[self._index]["id"] + "::" + str(index)
        return any(jobs.get(key, {}).get("running") for jobs in (self._init_jobs, self._run_jobs, self._publish_jobs))

    def _valid_node_selection(self, version):
        return not version or any(row["version"] == version for row in self.nodeCatalog)

    @Slot(int, str, result=bool)
    def selectComponentNodeVersion(self, index, version):
        components = self._profiles[self._index]["components"]
        if not 0 <= index < len(components) or self._component_busy(index):
            self.set_status("请等待组件任务结束后修改配置")
            return False
        version = version.strip()
        if not self._valid_node_selection(version):
            self.set_status("请从版本列表选择 Node 版本")
            return False
        self.setComponentNodeVersion(index, version)
        if version and self.componentHasPackage(components[index]["path"]) and node_version(version) not in installed_node_versions()[2]:
            self._start_component_init(index, node_only=True)
        return True

    @Slot(int, str, str, str, str, str, result=bool)
    def saveComponentConfig(self, index, name, path, app, command, version):
        profile = self._profiles[self._index]
        components = profile["components"]
        if not 0 <= index < len(components) or self._component_busy(index):
            self.set_status("请等待组件任务结束后修改配置")
            return False
        if not name.strip() or not path.strip() or app not in ("Visual Studio", "VS Code", "HBuilderX"):
            self.set_status("请填写组件名称、选择目录和开发工具")
            return False
        version = version.strip()
        if version != components[index].get("nodeVersionOverride", "") and not self._valid_node_selection(version):
            self.set_status("请从版本列表选择 Node 版本")
            return False
        components[index].update(name=name.strip(), path=path.strip(), app=app,
                                 command=command.strip(), nodeVersionOverride=version)
        if not profile.get("isDraft"):
            self.save_profiles()
        self.currentChanged.emit()
        if version and self.componentHasPackage(path) and node_version(version) not in installed_node_versions()[2]:
            self._start_component_init(index, node_only=True)
        return True

    @Slot(int)
    def openComponent(self, index):
        profile = copy.deepcopy(self._profiles[self._index])
        if not 0 <= index < len(profile["components"]):
            return
        component = profile["components"][index]
        component.update(open=True, run=False)
        def work():
            try:
                self.launch(profile, component, index)
            except Exception as exc:
                self.statusReady.emit("打开失败：" + str(exc))
                self.feedback.emit("error", "打开失败！")
        threading.Thread(target=work, daemon=True).start()

    def _remap_component_jobs(self, profile, indices):
        prefix = profile["id"] + "::"
        keys = {prefix + str(old): prefix + str(new) for new, old in enumerate(indices)}
        groups = (self._init_jobs, self._run_jobs, self._publish_jobs)
        if self._launch_busy or any(job["running"] for jobs in groups for key, job in jobs.items()
                                   if key.startswith(prefix) and key != keys.get(key)):
            self.set_status("请等待组件任务结束后再调整组件")
            return False
        for jobs in groups:
            previous = {key: jobs.pop(key) for key in list(jobs) if key.startswith(prefix) and key != keys.get(key)}
            jobs.update({keys[key]: job for key, job in previous.items() if key in keys})
        if self._run_view_key.startswith(prefix):
            self._run_view_key = keys.get(self._run_view_key, "")
        if self._publish_view_key.startswith(prefix):
            self._publish_view_key = keys.get(self._publish_view_key, "")
        self.initJobsChanged.emit()
        self.runJobsChanged.emit()
        self.publishJobsChanged.emit()
        return True

    @Slot(int, int)
    def moveComponent(self, source_index, target_index):
        components = self._profiles[self._index]["components"]
        if not (0 <= source_index < len(components) and 0 <= target_index < len(components)):
            return
        if source_index == target_index:
            return
        profile = self._profiles[self._index]
        indices = list(range(len(components)))
        indices.insert(target_index, indices.pop(source_index))
        if not self._remap_component_jobs(profile, indices):
            return
        profile["components"] = [components[index] for index in indices]
        if not profile.get("isDraft"):
            self.save_profiles()
        self.currentChanged.emit()
        self.set_status("组件顺序已更新")

    @Slot(result=bool)
    def save(self):
        return self._save_current(notify=True)

    def _save_current(self, notify):
        p = self._profiles[self._index]
        if not p["name"].strip() or not Path(p["root"]).is_dir():
            self.set_status("请填写方案名称并选择存在的总目录")
            return False
        p["isDraft"] = False
        self.save_profiles()
        self.profilesChanged.emit()
        self.currentChanged.emit()
        if notify:
            self.set_status("已保存：" + p["name"])
        return True

    @Slot(str)
    def setTheme(self, name):
        if name in ("白色", "数码宝贝"):
            self._theme = name
            self._save_settings()
            self.themeChanged.emit()
            self.set_status("界面皮肤已切换为“" + name + "”")

    ideDetected = Signal(str, str)

    @Slot(str, result=str)
    def idePath(self, app):
        return self._ide_paths.get(app, "")

    @Slot(str, result=str)
    def chooseIde(self, app):
        from PySide6.QtWidgets import QFileDialog
        current = self.idePath(app)
        return QFileDialog.getOpenFileName(None, "选择 " + app, current,
                                           f"{app} ({IDE_FILES[app]})")[0]

    @Slot(str)
    def detectIde(self, app):
        def detect():
            self.ideDetected.emit(app, find_ide(app) or "")
        threading.Thread(target=detect, daemon=True).start()

    @Slot("QVariantMap", result=str)
    def saveIdePaths(self, values):
        paths = {}
        for app, filename in IDE_FILES.items():
            value = values.get(app, "").strip().strip('"')
            if not value:
                continue
            path = Path(value)
            if path.is_dir():
                path /= filename
            if not path.is_absolute() or path.name.lower() != filename.lower() or not path.is_file():
                return f"{app} 路径无效，请选择 {filename}"
            paths[app] = str(path)
        try:
            self._save_settings(paths)
        except OSError as exc:
            return f"保存失败：{exc}"
        self._ide_paths = paths
        return ""

    def _save_settings(self, paths=None):
        temp = SETTINGS.with_suffix(".json.tmp")
        temp.write_text(json.dumps({
            "idePaths": self._ide_paths if paths is None else paths,
            "theme": self._theme,
            "petEnabled": self._pet_enabled,
            "drinkReminderEnabled": self._drink_reminder_enabled,
            "drinkInterval": self._drink_interval,
            "standReminderEnabled": self._stand_reminder_enabled,
            "standInterval": self._stand_interval,
        }, ensure_ascii=False, indent=2), encoding="utf-8")

        temp.replace(SETTINGS)

    @Slot(bool)
    def setPetEnabled(self, enabled):
        enabled = bool(enabled)
        if self._pet_enabled == enabled:
            return
        self._pet_enabled = enabled
        self._save_settings()
        self.petEnabledChanged.emit()
        self.set_status("小鲸娘宠物已" + ("开启" if enabled else "关闭"))

    @Slot()
    def showMainWindow(self):
        self.mainWindowRequested.emit()

    @Slot(bool, int, bool, int)
    def setReminderSettings(self, drink_enabled, drink_interval, stand_enabled, stand_interval):
        self._drink_reminder_enabled = bool(drink_enabled)
        self._drink_interval = max(5, min(240, int(drink_interval)))
        self._stand_reminder_enabled = bool(stand_enabled)
        self._stand_interval = max(5, min(240, int(stand_interval)))
        self._save_settings()
        self.reminderSettingsChanged.emit()
        self.set_status("健康提醒设置已保存")

    @Slot(result=str)
    def chooseRoot(self):
        from PySide6.QtWidgets import QFileDialog
        chosen = QFileDialog.getExistingDirectory(None, "选择项目总目录", self._profiles[self._index]["root"] or str(BASE))
        if chosen:
            self._scan_directory(Path(chosen))
        return chosen

    def _scan_directory(self, root):
        candidates = []

        def children_of(folder):
            try:
                return sorted((entry for entry in folder.iterdir() if entry.is_dir()),
                              key=lambda entry: entry.name.lower())
            except OSError:
                return []

        def append_candidate(child, depth):
            if len(candidates) >= 200:
                return
            try:
                relative = str(child.relative_to(root))
            except ValueError:
                return
            known = KNOWN_DIRECTORIES.get(relative.lower())
            meta = known or {"name": child.name, "app": "VS Code", "command": "", "publishScript": "build:prod"}
            candidates.append({
                "path": relative, "depth": depth, "name": meta["name"], "app": meta["app"],
                "command": meta["command"], "publishScript": meta["publishScript"],
                "selected": known is not None, "known": known is not None,
            })

        for child in children_of(root):
            if child.name.lower() in SCAN_EXCLUDES or child.name.startswith("."):
                continue
            append_candidate(child, 0)
            if child.name.lower() == "web":
                for web_child in children_of(child):
                    if web_child.name.lower() in SCAN_EXCLUDES or web_child.name.startswith("."):
                        continue
                    append_candidate(web_child, 1)
        self._directory_candidates = candidates
        self.directoryCandidatesChanged.emit()

    @Slot("QVariantList", result=bool)
    def importComponents(self, items):
        components = []
        seen_paths = set()
        for raw in items:
            if not isinstance(raw, dict) or not raw.get("selected"):
                continue
            path = str(raw.get("path", "")).strip()
            name = str(raw.get("name", "")).strip()
            app_name = str(raw.get("app", "VS Code"))
            if not path or not name or path.lower() in seen_paths:
                continue
            seen_paths.add(path.lower())
            components.append({
                "name": name, "app": app_name if app_name in ("Visual Studio", "VS Code", "HBuilderX") else "VS Code",
                "path": path, "command": str(raw.get("command", "")),
                "publishScript": str(raw.get("publishScript", "")), "open": True, "run": False,
            })
        if not components:
            self.set_status("请至少选择一个需要导入的目录")
            return False
        profile = self._profiles[self._index]
        if not self._remap_component_jobs(profile, []):
            return False
        profile["components"] = components
        self.currentChanged.emit()
        return True

    @Slot()
    def execute(self):
        if not self.save():
            return
        if self._launch_busy:
            return
        self._launch_busy = True
        self.launchChanged.emit()
        profile = copy.deepcopy(self._profiles[self._index])
        def work():
            initialized = ctypes.windll.ole32.CoInitializeEx(None, 2) in (0, 1)
            results = []
            try:
                for component_index, c in enumerate(profile["components"]):
                    if not (c.get("open") or c.get("run")):
                        continue
                    try:
                        result = self.launch(profile, c, component_index)
                        results.append(result or c["name"] + " 已处理")
                    except Exception as exc:
                        results.append(c["name"] + "：" + str(exc))
                self.statusReady.emit("；".join(results) if results else "未勾选任何操作")
            finally:
                if initialized:
                    ctypes.windll.ole32.CoUninitialize()
                self.launchDone.emit()
        threading.Thread(target=work, daemon=True).start()

    def _finish_launch(self):
        self._launch_busy = False
        self.launchChanged.emit()

    def launch(self, p, c, component_index=-1):
        target = target_path(p, c)
        if not target.exists():
            raise RuntimeError("路径不存在：" + str(target))
        default_ide_run = c["app"] in ("Visual Studio", "HBuilderX") and not c.get("command", "").strip()
        needs_ide = bool(c.get("open")) or default_ide_run
        app = c.get("app")
        ide = (self.idePath(app) or find_ide(app)) if needs_ide else None
        if needs_ide and (not ide or not Path(ide).is_file()):
            raise RuntimeError(f"未找到 {app}，请在「设置 → 开发工具」中选择 {IDE_FILES.get(app, '程序文件')}")
        elevated = bool(c.get("elevated", False))
        needs_elevation = elevated and not is_administrator()
        if c["app"] == "Visual Studio" and default_ide_run:
            solution = ide_target(c, target)
            if c.get("run"):
                with shell_apartment():
                    status = vs_start.start(solution, lambda: open_visual_studio(ide, solution, True, elevated))
                message = c["name"] + " " + status
                self.feedback.emit("success", message)
                return message
            open_visual_studio(ide, solution, False, elevated)
            return
        if c["app"] == "HBuilderX" and not c.get("command", "").strip():
            cli = Path(ide).with_name("cli.exe")
            if not cli.exists():
                raise RuntimeError("HBuilderX 目录缺少 cli.exe")
            if needs_elevation:
                start_elevated(ide, [], Path(ide).parent, "HBuilderX")
            for args in (["open"], ["project", "open", "--path", str(target)]):
                if needs_elevation:
                    start_elevated(cli, args, cli.parent, "HBuilderX CLI")
                else:
                    result = external_run([cli, *args], cwd=cli.parent,
                                          creationflags=CREATE_NO_WINDOW, capture_output=True)
                    if result.returncode:
                        raise RuntimeError("HBuilderX CLI 失败，退出码 " + str(result.returncode))
            if c.get("run"):
                args = ["launch", "app-android", "--project", str(target)]
                if needs_elevation:
                    start_elevated(cli, args, cli.parent, "HBuilderX Android 运行")
                else:
                    external_popen([cli, *args], cli.parent, CREATE_NO_WINDOW)
            return
        if c.get("open"):
            if needs_elevation:
                start_elevated(ide, [ide_target(c, target)], Path(ide).parent, c["app"])
            else:
                external_popen([ide, ide_target(c, target)], Path(ide).parent)
        if c.get("run"):
            if not c.get("command", "").strip():
                raise RuntimeError("运行命令为空")
            self.runJobRequested.emit(p, c, component_index)

    @Slot(object, object, int)
    def _start_run_job(self, p, c, component_index):
        key = p["id"] + "::" + str(component_index)
        existing = self._run_jobs.get(key)
        if existing and existing.get("running"):
            self._run_view_key = key
            self._update_run_view_log()
            self.runViewChanged.emit()
            return
        command = c.get("command", "").strip()
        if c["app"] == "Visual Studio" and not command:
            command = "dotnet run"
        job = self._run_jobs[key] = {
            "profileName": p["name"], "componentName": c["name"], "command": command,
            "running": True, "phase": "starting", "status": "启动中", "log": "",
            "startedMs": int(time.time() * 1000), "finishedMs": 0,
            "stop": threading.Event(), "process": None, "url": "",
            "logLines": deque(maxlen=1000), "logDirty": False, "resolvedCommand": command,
        }
        self._run_view_key = key
        self.runJobsChanged.emit()
        self.runStarted.emit()
        if not self._run_log_timer.isActive():
            self._run_log_timer.start()
        threading.Thread(target=self._run_work, args=(key, job, p, c), daemon=True).start()

    @Slot(int)
    def showRun(self, index):
        p = self._profiles[self._index]
        key = p["id"] + "::" + str(index)
        if key in self._run_jobs:
            self._run_view_key = key
            self._update_run_view_log()
            self.runViewChanged.emit()

    @Slot(int)
    def startComponent(self, index):
        if not self._save_current(notify=False):
            return
        p = copy.deepcopy(self._profiles[self._index])
        if not 0 <= index < len(p["components"]):
            return
        c = p["components"][index]
        c["open"] = False
        c["run"] = True

        if c["app"] not in ("Visual Studio", "HBuilderX") or c.get("command", "").strip():
            self._start_run_job(p, c, index)
            return

        def work():
            try:
                message = self.launch(p, c, index)
                if message:
                    self.statusReady.emit(message)
            except Exception as exc:
                self.statusReady.emit("启动失败：" + str(exc))
                self.feedback.emit("error", str(exc))

        threading.Thread(target=work, daemon=True).start()

    @Slot()
    def refreshComponentEnvironment(self):
        self.currentChanged.emit()

    @Slot(int)
    def initializeComponent(self, index):
        self._start_component_init(index)

    @Slot(int)
    def retryComponentInitialization(self, index):
        key = self._profiles[self._index]["id"] + "::" + str(index)
        self._start_component_init(index, self._init_jobs.get(key, {}).get("nodeOnly", False))

    def _start_component_init(self, index, node_only=False):
        p = copy.deepcopy(self._profiles[self._index])
        if not 0 <= index < len(p["components"]):
            return
        c = p["components"][index]
        target = target_path(p, c).resolve()
        if not (target / "package.json").is_file():
            self.set_status("该组件没有 package.json")
            return
        key = p["id"] + "::" + str(index)
        existing = self._init_jobs.get(key)
        if existing and existing.get("running"):
            return
        if any(job["running"] and job["target"] == target for job in self._init_jobs.values()):
            self.set_status("此目录正在初始化，请等待当前任务完成")
            return
        if not self._save_current(notify=False):
            return
        self._init_jobs[key] = {"running": True, "status": "正在检查 Node.js 环境", "log": "", "target": target, "nodeOnly": node_only}
        self.initJobsChanged.emit()
        threading.Thread(target=self._initialize_component_work,
                         args=(key, target, str(c.get("nodeVersionOverride") or "").strip(), node_only), daemon=True).start()

    def _initialize_component_work(self, key, target, override="", node_only=False):
        lines = deque(maxlen=200)
        status = "正在检查 Node.js 环境"
        last_update = 0

        def log(value):
            nonlocal last_update
            lines.append(value)
            now = time.monotonic()
            if now - last_update >= 0.1:
                last_update = now
                self.initJobUpdate.emit(key, status, "\n".join(lines))

        def stage(value):
            nonlocal status
            status = value
            lines.append(value)
            self.initJobUpdate.emit(key, status, "\n".join(lines))

        try:
            with self._node_setup_lock:
                requirement = override or node_requirement(target)
                node, version = self._prepare_node(requirement, target, stage, log)
            if not node_only:
                stage("正在使用 Node " + node_version_text(version) + " 执行 npm install")
                self._run_init_command([str(node), str(npm_cli(node)), "install"], target, log, self._node_environment(node))
            self._initialized_nodes[target] = (requirement, node)
            message = "Node 版本已就绪" if node_only else "初始化成功"
        except Exception as exc:
            message = "初始化失败：" + str(exc) + "。可重新选择 Node 版本后重试；网络错误请检查网络后重试。"
        stage(message)
        self.initJobFinished.emit(key, message)

    def _prepare_node(self, requirement, target, stage, log):
        nvm, active, available = installed_node_versions()
        if active in available and not node_alias(requirement.lower()) and matches_node_range(active, node_range(requirement)):
            return available[active], active
        version = resolve_node_version(requirement, available)
        if version in available:
            return available[version], version
        # Use the complete official distribution when NVM cannot install older npm.
        # This runtime is isolated per child process and never changes global NVM state.
        return self._download_node_runtime(version, stage, log), version

    def _download_node_runtime(self, version, stage, log):
        version_text = node_version_text(version)
        architecture = "x64" if sys.maxsize > 2 ** 32 else "x86"
        filename = "node-v" + version_text + "-win-" + architecture + ".zip"
        base_url = "https://nodejs.org/dist/v" + version_text + "/"
        root = DATA / "node-runtimes"
        root.mkdir(parents=True, exist_ok=True)
        destination = root / ("v" + version_text)
        stage("正在下载并修复 Node " + version_text + "（包含 npm）")
        with tempfile.TemporaryDirectory(prefix="download-", dir=root) as temporary:
            temporary = Path(temporary)
            archive = temporary / filename
            with urlopen(base_url + "SHASUMS256.txt", timeout=30) as response:
                checksums = response.read().decode("utf-8")
            expected = next((line.split()[0] for line in checksums.splitlines()
                             if len(line.split()) == 2 and line.split()[1] == filename), None)
            if not expected:
                raise RuntimeError("官方发布中未找到所选 Windows 版本，请选择其他版本")
            digest = hashlib.sha256()
            with urlopen(base_url + filename, timeout=30) as response, archive.open("wb") as output:
                while chunk := response.read(1024 * 1024):
                    output.write(chunk)
                    digest.update(chunk)
            if digest.hexdigest() != expected:
                raise RuntimeError("下载文件校验失败，请重试")
            with zipfile.ZipFile(archive) as bundle:
                for member in bundle.infolist():
                    resolved = (temporary / member.filename).resolve()
                    if not resolved.is_relative_to(temporary.resolve()):
                        raise RuntimeError("Node 安装包包含无效路径")
                bundle.extractall(temporary)
            extracted = temporary / filename[:-4]
            node = extracted / "node.exe"
            if not node.is_file() or not npm_cli(node).is_file():
                raise RuntimeError("Node 安装包不完整，请重试下载")
            self._run_init_command([str(node), "--version"], extracted, log)
            if destination.exists():
                destination.rename(root / (destination.name + ".backup-" + uuid.uuid4().hex))
            extracted.rename(destination)
        log("Node 和 npm 已校验并就绪：" + str(destination))
        return destination / "node.exe"

    def _run_init_command(self, command, workdir, log, env=None):
        with subprocess.Popen(command, cwd=workdir, env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, creationflags=CREATE_NO_WINDOW) as process:
            for raw in process.stdout:
                log(self._decode_process_output(raw).rstrip())
            code = process.wait()
        if code:
            raise RuntimeError(Path(command[0]).name + " 退出，代码 " + str(code))

    @staticmethod
    def _node_environment(node):
        env = external_environment()
        env["PATH"] = str(node.parent) + os.pathsep + env.get("PATH", "")
        return env

    def _project_node_environment(self, target, component=None):
        if not (target / "package.json").is_file():
            return None
        requirement = str((component or {}).get("nodeVersionOverride") or "").strip() or node_requirement(target)
        initialized = self._initialized_nodes.get(target.resolve())
        if initialized and initialized[0] == requirement and initialized[1].is_file():
            return self._node_environment(initialized[1])
        if not requirement or node_alias(requirement.lower()):
            return None
        try:
            allowed = node_range(requirement)
        except ValueError:
            return None
        _, active, available = installed_node_versions()
        matching = [version for version in available if matches_node_range(version, allowed)]
        if matching:
            return self._node_environment(available[active if active in matching else max(matching)])
        return None

    def _finish_init_job(self, key, message):
        job = self._init_jobs.get(key)
        if not job:
            return
        job["running"] = False
        job["status"] = message
        self.initJobsChanged.emit()
        self.currentChanged.emit()
        self.nodeCatalogChanged.emit()
        self.set_status(message)

    def _update_init_job(self, key, status, log):
        job = self._init_jobs.get(key)
        if not job:
            return
        if status:
            job["status"] = status
        if log is not None:
            job["log"] = log
        self.initJobsChanged.emit()

    @Slot(int)
    def stopComponent(self, index):
        p = self._profiles[self._index]
        self._request_stop_run(p["id"] + "::" + str(index))

    @Slot()
    def stopRun(self):
        self._request_stop_run(self._run_view_key)

    def _request_stop_run(self, key):
        job = self._run_jobs.get(key)
        if not job or not job.get("running") or job["stop"].is_set():
            return
        with self._run_lock:
            job["stop"].set()
            proc = job["process"]
        job["phase"] = "stopping"
        job["status"] = "正在停止…"
        self.runJobsChanged.emit()
        if proc is not None:
            threading.Thread(target=self._stop_publish_tree, args=(proc,), daemon=True).start()

    def _run_work(self, key, job, profile, component):
        lines = job["logLines"]
        stop = job["stop"]
        checking_port = threading.Event()
        listening = threading.Event()
        proc = None

        def line(value):
            record = f"[{datetime.now():%H:%M:%S}] {value}"
            with self._run_lock:
                lines.append(record[:65536])
                job["logDirty"] = True

        try:
            if stop.is_set():
                raise InterruptedError()
            target = target_path(profile, component)
            if not target.exists():
                raise RuntimeError("路径不存在：" + str(target))
            command = component.get("command", "").strip()
            if not command:
                raise RuntimeError("运行命令为空")
            workdir = target if target.is_dir() else target.parent
            cmd = str(Path(os.environ["SystemRoot"]) / "System32" / "cmd.exe")
            # cmd.exe parses its own command line. C-runtime argument escaping
            # would change embedded quotes in configured commands.
            launch_line = f'"{cmd}" /d /s /c "{command}"'
            env = self._project_node_environment(workdir, component) if component["app"] == "VS Code" else None
            with self._run_lock:
                job["resolvedCommand"] = command
            line("工作目录：" + str(workdir))
            line("运行命令：" + command)
            if stop.is_set():
                raise InterruptedError()
            proc = subprocess.Popen(
                launch_line, executable=cmd,
                cwd=workdir, env=env if env is not None else external_environment(),
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                creationflags=CREATE_NO_WINDOW | NEW_PROCESS_GROUP,
            )
            with self._run_lock:
                spawn_cancelled = stop.is_set()
                if not spawn_cancelled:
                    job["process"] = proc
            if spawn_cancelled:
                self._stop_publish_tree(proc)
            with proc.stdout:
                for raw_message in proc.stdout:
                    decoded = self._decode_process_output(raw_message).rstrip()
                    line(decoded)
                    if stop.is_set() or listening.is_set() or checking_port.is_set():
                        continue
                    ready_url = self._ready_url_from_output(decoded)
                    if ready_url:
                        checking_port.set()
                        threading.Thread(target=self._confirm_ready_port,
                                         args=(key, stop, proc, ready_url, checking_port, listening),
                                         daemon=True).start()
            code = proc.wait()
            if stop.is_set():
                message = "运行已停止"
            elif code == 0:
                message = "运行已结束"
            else:
                message = self._friendly_run_failure(list(lines), code)
            line(message)
        except Exception as exc:
            message = "运行已停止" if stop.is_set() else "运行失败：" + str(exc)
            if proc is not None and proc.poll() is None:
                self._stop_publish_tree(proc)
            line(message)
        finally:
            with self._run_lock:
                job["process"] = None
        self.runJobFinished.emit(key, stop, message)

    @staticmethod
    def _decode_process_output(value):
        if isinstance(value, str):
            return value
        for encoding in ("utf-8", "gb18030"):
            try:
                return value.decode(encoding)
            except UnicodeDecodeError:
                pass
        return value.decode("utf-8", errors="replace")

    @staticmethod
    def _is_ready_output(value):
        return bool(re.search(
            r"Now listening on|Application started|\bready in\b|compiled successfully|"
            r"webpack compiled|Local:\s*https?://|localhost:\d+",
            value, re.I,
        ))

    @staticmethod
    def _ready_url_from_output(value):
        if "http" not in value.lower():
            return ""
        clean = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", value)
        if not Manager._is_ready_output(clean):
            return ""
        match = re.search(r"https?://(?:localhost|127\.0\.0\.1|\[::1\]):(\d{2,5})(?!\d)(?:/[^\s]*)?", clean, re.I)
        if match and not 0 < int(match[1]) <= 65535:
            return ""
        return match.group(0).rstrip(".,;)") if match else ""

    @staticmethod
    def _friendly_run_failure(lines, code):
        recent = "\n".join(lines[-160:])
        port_match = re.search(r"(?:127\.0\.0\.1|localhost|\[::1\]):(\d{2,5})", recent, re.I)
        if port_match and not re.search(r"address already in use|地址.*使用一次|SocketException \(10048\)", recent, re.I):
            port_match = None
        if port_match:
            return "启动失败：端口 " + port_match.group(1) + " 已被占用，后端可能已经在运行"
        if re.search(r"framework.*not found|找不到.*框架", recent, re.I):
            return "启动失败：缺少项目所需的 .NET 运行时"
        return "运行异常结束，退出码 " + str(code)

    def _confirm_ready_port(self, key, stop, proc, url, checking_port, listening):
        address = urlsplit(url)
        try:
            for _ in range(24):
                if stop.is_set() or proc.poll() is not None:
                    return
                try:
                    with socket.create_connection((address.hostname, address.port), timeout=0.25):
                        listening.set()
                        self.runJobListening.emit(key, stop, url, address.port)
                        return
                except OSError:
                    if stop.wait(0.25):
                        return
        finally:
            checking_port.clear()

    @Slot(str, object, str, int)
    def _set_run_job_listening(self, key, stop, url, port):
        job = self._run_jobs.get(key)
        if not job or job["stop"] is not stop or stop.is_set() or job["phase"] != "starting":
            return
        job.update(phase="running", status="正在运行 · 端口 " + str(port), url=url)
        self.runJobsChanged.emit()

    @Slot(str)
    def openRunUrl(self, url):
        if not re.match(r"^https?://(?:localhost|127\.0\.0\.1|\[::1\]):\d{2,5}(?:/.*)?$", url, re.I):
            self.feedback.emit("error", "操作失败！")
            return
        QDesktopServices.openUrl(QUrl(url))
        self.set_status("运行地址已在浏览器中打开")

    def _update_run_view_log(self):
        job = self._run_jobs.get(self._run_view_key)
        if job is None:
            return False
        with self._run_lock:
            if not job["logDirty"]:
                return False
            job["logDirty"] = False
            lines = tuple(job["logLines"])
            command = job["resolvedCommand"]
        recent = []
        available = 65536
        for record in reversed(lines):
            recent.append(record[:available])
            available -= len(record) + 1
            if available <= 0:
                break
        job["log"] = "\n".join(reversed(recent))
        job["command"] = command
        return True

    def _refresh_run_logs(self):
        if self._update_run_view_log():
            self.runViewChanged.emit()

    @Slot(str, object, str)
    def _finish_run_job(self, key, stop, message):
        job = self._run_jobs.get(key)
        if not job or job["stop"] is not stop:
            return
        job["running"] = False
        job["phase"] = "stopped"
        job["status"] = message
        job["finishedMs"] = int(time.time() * 1000)
        if key == self._run_view_key:
            self._update_run_view_log()
        if not any(other["running"] for other in self._run_jobs.values()):
            self._run_log_timer.stop()
        self.runJobsChanged.emit()

    def output_root(self, p, c):
        return BASE / "发布包" / safe_name(p["name"]) / safe_name(c["name"])

    def _browse_folder(self, path, label):
        def work():
            try:
                folder = path.resolve(strict=True)
                if not folder.is_dir():
                    raise NotADirectoryError(str(folder))
            except (OSError, RuntimeError) as exc:
                self.statusReady.emit("无法访问" + label + "：" + str(exc))
                self.feedback.emit("error", "打开失败！")
                return
            try:
                open_in_explorer(folder)
            except (OSError, subprocess.TimeoutExpired) as exc:
                self.statusReady.emit("打开" + label + "失败：" + str(exc))
                self.feedback.emit("error", "打开失败！")
            else:
                self.statusReady.emit(label + "已在资源管理器中显示")

        threading.Thread(target=work, daemon=True).start()

    @Slot(int)
    def openLatest(self, index):
        p = self._profiles[self._index]
        c = p["components"][index]
        root = self.output_root(p, c)
        root.mkdir(parents=True, exist_ok=True)
        folders = [x for x in root.iterdir() if x.is_dir() and (x / "publish.log").exists() and "发布成功" in (x / "publish.log").read_text(encoding="utf-8-sig", errors="replace")]
        try:
            self._browse_folder(max(folders, key=lambda x: x.name) if folders else root, "最新发布目录")
        except Exception as exc:
            self.set_status(str(exc))
            self.feedback.emit("error", "打开失败！")

    @Slot(int)
    def browsePublishFolder(self, index):
        p = self._profiles[self._index]
        if not 0 <= index < len(p["components"]):
            return
        root = self.output_root(p, p["components"][index])
        root.mkdir(parents=True, exist_ok=True)
        try:
            self._browse_folder(root, "打包文件夹")
        except Exception as exc:
            self.set_status(str(exc))
            self.feedback.emit("error", "打开失败！")

    @Slot(int)
    def browseProjectFolder(self, index):
        p = self._profiles[self._index]
        if not 0 <= index < len(p["components"]):
            return
        target = target_path(p, p["components"][index])
        folder = target if target.is_dir() else target.parent
        if not folder.is_dir():
            self.set_status("项目文件夹不存在：" + str(folder))
            return
        self._browse_folder(folder, "项目文件夹")

    @Slot(int)
    def clearPublishHistory(self, index):
        p = self._profiles[self._index]
        if not 0 <= index < len(p["components"]):
            return
        key = p["id"] + "::" + str(index)
        job = self._publish_jobs.get(key)
        if job and job.get("running"):
            self.feedback.emit("error", "操作失败！")
            self.set_status("正在打包，无法清除历史记录")
            return
        root = self.output_root(p, p["components"][index]).resolve()
        publish_base = (BASE / "发布包").resolve()
        try:
            root.relative_to(publish_base)
        except ValueError:
            self.feedback.emit("error", "操作失败！")
            return
        if not root.is_dir():
            self.feedback.emit("success", "清除成功！")
            return
        try:
            folders = sorted((item for item in root.iterdir() if item.is_dir()),
                             key=lambda item: (item.name, item.stat().st_mtime), reverse=True)
            for old_folder in folders[1:]:
                shutil.rmtree(old_folder)
        except OSError:
            self.feedback.emit("error", "操作失败！")
            self.set_status("清除历史打包记录失败，请检查文件是否被占用")
            return
        self.set_status("历史打包记录已清理，仅保留最新一次")
        self.feedback.emit("success", "清除成功！")

    @Slot()
    def openPublishRoot(self):
        root = BASE / "发布包" / safe_name(self._profiles[self._index]["name"])
        root.mkdir(parents=True, exist_ok=True)
        try:
            self._browse_folder(root, "打包文件夹")
        except Exception as exc:
            self.set_status(str(exc))
            self.feedback.emit("error", "打开失败！")

    @Slot(int)
    def publish(self, index):
        if not self._save_current(notify=False):
            return
        p = copy.deepcopy(self._profiles[self._index])
        if not 0 <= index < len(p["components"]):
            return
        c = p["components"][index]
        if c["app"] == "HBuilderX":
            return
        key = p["id"] + "::" + str(index)
        existing = self._publish_jobs.get(key)
        if existing and existing.get("running"):
            self._publish_view_key = key
            self.publishJobsChanged.emit()
            return
        self._publish_jobs[key] = {
            "profileName": p["name"], "componentName": c["name"], "running": True,
            "status": "正在发布 " + c["name"], "log": "", "startedMs": int(time.time() * 1000),
            "finishedMs": 0, "cancel": threading.Event(), "process": None,
        }
        self._publish_view_key = key
        self.publishJobsChanged.emit()
        self.publishingChanged.emit()
        self.set_status("正在发布 " + c["name"])
        threading.Thread(target=self._publish_work, args=(key, p, c), daemon=True).start()

    @Slot(int)
    def showPublish(self, index):
        p = self._profiles[self._index]
        key = p["id"] + "::" + str(index)
        if key in self._publish_jobs:
            self._publish_view_key = key
            self.publishJobsChanged.emit()

    @Slot()
    def cancelPublish(self):
        job = self._publish_jobs.get(self._publish_view_key)
        if not job or not job.get("running") or job["cancel"].is_set():
            return
        job["cancel"].set()
        job["status"] = "正在取消发布，请稍候…"
        self.publishJobsChanged.emit()
        self.set_status("正在取消发布，请稍候…")
        with self._publish_lock:
            proc = job.get("process")
        if proc and proc.poll() is None:
            threading.Thread(target=self._stop_publish_tree, args=(proc,), daemon=True).start()

    def _stop_publish_tree(self, proc):
        try:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, creationflags=CREATE_NO_WINDOW, timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            pass
        if proc.poll() is None:
            proc.kill()
        try:
            proc.wait(timeout=1)
        except (OSError, subprocess.TimeoutExpired):
            pass

    def _publish_work(self, key, p, c):
        job = self._publish_jobs[key]
        cancel = job["cancel"]
        output = self.output_root(p, c) / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        output.mkdir(parents=True, exist_ok=True)
        log_path = output / "publish.log"
        lines = []
        def line(text):
            record = f"[{datetime.now():%H:%M:%S}] {text}"
            lines.append(record)
            with log_path.open("a", encoding="utf-8") as stream:
                stream.write(record + "\n")
            self.publishJobLogReady.emit(key, "\n".join(lines[-500:]))
        try:
            if cancel.is_set():
                raise PublishCancelled()
            target = target_path(p, c)
            if not target.exists():
                raise RuntimeError("路径不存在：" + str(target))
            if c["app"] == "Visual Studio":
                project = find_project(target)
                command = ["dotnet", "publish", str(project), "-c", "Release", "-o", str(output), "--nologo"]
                workdir = project.parent
            else:
                script = c.get("publishScript") or ("build" if Path(c.get("path", "")).name.lower() == "kanban" else "build:prod")
                command = ["cmd.exe", "/d", "/c", "npm", "run", script, "--", "--dest", str(output / "dist")]
                workdir = target if target.is_dir() else target.parent
            line("开始：" + " ".join(command))
            env = self._project_node_environment(workdir, c) if c["app"] == "VS Code" else None
            proc = subprocess.Popen(command, cwd=workdir, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding="utf-8", errors="replace", creationflags=CREATE_NO_WINDOW | NEW_PROCESS_GROUP)
            with self._publish_lock:
                job["process"] = proc
            if cancel.is_set():
                self._stop_publish_tree(proc)
            for message in proc.stdout:
                line(message.rstrip())
            code = proc.wait()
            if cancel.is_set():
                raise PublishCancelled()
            if code:
                raise RuntimeError("构建失败，退出码 " + str(code))
            if c["app"] == "Visual Studio":
                dlls = list(output.rglob("*.dll"))
                if not dlls:
                    raise RuntimeError("发布产物中没有 DLL")
                line("已包含 " + str(len(dlls)) + " 个 DLL")
            else:
                dist = output / "dist"
                if not dist.is_dir():
                    raise RuntimeError("构建完成，但未找到 dist")
                line("已生成 dist：" + str(dist))
            if cancel.is_set():
                raise PublishCancelled()
            line("发布成功")
            message = "发布成功：" + str(output)
        except PublishCancelled:
            line("发布已取消；当前产物目录可能不完整")
            message = "发布已取消"
        except Exception as exc:
            line("发布失败：" + str(exc))
            message = "发布失败：" + str(exc)
        finally:
            with self._publish_lock:
                job["process"] = None
        self.publishJobFinished.emit(key, message)

    def _set_publish_job_log(self, key, value):
        job = self._publish_jobs.get(key)
        if not job:
            return
        job["log"] = value
        self.publishJobsChanged.emit()

    def _finish_publish_job(self, key, message):
        job = self._publish_jobs.get(key)
        if not job:
            return
        job["running"] = False
        job["status"] = message
        job["finishedMs"] = int(time.time() * 1000)
        self.publishJobsChanged.emit()
        self.publishingChanged.emit()
        self.set_status(message)


def main(workspace=None):
    global BASE, DATA, PROJECTS, SETTINGS, SVN_STATE
    workspace_config = BASE / "workspace-location.txt"
    if workspace is None and getattr(sys, "frozen", False) and workspace_config.is_file():
        workspace = workspace_config.read_text(encoding="utf-8-sig").strip()
    if workspace is not None:
        BASE = Path(workspace).resolve(strict=True)
        if not BASE.is_dir():
            raise NotADirectoryError(str(BASE))
        DATA = BASE / "data"
        PROJECTS = DATA / "projects.json"
        SETTINGS = DATA / "settings.json"
        SVN_STATE = DATA / "svn-state.json"
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    if getattr(sys, "frozen", False):
        bundle = Path(sys._MEIPASS)
        for candidate in (bundle / "PySide6" / "plugins" / "platforms", bundle / "PySide6" / "Qt" / "plugins" / "platforms"):
            if candidate.joinpath("qwindows.dll").is_file():
                os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = str(candidate)
                break
    app = QApplication(sys.argv)
    app.setApplicationName("DevMate")
    resources = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    icon = resources / "project-manager.ico"
    app.setWindowIcon(QIcon(str(icon)))
    bridge = Manager()
    app.aboutToQuit.connect(bridge.workbench.agent.shutdown)
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("manager", bridge)
    qml_root = resources / "qml"
    engine.load(QUrl.fromLocalFile(str(qml_root / "Main.qml")))
    main_window = next((root for root in engine.rootObjects()
                        if root.objectName() == "mainWindow"), None)
    if main_window is None:
        return 1

    # PyInstaller sets a process-wide DLL directory for bundled Qt libraries.
    # The QML engine is fully loaded now, so clear it once before any external
    # program is launched; otherwise Explorer/Visual Studio can inherit and load
    # incompatible bundled DLLs. Do not toggle this value from worker threads.
    if getattr(sys, "frozen", False):
        ctypes.windll.kernel32.SetDllDirectoryW(None)

    def reveal_main_window():
        main_window.showNormal()
        main_window.raise_()
        main_window.requestActivate()

    reveal_main_window()
    if os.getenv("PROJECT_MANAGER_DISABLE_PET") != "1":
        QTimer.singleShot(250, lambda: engine.load(QUrl.fromLocalFile(str(qml_root / "PetWindow.qml"))))
    QTimer.singleShot(1000, bridge.auto_update_svn)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
