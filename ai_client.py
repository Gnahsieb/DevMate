"""OpenAI-compatible chat transport. All network I/O runs through Qt's event loop."""

from enum import Enum
import ipaddress
import json
import re
from urllib.parse import urlsplit

from PySide6.QtCore import QByteArray, QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest


def base_url(value):
    raw = value.strip().rstrip("/")
    if not raw or len(raw) > 1024 or re.search(r'[\s\\?#@%\x00-\x1f\x7f]', raw):
        raise ValueError("请填入接口根地址，不要包含密钥、参数或空格")
    try:
        parts = urlsplit(raw)
        host, port = parts.hostname, parts.port
    except ValueError:
        raise ValueError("接口地址或端口格式不正确") from None
    if (not host or port == 0 or not re.fullmatch(r"[a-zA-Z0-9.:\-]+", host)
            or not re.fullmatch(r"[A-Za-z0-9._~/-]*", parts.path)
            or set(parts.path.split("/")) & {".", ".."}):
        raise ValueError("请检查接口地址、主机名及路径")
    try:
        local = ipaddress.ip_address(host).is_loopback
    except ValueError:
        local = host == "localhost"
    if parts.scheme != "https" and not (local and parts.scheme == "http"):
        raise ValueError("远程接口请使用 HTTPS，本机服务可以用 http://127.0.0.1")
    path = parts.path.removesuffix("/chat/completions").removesuffix("/models")
    address = f"[{host}]" if ":" in host else host
    endpoint = f"{parts.scheme}://{address}" + (f":{port}" if port else "") + path
    url = QUrl(endpoint, QUrl.StrictMode)
    if not url.isValid() or url.host() != host or url.port(-1) != (port or -1):
        raise ValueError("接口地址不正确，请核对主机名及端口")
    return endpoint


def valid_model(name):
    return (isinstance(name, str) and 0 < len(name) <= 192 and
            not re.search(r'[\x00-\x20\x7f-\x9f<>\\\u202a-\u202e\u2066-\u2069\ud800-\udfff]', name)
            and not name.startswith(("sk-", "Bearer ")))


def _decode(data):
    try:
        obj = json.loads(data.decode("utf-8-sig"))
    except (UnicodeError, ValueError, RecursionError):
        raise ValueError("接口返回了无效数据，请确认地址支持 Chat Completions") from None
    if not isinstance(obj, dict) or obj.get("error"):
        raise ValueError("接口返回错误，请检查模型、权限和输入长度")
    return obj


def model_ids(data):
    rows = _decode(data).get("data")
    if not isinstance(rows, list):
        raise ValueError("接口没有返回模型列表，可手动填写模型 ID")
    names = [r["id"] for r in rows if isinstance(r, dict) and valid_model(r.get("id"))]
    if not names:
        raise ValueError("没有可用模型，请手动填写模型 ID 或检查服务")
    return list(dict.fromkeys(names))[:2000]


class AgentReplyIssue(Enum):
    """Control messages for the agent worker. Never substitute a partial reply as code."""
    EMPTY = "模型没有返回操作正文"
    TRUNCATED = "本次操作超过模型输出长度"
    UNSUPPORTED = "当前接口不支持结构化输出"


