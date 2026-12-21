"""Per-workspace AI profiles. Secrets never flow from the backend into QML."""

import ctypes
import json
import re
import uuid
from contextlib import suppress
from ctypes import wintypes
from hashlib import sha256

from PySide6.QtCore import QObject, Property, QLockFile, Signal, Slot

from ai_client import ChatClient, base_url, valid_model


# The endpoint can be edited for a different region or a private gateway.
PRESETS = {
    "deepseek": ("DeepSeek", "https://api.deepseek.com", "deepseek-flash"),
    "qwen": ("通义千问 · 百炼", "https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-plus"),
    "openai": ("OpenAI", "https://api.openai.com/v1", ""),
    "ollama": ("Ollama · 本机", "http://127.0.0.1:11434/v1", ""),
    "custom": ("自定义 · OpenAI 兼容", "", ""),
}


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]


def _crypt(data, protect):
    """Use Windows user-scoped DPAPI. No plaintext fallback and no UI prompts."""
    lib = ctypes.WinDLL("crypt32", use_last_error=True)
    fn = lib.CryptProtectData if protect else lib.CryptUnprotectData
    fn.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.POINTER(_Blob),
                   ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
    fn.restype = wintypes.BOOL
    free = ctypes.WinDLL("kernel32").LocalFree
    free.argtypes, free.restype = [ctypes.c_void_p], ctypes.c_void_p
    buf = ctypes.create_string_buffer(data)
    source = _Blob(len(data), ctypes.addressof(buf))
    out = _Blob()
    try:
        if not fn(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(out)):
            raise OSError("Windows DPAPI failed")
        return ctypes.string_at(out.data, out.size)
    finally:
        ctypes.memset(buf, 0, len(data))
        if out.data:
            ctypes.memset(out.data, 0, out.size)
            free(out.data)


def _validate(provider, address, model, key, listing=False):
    if provider not in PRESETS:
        raise ValueError("请选择服务商")
    endpoint = base_url(address)
    if not listing and not valid_model(model):
        raise ValueError("请填写可用的模型 ID，也可以先获取列表")
    if not key and provider not in ("ollama", "custom"):
        raise ValueError("请填写此服务商的 API Key")
    if key and not re.fullmatch(r"[!-~]{1,4096}", key):
        raise ValueError("API Key 请只填写密钥本身，不含空格、换行或 Bearer 前缀")
    if key and (key in endpoint or key in model) and len(key) > 5:
        raise ValueError("请勿将 API Key 填入接口地址或模型 ID")
    return {"base": endpoint, "model": model, "key": key}


