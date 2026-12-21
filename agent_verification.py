"""Select relevant checks and explain real diagnostics without altering the test suite."""
from __future__ import annotations

import re

from agent_tests import execute, file_check, related
from agent_workspace import AgentError, Cancelled, check_cancel, is_manifest, is_test


def failures(rows):
    return [r for r in rows if not r["passed"] and not r.get("baseline")]


def jest_signature(result):
    """Use the failed suite names and concrete diagnostics, never a nonzero exit code alone."""
    if result["passed"] or result.get("problem"):
        return ()
    source = result["log"].replace("\\", "/")
    if not re.search(r"(?i)must contain at least one test|cannot find module|failed to run|jest encountered", source):
        return ()
    keys = []
    for line in source.splitlines():
        text = line.strip()
        if re.match(r"^(?:FAIL\b|●|✕|×|✗|(?:\w*Error|Error):|Cannot find module|"
                    r"Your test suite|Test Suites:|Tests:|Expected:|Received:|Jest encountered)", text, re.I):
            keys.append(re.sub(r"\s+\(\d+(?:\.\d+)?\s*s\)$", "", text))
    return tuple(sorted(keys)) if any(t.startswith("FAIL ") for t in keys) else ()


def jest_report(row):
    """Group collection errors by suite. A FAIL path is relative to the command's cwd."""
    text = row.get("log", "").replace("\\", "/")
    if row.get("passed") or not re.search(r"(?im)^(?:\s*FAIL\s+|Test Suites:)", text):
        return {}
    sections = re.split(r"(?m)^[ \t]*FAIL[ \t]+([^\n]+)\n?", text)
    empty, imports = [], []
    for i in range(1, len(sections), 2):
        path = re.sub(r"\s+\(\d+(?:\.\d+)?\s*s\)$", "", sections[i].strip()).removeprefix("./")
        block = sections[i+1]
        if "must contain at least one test" in block.lower():
            empty.append(path[:450])
        for missing in re.finditer(r"""(?i)cannot find module\s+['"]([^'"\n]{1,135})['"]""", block):
            imports.append(dict(suite=path[:450], module=missing[1]))
    total = re.search(r"(?im)^Tests:\s*[^\n]*?\b(\d{1,8})\s+total\b", text)
    failed = re.search(r"(?im)^Test Suites:\s*(\d{1,8})\s+failed\b", text)
    if not (empty or imports or total or failed):
        return {}
    return dict(emptySuites=list(dict.fromkeys(empty))[:32], moduleErrors=imports[:16],
                tests=int(total[1]) if total else None, failedSuites=int(failed[1]) if failed else None)


def verification_feedback(row, project, recipes):
    """Use only paths and commands that the local project scan actually found."""
    info = dict(evidence=row["evidence"], command=row["command"], cwd=row.get("cwd", ""),
                passed=row["passed"], exitCode=row["exitCode"], problem=row.get("problem", ""),
                preexisting=bool(row.get("preexisting")))
    report = jest_report(row)
    if not report:
        return info
    prefix = info["cwd"] + "/" if info["cwd"] else ""
    paths = [*report["emptySuites"], *(e["suite"] for e in report["moduleErrors"])]
    candidates = [prefix + "package.json", *(prefix + "jest.config." + ext for ext in ("js", "cjs", "mjs", "ts", "json"))]
    for path in paths:
        options = [prefix + path, path]
        match = next((p for p in options if p in project.files), None)
        if match:
            candidates.append(match)
    report["readableFiles"] = [p for p in dict.fromkeys(candidates) if p in project.files][:24]
    report["standaloneChecks"] = [r.label for r in recipes if r.cwd == info["cwd"]
                                  and r.marker in candidates and r.kind.startswith("node ") and not r.check][:16]
    report["guidance"] = ("先核实测试收集范围和导入别名。使用 readableFiles 中的项目路径，分批读取。"
                          "未注册用例的文件可能是独立脚本，需核实内容。独立脚本通过不能覆盖 Jest 失败。"
                          "只修复目标范围内的问题。不能修改测试配置时，复查本轮改动并如实报告阻碍。")
    info["jest"] = report
    return info


def diagnostic(row):
    text = row.get("log", "")
    messages = []
    if row.get("problem"):
        messages.append(row["problem"])
    report = jest_report(row)
    if report.get("tests") == 0:
        failed = report.get("failedSuites")
        messages.append((f"Jest {failed} 个套件失败，" if failed else "Jest ") + "实际运行 0 条用例")
    if report.get("emptySuites"):
        messages.append(f"{len(report['emptySuites'])} 个文件没有注册用例")
    elif "must contain at least one test" in text.lower():
        messages.append("Jest 收集到没有注册用例的文件")
    missing = re.search(r"""(?i)cannot find module\s+['"]([^'"\n]{1,135})['"]""", text)
    if missing:
        location = report["moduleErrors"][0]["suite"] + " " if report.get("moduleErrors") else ""
        messages.append(location + "无法解析模块 " + missing[1])
    if not messages:
        for line in reversed(text.splitlines()):
            if re.search(r"(?i)\b(?:\w*Error|FAIL|exception|expected|failed|fatal)\b|失败|错误", line):
                messages.append(line.strip()[:175])
                break
    return "，".join(messages) or "退出码 " + str(row.get("exitCode"))


