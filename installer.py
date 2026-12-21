import ctypes
import filecmp
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


APP_NAME = "DevMate"
EXE_NAME = APP_NAME + ".exe"


def install():
    local = Path(os.environ["LOCALAPPDATA"])
    target = local / "ProjectManager"
    target.mkdir(parents=True, exist_ok=True)
    executable = target / EXE_NAME
    payload_dir = Path(sys._MEIPASS) / "payload"
    payload = payload_dir / EXE_NAME
    if not payload.is_file():
        payload = payload_dir / "项目管理器.exe"

    # Existing installations keep their workspace pointer. A package placed
    # next to a portable copy can also adopt that copy's data directory.
    marker = target / "workspace-location.txt"
    if not marker.exists():
        source = Path(sys.executable).resolve().parent
        for workspace in (source, source / "dist"):
            if (workspace / "data" / "projects.json").is_file():
                marker.write_text(str(workspace), encoding="utf-8")
                break

    if not executable.is_file() or not filecmp.cmp(payload, executable, shallow=False):
        with tempfile.TemporaryDirectory(dir=target) as staging:
            staged_exe = Path(staging) / EXE_NAME
            shutil.copyfile(payload, staged_exe)
            try:
                staged_exe.replace(executable)
            except PermissionError as exc:
                raise RuntimeError("无法更新程序文件，请关闭已打开的 DevMate 后重试。") from exc

    shutil.copyfile(payload_dir / "project-manager.ico", target / "project-manager.ico")
    script = """
$ErrorActionPreference = 'Stop'
$shell = New-Object -ComObject WScript.Shell
$installed = $env:PROJECT_MANAGER_INSTALLED_EXE
$icon = (Join-Path (Split-Path -Parent $installed) 'project-manager.ico') + ',0'
$shortcut = $shell.CreateShortcut((Join-Path $shell.SpecialFolders.Item('Desktop') 'DevMate.lnk'))
$shortcut.TargetPath = $installed
$shortcut.WorkingDirectory = Split-Path -Parent $installed
$shortcut.Arguments = ''
$shortcut.IconLocation = $icon
$shortcut.Save()
$existing = $env:PROJECT_MANAGER_WORKSPACE_LINK
if ($existing -and (Test-Path -LiteralPath $existing -PathType Leaf)) {
    $shortcut = $shell.CreateShortcut($existing)
    $shortcut.TargetPath = $installed
    $shortcut.WorkingDirectory = Split-Path -Parent $installed
    $shortcut.Arguments = ''
    $shortcut.IconLocation = $icon
    $shortcut.Save()
}
"""
    env = dict(os.environ)
    env["PROJECT_MANAGER_INSTALLED_EXE"] = str(executable)
    if marker.is_file():
        workspace = Path(marker.read_text(encoding="utf-8-sig").strip())
        project = workspace.parent if workspace.name.lower() == "dist" else workspace
        env["PROJECT_MANAGER_WORKSPACE_LINK"] = str(project / (APP_NAME + ".lnk"))
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run(
        [str(powershell), "-NoProfile", "-NonInteractive", "-Command", script],
        cwd=target, env=env, stdin=subprocess.DEVNULL, capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW, timeout=20,
    )
    if result.returncode:
        detail = result.stderr.decode("oem", errors="replace").strip()
        raise RuntimeError("程序已安装，但无法更新快捷方式。\n" + detail)
    return executable


def main():
    quiet = "/quiet" in sys.argv[1:]
    if getattr(sys, "frozen", False):
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    try:
        executable = install()
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        if quiet:
            log = Path(os.environ["LOCALAPPDATA"]) / "ProjectManager" / "setup-error.log"
            log.write_text(str(exc), encoding="utf-8")
        else:
            ctypes.windll.user32.MessageBoxW(None, str(exc), APP_NAME + "安装失败", 0x10)
        return 1
    if not quiet:
        ctypes.windll.user32.MessageBoxW(None, "安装完成，已更新桌面快捷方式。\n\n" + str(executable),
                                       APP_NAME, 0x40)
    return 0


if __name__ == "__main__":
    sys.exit(main())
