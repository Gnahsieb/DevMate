"""Qt boundary for project-scoped coding tasks, interruptible tests and reviews."""
from __future__ import annotations

import contextlib
import os
import queue
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Property, QLockFile, Signal, Slot
from PySide6.QtWidgets import QFileDialog

from agent_tests import detect
from agent_workspace import (AgentError, Cancelled, Journal, Project, check_cancel, clean_path, digest,
                             marker_path, pending_record, record_path, root_path)
from ai_client import ChatClient
from agent_attachments import collect, names
from conversation import protect_material
from coding_agent import Session
from skill_commands import read_skill
from ui_text import replacement


@contextlib.contextmanager
def lock_project(store, root):
    store.mkdir(parents=True, exist_ok=True)
    tag = digest(os.path.normcase(str(root)).encode())[:32]
    lock = QLockFile(str(store / (tag + ".lock")))
    if not lock.tryLock(0):
        raise AgentError("当前项目正由其他编程任务使用")
    try:
        yield
    finally:
        lock.unlock()


def test_options(recipes):
    choices = []
    available = [r for r in recipes if not r.missing and not r.build and not r.generate]
    if 1 < len(available) <= 8:
        choices.append((f"运行全部 {len(available)} 组测试", available))
    choices.extend((r.label + (f"  ·  缺少 {r.missing}" if r.missing else ""), [r]) for r in recipes)
    skip = ("不运行测试" if available else "暂不运行测试", [])
    if choices and (choices[0][1][0].missing or choices[0][1][0].generate or choices[0][1][0].build):
        choices.insert(0, skip)
    else:
        choices.append(skip)
    return choices