def _component_checks(recipes, files):
    chosen = related(recipes, files)
    # A missing executable in one component cannot block verification of another.
    return [r for r in chosen if not r.missing and not r.generate]


class Verification:
    """One run can have several edit/retest rounds plus a pre-edit comparison."""

    def __init__(self, session, automatic, python):
        self.session = session
        self.automatic = automatic
        self.python = python
        self.baseline = {}
        self.current = []
        self.last = []
        self.before_failure = False
        self.no_tests = ""

    def _run(self, recipe, *, baseline=False):
        s = self.session
        noun = "修改前检查" if baseline else "语法检查" if recipe.check else "编译" if recipe.build else "测试"
        action = ("正在检查修改前的状态" if baseline else "正在检查语法" if recipe.check
                  else "正在编译" if recipe.build else "正在运行测试")
        s.event(action, recipe.label, "busy")
        try:
            row = execute(s.project, recipe, s.cancel, timeout=45 if baseline else 180,
                          progress=lambda log: s.event(action, recipe.label, "busy", log))
        except Cancelled:
            raise
        except AgentError as exc:
            row = dict(command=recipe.label, exitCode=None, passed=False, seconds=0,
                       build=recipe.build, check=recipe.check, problem=str(exc), log="")
        row.update(round=s.edits, baseline=baseline, cwd=recipe.cwd)
        s.tests.append(row)
        note = "通过" if row["passed"] else "未通过"
        detail = f"{recipe.label}  ·  {row['seconds']:g} 秒"
        output = (row.get("problem") or "") + ("\n" + row["log"] if row["log"] else "")
        s.event(noun + note, detail, "ok" if row["passed"] else "error", output.strip()[-2800:])
        s.journal.check_ownership()
        return row

    def before(self, changes):
        """Check Jest's pre-edit state once. Explicit earlier test runs also count."""
        s = self.session
        if s.edits or not self.automatic:
            return
        for recipe in _component_checks(s.recipes, [c.name for c in changes]):
            if recipe.label in self.baseline or not recipe.kind.startswith("npm run "):
                continue
            if not recipe.marker:
                continue
            block = s.project.raw(recipe.marker).lower()
            if b"jest" in block or b"test:unit" in block:
                self.baseline[recipe.label] = self._run(recipe, baseline=True)
                check_cancel(s.cancel)

    def after(self, changes):
        s = self.session
        s.recipes = [r.after_edit(s.project, changes) for r in s.recipes]
        names = [c.name for c in s.journal.changes() if c.before != c.after]
        self.current = (_component_checks(s.recipes, names) if self.automatic else list(s.recipes))
        s.extra_checks = [r.after_edit(s.project, changes) for r in s.extra_checks]
        self.current.extend(r for r in s.extra_checks if r.label not in {t.label for t in self.current})
        self.last = []
        self.before_failure = False
        self.no_tests = ""
        if not s.board.run_tests:
            self.current = []
            self.no_tests = "本轮计划不运行命令，仅可复查文件内容"
            s.event("仅核对文件", self.no_tests, "info")
        elif self.automatic and not self.current:
            for name in names:
                if is_manifest(name) or is_test(name):
                    continue
                check = file_check(s.project, name, self.python)
                if check:
                    self.current.append(check)
            self.no_tests = "当前改动范围没有可运行的测试入口"
            if self.current:
                self.no_tests += "，可以检查语法"
            s.event("检查测试入口", self.no_tests, "info")
        s.verified = False

    def run(self, selected=None):
        s = self.session
        if selected is None:
            selected = self.current if s.edits else s.recipes
        # No subset, including the recommended set, erases an independent failure.
        names = {r.label for r in selected}
        self.last = [row for row in self.last if row["command"] not in names]
        for recipe in selected:
            check_cancel(s.cancel)
            row = self._run(recipe)
            self.last.append(row)
            if not s.edits:
                self.baseline[recipe.label] = row
            else:
                old = self.baseline.get(recipe.label)
                signature = jest_signature(row)
                if old and signature and signature == jest_signature(old):
                    row["preexisting"] = True
        failed = failures(self.last)
        self.before_failure = bool(failed and all(r.get("preexisting") for r in failed))
        if self.before_failure:
            s.event("对比修改前后", "失败的测试文件和诊断相同", "info")
        return bool(self.last) and not failed

    def status(self):
        if not self.last:
            return "未运行测试"
        if failures(self.last):
            return "原有测试仍未通过" if self.before_failure else "验证未通过"
        if all(r.get("check") for r in self.last):
            return "语法检查通过 · 未运行单元测试"
        if all(r["build"] or r.get("check") for r in self.last):
            return "编译通过 · 未运行单元测试"
        return "测试通过"

    def summary(self):
        if not self.last:
            return self.no_tests
        lines = []
        # Never hide the failing command behind a long list of passing checks.
        for row in sorted(self.last, key=lambda item: item["passed"])[:10]:
            label = row["command"].replace(chr(96), "'")
            detail = "通过" if row["passed"] else "未通过，" + diagnostic(row)
            lines.append(f"- {chr(96)}{label}{chr(96)}　{detail}")
        if len(self.last) > 10:
            lines.append(f"- 其余 {len(self.last)-10} 项见测试日志")
        if self.before_failure:
            lines.append("\n修改前后失败的测试文件和诊断相同。")
        return "\n".join(lines)
