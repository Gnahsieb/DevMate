"""Extract unchecked Markdown task items without changing their text."""


def fence_marker(line):
    i = 0
    while i < 3 and i < len(line) and line[i] == " ":
        i += 1
    if i == len(line) or line[i] not in "`~":
        return None
    ch, j = line[i], i + 1
    while j < len(line) and line[j] == ch:
        j += 1
    return (ch, j - i, line[j:]) if j - i >= 3 else None


def _task(line):
    n, i = len(line), 0
    while i < 3 and i < n and line[i] == " ":
        i += 1
    if i >= n or line[i] == " ":
        return None
    c = line[i]
    if c in "-*+":
        i += 1
    elif "0" <= c <= "9":
        while i < n and "0" <= line[i] <= "9":
            i += 1
        if i >= n or line[i] not in ".)":
            return None
        i += 1
    else:
        return None
    if i >= n or line[i] not in " \t":
        return None
    while i < n and line[i] in " \t":
        i += 1
    if not line.startswith("[ ]", i):
        return None
    i += 3
    if i < n and line[i] not in " \t":
        return None
    body = line[i:].strip()
    return body or None


def task_lines(lines):
    fence = None
    for index, line in enumerate(lines):
        f = fence_marker(line)
        if fence is not None:
            if f and f[0] == fence[0] and f[1] >= fence[1] and not f[2].strip():
                fence = None
            continue
        if f:
            fence = f
            continue
        body = _task(line)
        if body is not None and len(body) <= 600:
            yield index, body


def extract_steps(text: str) -> list[str]:
    out, seen = [], set()
    for _, body in task_lines(text.splitlines()):
        if body not in seen:
            seen.add(body)
            out.append(body)
            if len(out) == 80:
                break
    return out


def with_progress(text, steps, done):
    if not done:
        return text
    checked = {steps[i] for i in done}
    lines = text.splitlines(keepends=True)
    for index, body in task_lines(lines):
        if body in checked:
            lines[index] = lines[index].replace("[ ]", "[x]", 1)
    return "".join(lines)


def narrative(text, steps):
    """Hide only lines already represented by a checkbox. Keep the raw reply intact."""
    if not steps:
        return text
    lines = text.splitlines()
    tracked = set(steps)
    omit = {i for i, body in task_lines(lines) if body in tracked}
    remainder = [line for i, line in enumerate(lines) if i not in omit]
    if all(not line.strip() or line.lstrip().startswith("#") for line in remainder):
        return ""
    return "\n".join(remainder).strip()
