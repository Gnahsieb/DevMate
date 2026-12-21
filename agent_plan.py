"""Model-authored acceptance criteria backed by this turn's local observations."""
from __future__ import annotations

from agent_workspace import AgentError, safe_text


def _text(raw, root, limit=150):
    if not isinstance(raw, str) or not raw.strip() or len(raw.strip()) > limit:
        raise AgentError(f"每项请填写 1 到 {limit} 字的简短说明")
    return safe_text(raw.strip(), root)


class GoalBoard:
    """The model chooses goals and actions. Only the worker can issue evidence IDs."""

    def __init__(self, root, publish=None):
        self.root, self.publish = root, publish
        self.steps, self.criteria = [], []
        self.goal = ""
        self.revision = self.serial = self.updates = 0
        self.facts = {}
        self.reviewed = set()
        self.required = set()
        self.preserve_tests = True
        self.run_tests = True

    def show(self):
        if self.publish:
            self.publish(self.rows())

    def rows(self):
        return [dict(id=i, title=c["title"], state=c["state"], evidence=c.get("evidence", ""))
                for i, c in self.items()]

    def items(self):
        return [(f"A{i}", c) for i, c in enumerate(self.criteria, 1)]

    def plan(self, req):
        steps, criteria = req.get("steps"), req.get("criteria", [])
        if not isinstance(steps, list) or not 1 <= len(steps) <= 10:
            raise AgentError("plan.steps 需要 1 至 10 个可执行步骤")
        steps = [_text(s, self.root) for s in steps]
        if not isinstance(criteria, list) or len(criteria) > 12 or not (self.criteria or criteria):
            raise AgentError("plan.criteria 需要 1 至 12 条可验证的需求")
        goal = _text(req["goal"], self.root, 320) if "goal" in req else self.goal
        additions = []
        seen = {c["title"] for c in self.criteria}
        for criterion in criteria:
            if isinstance(criterion, str):
                criterion = dict(title=criterion)
            if not isinstance(criterion, dict):
                raise AgentError("验收条件应为文本或含 title 的对象")
            title = _text(criterion.get("title"), self.root)
            requires = criterion.get("requires", "any")
            if requires not in ("source", "test", "build", "check", "manual", "any"):
                raise AgentError("requires 只能是 source、test、build、check、manual 或 any")
            if title not in seen:
                additions.append(dict(title=title, requires=requires, state="pending"))
                seen.add(title)
        if len(seen) > 12 or (self.steps == steps and not additions) or self.updates >= 5:
            raise AgentError("计划重复或过长，请执行已有计划，不能删除原来的验收条件")
        keep = req.get("preserveTests", self.preserve_tests)
        run = req.get("runTests", self.run_tests)
        if type(keep) is not bool or type(run) is not bool:
            raise AgentError("preserveTests 和 runTests 应为布尔值")
        if self.steps and ((self.preserve_tests and not keep) or (not self.run_tests and run)):
            raise AgentError("调整计划不能放宽原有的测试约束")
        self.goal = self.goal or goal
        self.steps = steps
        self.criteria.extend(additions)
        self.updates += 1
        self.preserve_tests, self.run_tests = keep, run
        self.show()

    def focus(self, key):
        if key is None:
            return
        if not isinstance(key, str) or key not in dict(self.items()):
            raise AgentError("focus 请填当前计划中的验收项编号，如 A1")
        for name, item in self.items():
            if item["state"] == "active":
                item["state"] = "pending"
            if name == key:
                item.update(state="active", evidence="")
        self.show()

    def changed(self, revision, paths):
        self.revision = revision
        self.required = set(paths)
        self.facts.clear()
        self.reviewed.clear()
        for item in self.criteria:
            if item["state"] != "active":
                item.update(state="pending", evidence="")
        self.show()

    def observe(self, kind, label, *, passed=True, paths=()):
        self.serial += 1
        ident = f"E{self.serial}"
        self.facts[ident] = dict(kind=kind, label=safe_text(label, self.root)[:420],
                                 passed=passed, revision=self.revision)
        if passed and kind in ("read", "diff", "assert"):
            self.reviewed.update(paths)
        return ident

    def missing_review(self):
        return sorted(self.required - self.reviewed)

    def context(self):
        return dict(steps=self.steps, goal=self.goal, criteria=[dict(id=i, **c) for i, c in self.items()],
                    revision=self.revision, evidence=self.facts, reviewNeeded=self.missing_review(),
                    preserveTests=self.preserve_tests, runTests=self.run_tests)

    def assess(self, checks, *, complete=False):
        """Validate all claims before publishing any. A model cannot certify its own edits."""
        goals = dict(self.items())
        if not isinstance(checks, list) or not checks or len(checks) > len(goals):
            raise AgentError("请用 checks 逐条核对 plan.criteria，填写 id、state 和当前 evidence 编号")
        updates = {}
        for row in checks:
            if not isinstance(row, dict) or not isinstance(row.get("id"), str):
                raise AgentError("每个 checks 项需要验收项编号 id")
            key, state = row["id"], row.get("state")
            if key not in goals or key in updates or state not in ("passed", "failed", "unverified"):
                raise AgentError("验收项编号不存在、重复或状态不正确")
            refs = row.get("evidence", [])
            if isinstance(refs, str):
                refs = [refs]
            if not isinstance(refs, list) or len(refs) > 12 or not all(
                    isinstance(i, str) and i in self.facts for i in refs):
                raise AgentError(key + " 引用了不存在或修改前的证据，请重新核对当前版本")
            facts = [self.facts[i] for i in dict.fromkeys(refs)]
            if state == "passed":
                if not facts or not all(f["passed"] for f in facts):
                    raise AgentError(key + " 缺少通过的本机证据，请按验收项验证")
                kinds = {f["kind"] for f in facts}
                accepted = {"source": {"read", "diff", "assert"}, "test": {"test"},
                            "build": {"build"}, "check": {"check", "test", "build"},
                            "manual": set(), "any": {"read", "diff", "test", "build", "check", "assert"}}
                if not kinds & accepted[goals[key]["requires"]]:
                    raise AgentError(key + " 需要对应类型的验证，无法验证时请标记 unverified")
            detail = " · ".join(f["label"] for f in facts)
            if row.get("note"):
                detail = _text(row["note"], self.root, 200) + ("\n" + detail if detail else "")
            updates[key] = dict(state=state, evidence=detail[:750])
        if complete:
            if set(updates) != set(goals) or any(c["state"] != "passed" for c in updates.values()):
                raise AgentError("仍有验收项未通过，请继续执行，或用 status=blocked 说明实际阻碍")
            if self.missing_review():
                raise AgentError("还没有复查全部改动，请使用 diff 或重新读取 " + "、".join(self.missing_review()))
        for key, value in updates.items():
            goals[key].update(value)
        self.show()

    def incomplete(self, *, invalidate=False):
        for item in self.criteria:
            if invalidate or item["state"] in ("pending", "active"):
                item.update(state="unverified", evidence="")
        self.show()