class ChatResponse:
    """Accept SSE split across arbitrary byte boundaries or plain JSON."""
    def __init__(self, *, agent=False):
        self.agent = agent
        self.issue = None
        self.pending = bytearray()
        self.text = ""
        self.finished = False
        self.ended = False
        self.sse = False
        self.total = 0

    def feed(self, data, stream=False):
        self.total += len(data)
        if self.total > 12 * 1024 * 1024:
            raise ValueError("接口响应过大，请缩小任务范围")
        self.pending.extend(data)
        if not self.sse:
            prefix = self.pending[:80].decode("utf-8-sig", "ignore").lstrip()
            self.sse = stream or prefix.startswith(("data:", ":", "event:"))
        if self.sse:
            lines = self.pending.split(b"\n")
            self.pending = lines.pop()
            for line in lines:
                self._line(line)

    def _line(self, line):
        line = line.strip().removeprefix(b"\xef\xbb\xbf")
        if not line.startswith(b"data:") or self.ended:
            return
        data = line[5:].strip()
        if data == b"[DONE]":
            self.ended = True
        elif data:
            self._event(_decode(data))

    def _event(self, obj):
        choices = obj.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            return  # heartbeat or usage
        choice = choices[0]
        reason = choice.get("finish_reason")
        if reason == "length":
            if self.agent:
                self.issue = AgentReplyIssue.TRUNCATED
                self.finished = True
                return
            raise ValueError("模型回复超出长度限制，请缩小任务范围后再试")
        if reason == "content_filter":
            raise ValueError("内容被服务商拦截，请调整任务描述")
        if reason and reason not in ("stop", "end_turn", "eos"):
            raise ValueError("模型未正常完成，请选择支持文本对话的模型后重试")
        message = choice.get("delta") or choice.get("message")
        if isinstance(message, dict):
            # Only the public final answer belongs in the workbench or history.
            content = message.get("content")
            if isinstance(content, list):
                content = "".join(p["text"] for p in content if isinstance(p, dict)
                                  and p.get("type") == "text" and isinstance(p.get("text"), str))
            if isinstance(content, str):
                self.text += content
                if len(self.text) > 100_000:
                    if self.agent:
                        self.issue = AgentReplyIssue.TRUNCATED
                        self.text = ""
                        return
                    raise ValueError("回复超过 10 万字，请分批处理")
        self.finished |= bool(reason)

    def visible(self):
        # Never strip markup from inside the old/new code of a structured edit.
        if self.agent:
            return re.sub(r"(?is)^(?:\s*<think>.*?</think>)*\s*(?:<think>.*\Z)?", "", self.text).strip()
        # Some local chat templates embed a thinking block in the text channel.
        answer = re.sub(r"(?is)<think>.*?(?:</think>|\Z)", "", self.text)
        return re.sub(r"(?i)<(?:t(?:h(?:i(?:n(?:k)?)?)?)?)?\Z", "", answer).strip()

    def result(self):
        if self.sse:
            self._line(self.pending)
            if not (self.ended or self.finished):
                raise ValueError("生成途中连接中断，未保存不完整的回复")
        else:
            self._event(_decode(self.pending))
        if self.issue:
            return self.issue
        answer = self.visible()
        if not answer:
            if self.agent:
                return AgentReplyIssue.EMPTY
            raise ValueError("模型没有返回正文，请核对模型 ID 及接口类型")
        try:
            answer.encode("utf-8")
        except UnicodeError:
            raise ValueError("模型返回了无效字符，请重试") from None
        return answer


def http_error(status, listing=False):
    if 300 <= status < 400:
        return "接口发生重定向，已停止请求。请直接填写最终地址"
    if status in (401, 403):
        return "认证失败，请检查 API Key 和该模型的访问权限"
    if status == 402:
        return "服务余额不足，请核对账号额度"
    if status == 429:
        return "请求过于频繁或额度不足，请稍后再试"
    if status in (404, 405) and listing:
        return "接口不提供模型列表，请手动填写模型 ID"
    if status in (400, 404, 405, 422):
        return "请检查接口地址、模型 ID 及输入长度，确认支持 Chat Completions"
    if status == 413:
        return "请求过大，请缩短描述或拆分附件"
    return "服务暂时不可用，请稍后再试"


