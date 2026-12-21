"""Single-turn composer commands. Words in a document or a history item never run a skill."""
from __future__ import annotations

import re
import os
import stat
from pathlib import Path

from agent_workspace import AgentError, REDACTED, read_small, safe_text, text_of


def _skill(name, title, hint, route, *aliases, empty=False):
    return dict(name=name, title=title, hint=hint, route=route, aliases=list(aliases), empty=empty)


SKILLS = (
    _skill("plan", "任务规划", "分解任务和验收标准，暂不改代码", "plan", "规划", "任务规划"),
    _skill("ask", "只读分析", "在项目里找代码、解释实现，不写入文件", "read", "read", "只读", "分析"),
    _skill("review", "先看差异", "每次修改前先展示差异，确认后再写入", "review", "diff", "预览", "先看差异"),
    _skill("replace", "本地文案替换", "离线替换唯一匹配的界面文案，如把登录页的「旧标题」改成「新标题」", "write", "本地替换"),
    _skill("test", "运行测试", "只运行选定的测试并查看日志", "test", "tests", "测试", empty=True),
    _skill("brief", "需求拆解", "从文字或附件提取需求与验收条件", "brief", "需求", "拆解", "需求拆解", empty=True),
    _skill("inspect", "项目检查", "检查组件路径、依赖和启动配置", "inspect", "check", "检查", "项目检查", empty=True),
    _skill("guide", "协作说明", "起草项目的 AGENTS.md", "guide", "agents", "协作", "协作说明", empty=True),
    _skill("chat", "普通对话", "仅使用当前对话和附件，不查看项目源码", "chat", "对话", "聊天"),
    _skill("scope", "执行设置", "设置项目范围、测试方式和自动修复次数", "scope", "权限", "范围", empty=True),
    _skill("help", "技能中心", "查看所有可用的斜杠命令", "help", "skills", "帮助", empty=True),
)
BY_NAME = {alias: skill for skill in SKILLS for alias in [skill["name"], *skill["aliases"]]}
COMMAND = re.compile(r"[/／]([\w-]{1,64})(?=\s|$)")
_EDIT_NAMES = ("edit", "fix", "agent", "修改", "修复")


def _real_directory(path):
    info = path.lstat()
    return stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400


def local_skills(directory):
    """Discover names only. Do not scan projects, host credentials, scripts or linked folders."""
    names = {}
    try:
        if not _real_directory(directory):
            return names
        with os.scandir(directory) as items:
            for entry in items:
                if len(names) >= 150:
                    break
                name = entry.name.casefold()
                if (not re.fullmatch(r"[a-z0-9\u3400-\u9fff][a-z0-9_\u3400-\u9fff-]{0,39}", name)
                        or name in BY_NAME or name in _EDIT_NAMES or name == "auto"):
                    continue
                try:
                    folder = Path(entry.path)
                    if not _real_directory(folder):
                        continue
                    file = folder / "SKILL.md"
                    info = file.lstat()
                    if (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= 32768
                            and not getattr(info, "st_file_attributes", 0) & 0x400):
                        names[name] = file
                except OSError:
                    continue
    except OSError:
        pass
    return names


def read_skill(directory, name):
    file = local_skills(directory).get(name)
    if not file:
        raise AgentError("找不到这个技能，请检查技能目录和 SKILL.md")
    body = text_of(read_small(file, 32768)).strip()
    if not body or REDACTED in safe_text(body):
        raise AgentError("技能为空或可能包含密钥，请检查 SKILL.md 后再试")
    return body


def catalog(custom):
    return [*SKILLS, *(_skill(name, "自定义技能", "使用本机 SKILL.md，按当前权限执行", "write", empty=True)
                       for name in sorted(custom))]


def resolve(value, *, project, follow=False, attached=False, custom=()):
    """Only an explicit command opts out of model routing. History is model context."""
    text = value.strip()
    token = COMMAND.match(text)
    skill = None
    if token:
        name = token[1].casefold()
        skill = BY_NAME.get(name)
        if not skill and name in _EDIT_NAMES:
            skill = _skill("edit", "修改项目", "", "write")
        if not skill and name in custom:
            if attached:
                return dict(error="调用自定义技能时请先移除附件。")
            return dict(route="write", prompt=text[token.end():].strip(), skill=name, custom=True)
        if not skill:
            return dict(error=f"没有找到 /{name}。输入 / 查看可用技能，或用 /chat 发送原文。")
        text = text[token.end():].strip()
        if not text and not attached and not skill["empty"]:
            return dict(error=f"请在 /{skill['name']} 后面输入内容。")
        route = skill["route"]
        if skill["name"] in ("guide", "inspect", "scope", "test", "replace", "help") and attached:
            return dict(error="此命令不读取附件，请先移除附件。")
        if route in ("scope", "test", "help") and text:
            return dict(error=f"/{skill['name']} 单独使用即可。如需修改代码，请直接输入需求。")
    elif text in ("/", "／"):
        return dict(error="请从列表中选择一个技能。")
    else:
        route = "auto" if project else "chat"
    return dict(route=route, prompt=text, skill=skill["name"] if skill else "")