class ModelSettings(QObject):
    changed = Signal()
    checkingChanged = Signal()
    checked = Signal(str, str, "QStringList")
    notice = Signal(str, str)

    def __init__(self, data_dir, parent):
        super().__init__(parent)
        self._path = data_dir / "ai-models.dat"
        self._profiles = {}
        self._current = ""
        self._digest = None
        self._issue = ""
        self._checking = ""
        self._probe = ChatClient(self)
        self._probe.complete.connect(self._checked)
        try:
            data = self._path.read_bytes()
            self._digest = sha256(data).digest()
            doc = json.loads(_crypt(data, False))
            profiles = {}
            for pid, row in doc["profiles"].items():
                conf = _validate(pid, row["base"], row["model"], row["key"])
                conf["stream"] = bool(row.get("stream", True))
                conf["recent"] = [x for x in row.get("recent", []) if valid_model(x)][:5]
                profiles[pid] = conf
            if doc["active"] not in ("", *profiles):
                raise ValueError
            self._profiles = profiles
            self._current = doc["active"]
        except FileNotFoundError:
            pass
        except (OSError, KeyError, TypeError, AttributeError, ValueError, RecursionError):
            self._issue = "无法解密模型配置，已保留原文件。请使用原 Windows 账号或备份并移走 data/ai-models.dat 后重启"

    @Property(str, constant=True)
    def issue(self):
        return self._issue

    @Property("QVariantList", constant=True)
    def providers(self):
        return [dict(id=pid, name=title) for pid, (title, _, _) in PRESETS.items()]

    @Property("QVariantList", notify=changed)
    def choices(self):
        result = []
        for pid, row in self._profiles.items():
            for name in dict.fromkeys([row["model"], *row["recent"]]):
                result.append({"id": pid, "name": PRESETS[pid][0], "model": name})
        return result

    @Property(str, notify=changed)
    def active(self):
        return self._current

    @Property(str, notify=changed)
    def model(self):
        return self._profiles.get(self._current, {}).get("model", "")

    @Property(str, notify=changed)
    def endpoint(self):
        return self._profiles.get(self._current, {}).get("base", "")

    @Property(str, notify=checkingChanged)
    def checking(self):
        return self._checking

    def snapshot(self):
        if not self._current:
            return None
        return dict(self._profiles[self._current], provider=PRESETS[self._current][0])

    @Slot(str, result="QVariantMap")
    def profile(self, pid):
        if pid not in PRESETS:
            return {}
        _, address, name = PRESETS[pid]
        old = self._profiles.get(pid, {})
        return dict(base=old.get("base", address), model=old.get("model", name),
                    hasKey=bool(old.get("key")), saved=bool(old), stream=old.get("stream", True))

    def _resolve(self, pid, base, model, key, clear, *, listing=False):
        old = self._profiles.get(pid, {})
        endpoint = base_url(base)
        secret = key.strip()
        if not secret and not clear and endpoint == old.get("base"):
            secret = old["key"]
        return _validate(pid, endpoint, model.strip(), secret, listing)

    def _commit(self, profiles, active):
        if self._issue:
            raise ValueError(self._issue)
        if self.parent().busy or self._checking:
            raise ValueError("请先等待当前请求结束")
        lock = QLockFile(str(self._path) + ".lock")
        if not lock.tryLock(0):
            raise ValueError("模型配置正被使用，请稍后再试")
        temp = self._path.with_name(f".ai-{uuid.uuid4().hex}.tmp")
        try:
            try:
                current = sha256(self._path.read_bytes()).digest()
            except FileNotFoundError:
                current = None
            if current != self._digest:
                raise ValueError("模型配置已在其他窗口更改，请重新打开程序")
            raw = json.dumps({"active": active, "profiles": profiles}).encode()
            data = _crypt(raw, True)
            temp.write_bytes(data)
            temp.replace(self._path)
            self._digest = sha256(data).digest()
        except (OSError, AttributeError):
            raise ValueError("无法加密或保存模型配置，请检查 Windows 账号及目录写入权限") from None
        finally:
            with suppress(OSError):
                temp.unlink(missing_ok=True)
            lock.unlock()
        self._profiles, self._current = profiles, active
        self.changed.emit()

    def _set(self, pid, conf):
        old = self._profiles.get(pid, {})
        prior = old.get("recent", []) if old.get("base") == conf["base"] else []
        conf["recent"] = list(dict.fromkeys([conf["model"], *prior]))[:5]
        self._commit({**self._profiles, pid: conf}, pid)

    @Slot(str, str, str, str, bool, bool, result=str)
    def save(self, pid, base, model, key, clear, stream=True):
        try:
            conf = self._resolve(pid, base, model, key, clear)
            self._set(pid, dict(conf, stream=stream))
        except ValueError as exc:
            return str(exc)
        return ""

    @Slot(str, result=str)
    def forget(self, pid):
        try:
            self._commit({k: v for k, v in self._profiles.items() if k != pid},
                         "" if self._current == pid else self._current)
        except ValueError as exc:
            return str(exc)
        return ""

    @Slot(str, str)
    def select(self, pid, name):
        try:
            if not pid:
                self._commit(self._profiles, "")
            elif pid in self._profiles and name in self._profiles[pid]["recent"]:
                self._set(pid, dict(self._profiles[pid], model=name))
        except ValueError as exc:
            self.notice.emit("error", str(exc))

    @Slot(str, str, str, str, bool, bool, bool)
    def probe(self, pid, base, model, key, clear, listing, stream=True):
        if self._checking or self.parent().busy:
            return
        try:
            conf = self._resolve(pid, base, model, key, clear, listing=listing)
            conf["stream"] = stream
            messages = None if listing else [{"role": "user", "content": "请只回复 OK"}]
            self._probe.start(conf, messages, probe=True)
        except ValueError as exc:
            self.checked.emit("error", str(exc), [])
            return
        self._checking = "list" if listing else "test"
        self.checkingChanged.emit()

    def _checked(self, result, error):
        listing = self._checking == "list"
        self._checking = ""
        self.checkingChanged.emit()
        if error:
            self.checked.emit("error", error, [])
        elif listing:
            self.checked.emit("list", f"已获取 {len(result)} 个模型，可搜索或手动填写", result)
        else:
            self.checked.emit("success", "连接成功，所选模型已返回回复", [])

    @Slot()
    def cancel(self):
        self._probe.cancel()
        self._checking = ""
        self.checkingChanged.emit()
