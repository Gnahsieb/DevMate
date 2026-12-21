"""Resolve structured Agent verification requests. A model never supplies a shell string."""
from __future__ import annotations

import json
from pathlib import Path
import re

from agent_tests import Recipe, _bin, _npm, _python, file_check
from agent_workspace import AgentError, clean_path, digest, is_test, text_of


_ALLOWED_JS = frozenset(("--runInBand", "--runTestsByPath", "--no-cache", "--silent",
                         "--run", "--watch=false", "--bail", "--verbose", "--ci"))
_ALLOWED_PY = frozenset(("-q", "-x", "-v", "-s", "--disable-warnings", "--tb=short", "--tb=long",
                         "--maxfail=1"))


def _source(project, folder, value):
    name = clean_path((folder + "/" if folder else "") + value.removeprefix("./"))
    if name not in project.files or value.startswith(("-", "/", "\\")):
        raise AgentError("命令参数必须指向当前项目中的已知文件")
    raw = project.raw(name)
    return name, raw


def _inputs(project, folder, parameters, allowed, extensions):
    result = []
    for param in parameters:
        if param in allowed:
            result.append(param)
            continue
        name, _ = _source(project, folder, param)
        if not is_test(name) or not name.lower().endswith(extensions):
            raise AgentError("请指定已有测试文件，或使用项目的默认测试入口")
        result.append(name[len(folder)+1:] if folder else name)
    return result


def command_recipe(project, request, python=""):
    if not project.full:
        raise AgentError("当前权限只允许运行已检测到的验证方式")
    values = request.get("argv")
    if (not isinstance(values, list) or not 2 <= len(values) <= 20 or not all(
            isinstance(arg, str) and 0 < len(arg) <= 320 and not re.search(r'[\x00-\x1f;&|<>$%\x60"]', arg)
            for arg in values)):
        raise AgentError("run 要求独立的 argv 参数列表，不接受终端脚本或组合命令")
    folder = request.get("cwd", "")
    folder = "" if folder in (".", "") else clean_path(folder, folder=True)
    program, *args = values
    extensions = (".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx")
    if program == "npm":
        parts = ["run", "test", *args[1:]] if args[0] == "test" else args
        if len(parts) < 2 or parts[0] != "run" or not re.fullmatch(r"test(?::[\w-]+)*|typecheck|type-check", parts[1]):
            raise AgentError("npm 只允许执行本项目定义的 test、test:* 或类型检查脚本")
        marker, raw = _source(project, folder, "package.json")
        try:
            script = json.loads(text_of(raw))["scripts"][parts[1]]
        except (TypeError, ValueError, RecursionError, KeyError):
            raise AgentError("package.json 中没有对应测试脚本") from None
        if (not isinstance(script, str) or not script.strip() or "no test specified" in script.lower()
                or re.search(r"(?i)(?:--watch\b|--ui\b|:watch\b)", script)):
            raise AgentError("请使用可独立完成的非监听测试脚本")
        if len(parts) > 2 and parts[2] != "--":
            raise AgentError("请在 npm run 脚本名后用 -- 传递测试参数")
        extra = _inputs(project, folder, parts[3:], _ALLOWED_JS, extensions)
        if any(" " in param or re.search(r"[!()^']", param) for param in extra):
            raise AgentError("npm 脚本参数不支持空格和特殊字符")
        tool = _npm()
        if not tool:
            raise AgentError("此电脑未找到可执行的 npm")
        params = parts[:2] + (["--", *extra] if extra else [])
        if re.fullmatch(r"vitest(?:\s+--\S+)*", script.strip()) and "--run" not in script and "--run" not in extra:
            if not extra:
                params.append("--")
            params.append("--run")
        return Recipe("npm " + " ".join(params), folder, tuple(tool + params), marker, digest(raw),
                      check=not parts[1].startswith("test"))
    if program == "node":
        if len(args) == 2 and args[0] == "--check":
            name, _ = _source(project, folder, args[1])
            if Path(name).suffix not in (".js", ".mjs", ".cjs"):
                raise AgentError("node --check 仅适用于 JavaScript 文件")
            item = file_check(project, name, python)
            if not item:
                raise AgentError("此电脑未找到可执行的 Node.js")
            return item
        use_runner = args[0] == "--test"
        files = _inputs(project, folder, args[1:] if use_runner else args, (), (".js", ".mjs", ".cjs"))
        if not files or (not use_runner and len(files) != 1):
            raise AgentError("指定一个独立的 Node 测试脚本，或使用 node --test 和已有测试文件")
        tool = _bin("node")
        marker, raw = _source(project, folder, files[0])
        params = (["--test"] if use_runner else []) + files
    elif program in ("python", "pytest"):
        params = (["-m", "pytest"] + args) if program == "pytest" else args
        if len(params) < 3 or params[0] != "-m" or params[1] not in ("pytest", "unittest"):
            raise AgentError("请使用 python -m pytest 或 python -m unittest 并指定项目内测试文件")
        options = _ALLOWED_PY if params[1] == "pytest" else ("-q", "-v", "-f")
        params = params[:2] + _inputs(project, folder, params[2:], options, (".py",))
        files = [x for x in params[2:] if x.endswith(".py")]
        if not files:
            raise AgentError("请指定一个已有的 Python 测试文件")
        marker, raw = _source(project, folder, files[0])
        tool = _python(project.root / folder, python)
        program = "python"
    else:
        raise AgentError("run 支持 npm 脚本、Node 和 Python 定向测试，其他测试请用 test 动作")
    if not tool:
        raise AgentError("此电脑未找到 " + program)
    return Recipe(program + " " + " ".join(params), folder, (tool, *params), marker, digest(raw))
