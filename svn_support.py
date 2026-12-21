"""Read-only SVN metadata and TortoiseSVN command preparation."""

import sqlite3
import shutil
import winreg
from pathlib import Path
from urllib.parse import quote, unquote


def working_copy(path):
    current = Path(path).resolve()
    if current.is_file():
        current = current.parent
    for folder in (current, *current.parents):
        if (folder / ".svn" / "wc.db").is_file():
            return folder
    return None


def repository_url(path):
    target = Path(path).resolve()
    root = working_copy(target)
    if not root:
        return ""
    relative = target.relative_to(root).as_posix()
    database = root / ".svn" / "wc.db"
    try:
        with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as db:
            row = db.execute(
                "SELECT r.root, n.repos_path FROM NODES n JOIN REPOSITORY r "
                "ON r.id = n.repos_id WHERE n.local_relpath = ? AND n.op_depth = 0 "
                "ORDER BY n.wc_id LIMIT 1", (relative,)
            ).fetchone()
        if row:
            return unquote(row[0].rstrip("/") + "/" + quote(unquote(row[1]).lstrip("/"), safe="/"))
    except (OSError, sqlite3.Error):
        pass
    return ""


def tortoise_proc():
    candidates = [shutil.which("TortoiseProc.exe"),
                  Path(r"C:\Program Files\TortoiseSVN\bin\TortoiseProc.exe"),
                  Path(r"C:\Program Files (x86)\TortoiseSVN\bin\TortoiseProc.exe")]
    return next((str(p) for p in candidates if p and Path(p).is_file()), None)


def tortoise_registry_error():
    """Return a readable reason when the caller cannot access SVN's user config."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Tigris.org\Subversion\config", 0, winreg.KEY_READ):
            return ""
    except PermissionError:
        return "当前进程无法读取 SVN 注册表配置。请在普通 PowerShell 中启动 manager.py 后重试"
    except FileNotFoundError:
        return ""


def agent_message(path):
    """Return the newest heading and first useful bullets from a nearby AGENTS.md."""
    target = Path(path)
    root = working_copy(target)
    candidates = [target / "AGENTS.md"]
    if root:
        candidates += [parent / "AGENTS.md" for parent in target.parents if parent != root.parent]
    for document in candidates:
        if not document.is_file():
            continue
        lines = document.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        heading = next((line.lstrip("# ").strip() for line in lines if line.startswith("#") and line.lstrip("# ").strip()), "")
        bullets = []
        started = False
        for line in lines:
            if line.startswith("#"):
                if started:
                    break
                started = True
                continue
            if started and line.strip().startswith(("- ", "* ")):
                bullets.append(line.strip()[2:])
                if len(bullets) == 2:
                    break
        if heading:
            return "\n".join([heading, *bullets])[:1200]
    return ""