class AgentBridge(QObject):
    accessChanged = Signal()
    traceReady = Signal(str, "QVariantList")
    scanChanged = Signal()
    stateChanged = Signal()
    reportChanged = Signal()
    showReport = Signal(bool)
    hideReview = Signal()
    restored = Signal(str)
    _scanned = Signal(int, object, str)
    _status = Signal(object, str, object)
    _goals = Signal(object, object)
    _question = Signal(object, str, object)
    _done = Signal(object, object, str)
    _opened = Signal(object, str, bool, bool)

    def __init__(self, owner, store, make_task):
        super().__init__(owner)
        self.owner, self.store, self.make_task = owner, Path(store) / "agent-runs", make_task
        self._scanner = None
        self._scan_id = 0
        self._scan = {}
        self._spec = None
        self._python = ""
        self._scope = ""
        # Access grants never leave this window or follow a project to a new directory.
        self._grants = {}
        self._access = {}
        owner.models.changed.connect(self.accessChanged)
        if hasattr(owner._manager, "currentChanged"):
            owner._manager.currentChanged.connect(self.accessChanged)
        self._requested = "write"
        self._scan_key = None
        self._active = None
        self._worker = None
        self._pending = ""
        self._steps = []
        self._criteria = []
        self._loading = False
        self._report = {}
        self._client = ChatClient(self)
        self._client.complete.connect(self._received)
        self._scanned.connect(self._scan_finished)
        self._status.connect(self._progress)
        self._goals.connect(self._update_goals)
        self._question.connect(self._ask)
        self._done.connect(self._finish)
        self._opened.connect(self._display)

    @Property(str, notify=accessChanged)
    def access(self):
        return self._access.get(self._key(), "full")

    @Slot(str)
    def setAccess(self, mode):
        if mode in ("read", "workspace", "full") and not self.owner.busy:
            self._access[self._key()] = mode
            self.accessChanged.emit()

    @Slot(result=str)
    def chooseFolder(self):
        try:
            base = root_path(self.owner._manager.current.get("root"))
            chosen = QFileDialog.getExistingDirectory(None, "选择本轮工作的项目子目录", str(base))
            if not chosen:
                return ""
            folder = root_path(chosen)
            if folder == base:
                return "."
            scope = clean_path(folder.relative_to(base).as_posix(), folder=True)
            Project(base, scope)
            return scope
        except (AgentError, ValueError, OSError):
            self.owner.notice.emit("error", "请选择当前项目中未被忽略的子目录")
            return ""

    @Slot(str)
    def loadTrace(self, key):
        # Only decrypt this run on explicit expansion. Workbench history stays small.
        if self.owner._index.by_id.get(key, {}).get("agentRun") != key:
            return

        def read():
            try:
                entries = Journal.open(self.store, key).data["events"]
            except (OSError, AgentError, KeyError):
                entries = [dict(state="error", title="无法读取这次执行过程", detail="请核对当前工作区和账户")]
            self.traceReady.emit(key, entries)
        threading.Thread(target=read, name="DevMate execution details", daemon=True).start()

    @Slot(str)
    def undoRun(self, key):
        if self.owner._index.by_id.get(key, {}).get("agentRun") == key:
            self._load_report(key, False, True)

    @Property("QVariantMap", notify=scanChanged)
    def scan(self):
        return self._scan

    @Property("QVariantList", notify=stateChanged)
    def steps(self):
        return self._steps

    @Property("QVariantList", notify=stateChanged)
    def goals(self):
        return self._criteria

    @Slot(object, object)
    def _update_goals(self, token, entries):
        if token is self._active and not token[0].is_set():
            self._criteria = entries
            self.stateChanged.emit()

    @Property(bool, notify=stateChanged)
    def active(self):
        return self._active is not None

    @Property(bool, notify=stateChanged)
    def reviewing(self):
        return self._pending == "review"

    @Property("QVariantMap", notify=reportChanged)
    def report(self):
        return self._report

    @Property(bool, notify=reportChanged)
    def loading(self):
        return self._loading

    @Slot(result="QVariantList")
    def scopes(self):
        row = self.owner._manager.current
        result = [dict(title="整个项目", path="")]
        seen = set()
        if row.get("root"):
            base = Path(os.path.abspath(row["root"]))
            for comp in row.get("components", []):
                try:
                    name = Path(os.path.abspath(base / comp["path"])).relative_to(base).as_posix()
                    name = clean_path(name, folder=True)
                    if name.casefold() not in seen and (base / name).is_dir():
                        result.append(dict(title=f"{comp['name']}  ·  {name}", path=name))
                        seen.add(name.casefold())
                except (KeyError, OSError, ValueError):
                    continue
        return result

    @Slot()
    def choosePython(self):
        chosen, _ = QFileDialog.getOpenFileName(None, "选择 Python 解释器", "", "Python (python.exe python3.exe py.exe)")
        if chosen and Path(chosen).name.lower() in ("python.exe", "python3.exe", "py.exe"):
            self._python = os.path.abspath(chosen)
            self.inspect(self._scope)

    @Slot()
    def stopScan(self):
        self._scan_id += 1
        if self._scanner:
            self._scanner.set()
        self._spec = None

    def _key(self):
        profile = self.owner._manager.current
        config = self.owner.models.snapshot() or {}
        return (profile.get("id"), os.path.normcase(os.path.abspath(profile.get("root") or ".")),
                config.get("provider"), config.get("base"), config.get("model"))

    @Slot(str, result="QVariantMap")
    def preferences(self, route):
        self._requested = route
        grant = self._grants.get(self._key(), {})
        return dict(scope=grant.get("scope", ""), retries=grant.get("retries", 2), saved=bool(grant))

    @Slot()
    def revokeAccess(self):
        self._grants.pop(self._key(), None)
        self.owner.notice.emit("info", "已恢复自动选择测试和项目范围")

    @Slot(int, int, result=bool)
    def rememberAccess(self, selected, retries):
        if not self._spec or self._scan_key != self._key() or not 0 <= retries <= 3:
            return False
        _, project, choices = self._spec
        if not -1 <= selected < len(choices):
            return False
        rights = {"write": ("write", "review", "read", "test"),
                  "review": ("review", "read", "test"), "read": ("read",), "test": ("test",)}
        permit = rights["write" if self._requested == "scope" else self._requested]
        recipes = None if selected == -1 else tuple(choices[selected][1]) if self._requested != "read" else ()
        self._grants[self._scan_key] = dict(scope=project.scope, commands=recipes, retries=retries,
                                            rights=permit)
        return True

    @Slot(str)
    def inspect(self, scope):
        self.stopScan()
        self._scan_key = self._key()
        self._scope = scope
        number, python = self._scan_id, self._python
        profile = self.owner._manager.current
        existing_only = not self.owner.models.active or self._requested == "test"
        cancel = self._scanner = threading.Event()
        self._scan = dict(busy=True)
        self.scanChanged.emit()

        def work():
            error = ""
            result = None
            try:
                project = Project(profile.get("root"), scope).scan(cancel)
                available = detect(project, cancel, python)
                if existing_only:
                    available = [r for r in available if not r.generate]
                result = (profile["id"], project, test_options(available))
            except Cancelled:
                return
            except AgentError as exc:
                error = str(exc)
            except Exception:
                error = "未能扫描项目，请检查路径、文件和读取权限"
            if not cancel.is_set():
                self._scanned.emit(number, result, error)
        threading.Thread(target=work, daemon=True).start()

    @Slot(int, object, str)
    def _scan_finished(self, number, spec, error):
        if number != self._scan_id:
            return
        if self._scan_key != self._key():
            spec, error = None, "项目或模型已切换，请重新发送"
        self._spec = spec
        if error:
            self._scan = dict(busy=False, error=error)
        else:
            _, project, choices = spec
            grant = self._grants.get(self._scan_key, {})
            same_scope = grant.get("scope") == project.scope
            selected = next((i for i, (_, items) in enumerate(choices)
                             if same_scope and tuple(items) == grant.get("commands")), -1)
            trusted = (same_scope and self._requested in grant.get("rights", ())
                       and (self._requested == "read" or selected >= 0))
            changed = same_scope and bool(grant.get("commands")) and selected < 0
            if self._requested == "test" and (selected < 0 or not choices[selected][1]):
                selected = next((i for i, (_, items) in enumerate(choices)
                                 if items and not any(r.generate or r.missing for r in items)), -1)
                trusted = False
            self._scan = dict(busy=False, ready=True, folder=str(project.root), count=len(project.files),
                              trusted=trusted, preset=max(0, selected),
                              changed=changed, manual=selected >= 0 and self._requested == "scope",
                              recovery=pending_record(self.store, project, spec[0]),
                              partial=project.cutoff, models=[name for name, _ in choices],
                              tests=[dict(commands="\n".join(r.label for r in rows),
                                          missing=next((r.missing for r in rows if r.missing), ""),
                                          build=any(r.build for r in rows),
                                          generate=any(r.generate for r in rows)) for _, rows in choices],
                              python=any("python " in n for n, _ in choices), pythonPath=self._python)
        self.scanChanged.emit()

    def identity(self):
        return self._key(), self.access

    def continue_turn(self, row, route, folder, body, images):
        """The router has no filesystem access. Recheck local limits before activating tools."""
        settings = self._grants.get(self._key(), {})
        self._launch(row["prompt"], "", row.get("previousId", ""), None, route == "read",
                     route == "review", settings.get("retries", 2), "", settings=settings,
                     folder=folder, routed=(row, body, images), verify_only=route == "verify")

    @Slot(str, str, str, str, str, str)
    def runTask(self, prompt, attachment, previous, route, skill, folder):
        """Start immediately. Discovery is a cancellable step of the turn, not a dialog."""
        if route not in ("read", "write", "review", "test"):
            self.owner._reject("无法识别本次项目操作")
            return
        settings = self._grants.get(self._key(), {})
        self._launch(prompt, attachment, previous, None, route == "read", route == "review",
                     settings.get("retries", 2), skill, settings=settings, folder=folder)

    @Slot(str, str, str, int, bool, bool, int)
    @Slot(str, str, str, int, bool, bool, int, str)
    def start(self, prompt, attachment, previous, selected, read_only, review, retries, skill=""):
        self._launch(prompt, attachment, previous, selected, read_only, review, retries, skill)

    def _launch(self, prompt, attachment, previous, selected, read_only, review, retries, skill,
                *, settings=None, folder="", routed=None, verify_only=False):
        owner = self.owner
        if owner.busy != bool(routed):
            return
        reject = (lambda message: owner._finish(None, message)) if routed else owner._reject
        direct = selected is None
        if (not direct and not self._spec) or owner.models.checking or self._loading:
            reject("请等项目检查和模型检测结束后重试")
            return
        profile = dict(owner._manager.current)
        config = owner._config if routed else owner.models.snapshot()
        offline = not config or skill in ("replace", "test")
        permission = self.access
        read_only = read_only or permission == "read"
        review = review and not read_only
        python = self._python
        try:
            pid = profile["id"]
            root = root_path(profile.get("root"))
            custom = skill in owner._custom
            history = owner._index.turns(previous)
            if previous and (previous not in owner._index.heads or not history or history[-1]["projectId"] != pid):
                raise AgentError("请在原项目中打开对话后重试")
            if read_only and (skill in ("test", "replace") or verify_only):
                raise AgentError("当前为只读，无法写入或运行测试。请在输入框左下角切换权限")
            if offline:
                if skill not in ("test", "replace") or attachment or custom:
                    raise AgentError("此需求需要模型，请在输入框下方选择可用的 AI 模型")
                if skill == "replace" and not replacement(prompt):
                    raise AgentError("用法示例　/replace 把登录页的「原文」改成「新文案」")
                config = dict(provider="本地执行", model="本地执行", base="local-only")
            if custom and attachment:
                raise AgentError("调用自定义技能时请先移除附件")
            if not 0 <= retries <= 3:
                raise AgentError("请选择有效的修复次数")
            if not owner._can_save:
                raise AgentError("当前对话记录无法写入，请先检查工作区")
            if direct:
                scope = ("" if folder == "." else folder) if folder else settings.get("scope", "")
                planned = settings.get("commands") if scope == settings.get("scope", "") else None
                if skill == "test" and (not planned or any(r.generate for r in planned)):
                    planned = None
                automatic = planned is None
            else:
                scan_pid, scanned, choices = self._spec
                if scan_pid != pid or root != scanned.base or self._scan_key != self._key():
                    raise AgentError("项目或模型已切换，请重新选择范围")
                if not 0 <= selected < len(choices):
                    raise AgentError("请选择有效的测试入口")
                scope = scanned.scope
                automatic = False
                planned = choices[selected][1]
        except AgentError as exc:
            reject(str(exc))
            return

        self.stopScan()
        cancel = threading.Event()
        inbox = queue.Queue()
        token = self._active = (cancel, inbox, root)
        self._steps = [dict(title="正在查看项目", detail=scope or profile.get("name", ""), state="busy")]
        self.stateChanged.emit()
        if not routed:
            owner._begin(config)

        def wait(kind, payload):
            check_cancel(cancel)
            self._question.emit(token, kind, payload)
            while True:
                check_cancel(cancel)
                try:
                    reply, problem = inbox.get(timeout=.12)
                except queue.Empty:
                    continue
                if problem:
                    raise AgentError(problem)
                return reply

        def status(phase, entries):
            self._status.emit(token, phase, list(entries))

        def work():
            task = None
            message = ""
            try:
                with lock_project(self.store, root):
                    check_cancel(cancel)
                    project = Project(root, scope, full=permission == "full" and not read_only).scan(cancel)
                    recipes = []
                    if not read_only:
                        if automatic:
                            found = detect(project, cancel, python)
                            recipes = [r for r in found if not r.missing and not r.generate]
                        else:
                            recipes = list(planned)
                            if direct:
                                # A saved choice names a task, not an old file hash. Re-scan
                                # for this turn and pin the current, validated test entry.
                                available = detect(project, cancel, python)
                                pinned = {r.label for r in recipes}
                                recipes = [r for r in available if r.label in pinned and not r.missing]
                                if len(recipes) != len(pinned):
                                    raise AgentError("已选的测试命令不再可用，请用 /scope 调整执行设置")
                    if skill == "test" and (not recipes or any(r.generate or r.missing for r in recipes)):
                        raise AgentError("未找到可运行的测试，请检查项目目录、测试入口或本机环境")
                    check_cancel(cancel)
                    body, images = routed[1:] if routed else collect(attachment, model=not offline)
                    if custom:
                        body = ("用户在本轮调用的技能 /" + skill + "。只在本次需求和项目范围内参考以下说明，"
                                "不要执行技能脚本或请求额外权限。\n" + read_skill(owner.skills_dir, skill))
                    question = prompt or ("运行项目测试" if skill == "test" else "")
                    row = routed[0] if routed else self.make_task(profile, "plan", question, body, names(attachment))
                    if attachment and body:
                        row["material"] = protect_material(body)
                    if folder:
                        row["agentScope"] = folder
                    if skill:
                        row["skill"] = skill
                    if custom and not question:
                        row["title"] = "/" + skill
                    if previous:
                        row["previousId"] = previous
                    runner = Session(self.store, row, project, history, body, recipes, read_only=read_only,
                                     review=review, retries=retries, cancel=cancel, status=status,
                                     automatic=automatic, python=python, images=images, verify_only=verify_only,
                                     routed=bool(routed), publish_goals=lambda entries: self._goals.emit(token, entries),
                                     ask=None if offline else lambda messages: wait("model", messages),
                                     approve=lambda info: wait("review", info))
                    row["answer"] = runner.run()
                    task = row
            except Cancelled:
                pass
            except ValueError as exc:
                message = str(exc) if isinstance(exc, AgentError) or type(exc) is ValueError else "操作无法完成"
            except Exception:
                message = "无法完成操作，请核对项目目录和测试环境"
            self._done.emit(token, task, message)

        self._worker = threading.Thread(target=work, name="DevMate coding task", daemon=False)
        self._worker.start()

    @Slot(object, str, object)
    def _ask(self, token, kind, payload):
        if token is not self._active or token[0].is_set():
            return
        self._pending = kind
        self.stateChanged.emit()
        if kind == "review":
            self._report = payload
            self.reportChanged.emit()
        else:
            try:
                self._client.start(self.owner._config, payload, agent=True)
            except (ValueError, RuntimeError):
                self._received(None, "无法连接当前模型")

    @Slot(object, str)
    def _received(self, result, error):
        if self._active and self._pending == "model":
            self._pending = ""
            self._active[1].put((result, error))

    @Slot(bool)
    def decide(self, accept):
        if self._active and self.reviewing:
            self._pending = ""
            self._active[1].put((accept, ""))
            self.stateChanged.emit()

    @Slot(object, str, object)
    def _progress(self, token, phase, entries):
        if token is self._active and not token[0].is_set():
            self.owner._phase = phase
            self._steps = entries
            self.owner.progressChanged.emit()
            self.stateChanged.emit()

    @Slot(object, object, str)
    def _finish(self, token, task, error):
        if token is not self._active:
            return
        self._active = None
        self._pending = ""
        self._steps = []
        self._criteria = []
        self.stateChanged.emit()
        if task is not None:
            self.owner._pending = task
            self.owner._answer(task["answer"], "")
            if not self.owner.item(task["id"]):
                self.inspectRun(task["id"], False)
            else:
                with contextlib.suppress(OSError):
                    marker_path(self.store, token[2], task["projectId"], task["id"]).unlink(missing_ok=True)
        else:
            self.owner._finish(None, error)
            if not error:
                self.owner.notice.emit("info", "已停止，输入内容已保留")

    def cancel(self):
        if self._active:
            self._active[0].set()
            self._client.cancel()
            review = self.reviewing
            self._pending = ""
            if review:
                self.hideReview.emit()
            self.owner._phase = "正在停止并检查改动"
            self.owner.progressChanged.emit()
            self.stateChanged.emit()

    @Slot()
    def shutdown(self):
        self.stopScan()
        self.cancel()
        if self._worker and self._worker.is_alive():
            self._worker.join()

    @Slot(str, bool)
    def inspectRun(self, key, logs):
        self._load_report(key, logs, False)

    @Slot()
    def undo(self):
        self._load_report(self._report.get("key", ""), False, True)

    @Slot()
    def keepChanges(self):
        if self._loading or self.active or not self._report.get("recovery"):
            return
        try:
            record = Journal.open(self.store, self._report["key"])
            record.bind(self.owner._manager.current)
            with lock_project(self.store, record.project.base):
                record.acknowledge()
        except (AgentError, OSError):
            self.owner.notice.emit("error", "请先确认该项目没有其他任务，且工作区可写")
            return
        self._scan["recovery"] = ""
        self.scanChanged.emit()
        self._report["recovery"] = False
        self.reportChanged.emit()

    def _load_report(self, key, logs, undo):
        if self._loading or self.active or (undo and self.owner.busy):
            return
        self._loading = True
        self.reportChanged.emit()
        profile = self.owner._manager.current

        def work():
            result, message = {}, ""
            try:
                record = Journal.open(self.store, key)
                if undo:
                    record.bind(profile)
                    with lock_project(self.store, record.project.base):
                        record.restore(manual=True)
                result = record.view()
                if not undo and key == self._scan.get("recovery"):
                    result["recovery"] = True
                    result["status"] = "上次任务未正常结束"
                if result["state"] == "undone":
                    result["status"] = "已撤回修改"
            except AgentError as exc:
                message = str(exc)
            except Exception:
                message = "无法读取改动记录或恢复文件，请核对工作区权限"
            self._opened.emit(result, message, logs, undo)

        threading.Thread(target=work, name="DevMate change record", daemon=False).start()

    def forget(self, keys):
        for key in keys:
            try:
                record_path(self.store, key).unlink(missing_ok=True)
            except (OSError, AgentError):
                self.owner.notice.emit("error", "对话已删除，但有一份本机加密备份无法清理")

    @Slot(object, str, bool, bool)
    def _display(self, result, message, logs, undo):
        self._loading = False
        if message:
            self.reportChanged.emit()
            self.owner.notice.emit("error", message)
            return
        self._report = result
        self.reportChanged.emit()
        if undo:
            key = result["key"]
            if key == self._scan.get("recovery"):
                self._scan["recovery"] = ""
                self.scanChanged.emit()
            if any(row.get("agentRun") == key for row in self.owner._items):
                self.owner._commit([dict(item, agentStatus="已撤回修改", agentOutcome="undone") if item.get("agentRun") == key
                                    else item for item in self.owner._items])
            self.restored.emit(key)
            self.owner.notice.emit("success", "已撤回本次源码修改")
        else:
            self.showReport.emit(logs)