class ChatClient(QObject):
    """One cancellable, non-redirecting request at a time."""
    complete = Signal(object, str)
    partial = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._network = QNetworkAccessManager(self)
        self._plain_only = set()
        self._reply = None
        self._limit = QTimer(self, singleShot=True)
        self._limit.timeout.connect(lambda: self._end(None, "连接超时，请检查服务或稍后重试"))
        self._refresh = QTimer(self, singleShot=True, interval=90)
        self._refresh.timeout.connect(self._preview)

    def start(self, config, messages=None, *, probe=False, agent=False):
        if self._reply is not None:
            raise ValueError("请等待当前请求结束")
        self._listing = messages is None
        self._secret = config.get("key", "")
        self._agent = bool(agent and not self._listing and not probe)
        self._decoder = ChatResponse(agent=self._agent)
        self._raw = bytearray()
        endpoint = base_url(config["base"]) + ("/models" if self._listing else "/chat/completions")
        self._profile = (endpoint, config.get("model"))
        self._json_output = self._agent and self._profile not in self._plain_only
        request = QNetworkRequest(QUrl(endpoint))
        attr = QNetworkRequest.Attribute
        request.setAttribute(attr.RedirectPolicyAttribute, QNetworkRequest.ManualRedirectPolicy)
        for name in (attr.CookieLoadControlAttribute, attr.CookieSaveControlAttribute,
                     attr.AuthenticationReuseAttribute):
            request.setAttribute(name, QNetworkRequest.Manual)
        request.setTransferTimeout(35_000 if self._listing else 120_000)
        if self._secret:
            request.setRawHeader(b"Authorization", b"Bearer " + self._secret.encode("ascii"))
        stream = bool(config.get("stream", True))
        request.setRawHeader(b"Accept", b"application/json" if self._listing or not stream else b"text/event-stream, application/json")
        if self._listing:
            reply = self._network.get(request)
        else:
            request.setRawHeader(b"Content-Type", b"application/json")
            data = {"model": config["model"], "messages": messages, "stream": stream}
            if self._json_output:
                data["response_format"] = {"type": "json_object"}
            payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
            reply = self._network.post(request, QByteArray(payload))
        self._reply = reply
        reply.setReadBufferSize(256 * 1024)
        reply.readyRead.connect(self._read)
        reply.finished.connect(self._finished)
        self._limit.start(45_000 if self._listing else 120_000 if probe else 300_000)

    def _preview(self):
        if self._reply is not None and not self._agent:
            answer = self._decoder.visible()
            if self._secret:
                answer = answer.replace(self._secret, "••••")
            self.partial.emit(answer)

    def _read(self):
        reply = self._reply
        if reply is None:
            return
        data = bytes(reply.readAll())
        status = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute) or 0
        if not 200 <= status < 300:
            if self._json_output and status in (400, 422) and len(self._raw) < 8192:
                self._raw.extend(data[:8192-len(self._raw)])
            return
        try:
            if self._listing:
                self._raw.extend(data)
                if len(self._raw) > 4 * 1024 * 1024:
                    raise ValueError("模型列表过大，请手动填写模型 ID")
            else:
                mime = bytes(reply.rawHeader("Content-Type")).lower()
                self._decoder.feed(data, b"text/event-stream" in mime)
                if self._decoder.ended:
                    self._success()
                elif not self._refresh.isActive():
                    self._refresh.start()
        except ValueError as exc:
            self._end(None, str(exc))

    def _finished(self):
        reply = self._reply
        if reply is None:
            return
        status = reply.attribute(QNetworkRequest.HttpStatusCodeAttribute) or 0
        err = reply.error()
        if status and not 200 <= status < 300:
            if self._json_output and status in (400, 422):
                # Only an explicit parameter rejection warrants a compatibility retry.
                # Never expose a provider's error body, which may echo request data.
                tail = bytes(reply.read(8192)) if reply.bytesAvailable() else b""
                body = (bytes(self._raw) + tail)[:8192].lower()
                if any(token in body for token in (b"response_format", b"json_object", b"json mode")):
                    self._plain_only.add(self._profile)
                    self._end(AgentReplyIssue.UNSUPPORTED, "")
                    return
            self._end(None, f"HTTP {status} · {http_error(status, self._listing)}")
        elif err != QNetworkReply.NoError:
            reason = {
                QNetworkReply.SslHandshakeFailedError: "HTTPS 证书校验或握手失败，请检查接口证书",
                QNetworkReply.HostNotFoundError: "找不到接口主机，请检查地址及网络",
                QNetworkReply.ConnectionRefusedError: "连接被拒绝，请检查服务是否启动及端口是否正确",
                QNetworkReply.TimeoutError: "接口响应超时，请稍后再试",
            }.get(err, "连接中断，请检查地址和网络后重试")
            self._end(None, reason)
        else:
            if reply.bytesAvailable():
                self._read()
            if self._reply is reply:
                self._success()

    def _success(self):
        try:
            result = model_ids(self._raw) if self._listing else self._decoder.result()
            if self._secret:
                if self._listing:
                    result = [entry for entry in result if self._secret not in entry]
                elif isinstance(result, str):
                    result = result.replace(self._secret, "••••")
        except ValueError as exc:
            self._end(None, str(exc))
            return
        self._end(result, "")

    def _end(self, result, error, *, silent=False):
        reply, self._reply = self._reply, None
        if reply is None:
            return
        self._limit.stop()
        self._refresh.stop()
        reply.readyRead.disconnect(self._read)
        reply.finished.disconnect(self._finished)
        if reply.isRunning():
            reply.abort()
        reply.deleteLater()
        self._secret = ""
        self._decoder = self._raw = None
        if not silent:
            self.complete.emit(result, error)

    def cancel(self):
        self._end(None, "", silent=True)
