from __future__ import annotations

import re
import unittest
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QML_DIR = ROOT / "qml"

REPLACED_ICONS = ("yanxu-whale.png", "yanxu.svg", "StudioIcon")
URL_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]+:")
SOURCE_ATTRIBUTE = re.compile(
    r"""(?<![\w.])(?:source|iconSource)\s*:\s*(?:Qt\.resolvedUrl\(\s*)?(?P<quote>['"])(?P<path>.*?)(?P=quote)"""
)


@dataclass(frozen=True)
class SourceRef:
    qml_file: Path
    line: int
    literal: str
    resolved: Path


def _relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def _code_lines(text: str):
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line.lstrip().startswith("//"):
            yield line_number, line


def _read_qml(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def _is_url(value: str) -> bool:
    return value.startswith("//") or bool(URL_SCHEME.match(value))


def _is_local_png_or_svg(value: str) -> bool:
    return not _is_url(value) and Path(value).suffix.lower() in {".png", ".svg"}


def _source_refs(path: Path) -> list[SourceRef]:
    refs: list[SourceRef] = []
    for line_number, line in _code_lines(_read_qml(path)):
        for match in SOURCE_ATTRIBUTE.finditer(line):
            trailing = line[match.end():].lstrip()
            if trailing and not trailing.startswith((";", "}", "//", "/*", ")")):
                continue  # Dynamic expression, not a static literal path.
            literal = match.group("path")
            if _is_local_png_or_svg(literal):
                resolved = (path.parent / literal).resolve()
                refs.append(SourceRef(path, line_number, literal, resolved))
    return refs


class TestUiAssets(unittest.TestCase):
    def _qml_files(self) -> list[Path]:
        self.assertTrue(QML_DIR.is_dir(), f"Missing QML directory: {QML_DIR}")
        files = sorted(path for path in QML_DIR.rglob("*.qml") if path.is_file())
        self.assertTrue(files, f"No .qml files found under: {QML_DIR}")
        return files

    def test_no_alternate_icon_references(self) -> None:
        failures = []
        for path in self._qml_files():
            for line_number, line in _code_lines(_read_qml(path)):
                for legacy in REPLACED_ICONS:
                    if legacy in line:
                        failures.append(
                            f"{_relative(path)}:{line_number}: alternate icon reference "
                            f"{legacy!r}: {line.strip()}"
                        )
        self.assertFalse(
            failures,
            "Alternate icon references found in QML:\n" + "\n".join(failures),
        )

    def test_local_png_and_svg_sources_exist(self) -> None:
        failures = []
        for path in self._qml_files():
            for ref in _source_refs(path):
                where = f"{_relative(ref.qml_file)}:{ref.line}"
                if not ref.resolved.is_relative_to(ROOT):
                    failures.append(
                        f"{where}: source path escapes project root: "
                        f"{ref.literal!r} -> {ref.resolved}"
                    )
                elif not ref.resolved.is_file():
                    failures.append(
                        f"{where}: missing asset referenced by source "
                        f"{ref.literal!r} (resolved to {ref.resolved})"
                    )
        self.assertFalse(
            failures,
            "Invalid local PNG/SVG source references:\n" + "\n".join(failures),
        )

    def test_project_manager_icon_png_is_used_by_source(self) -> None:
        icon = (ROOT / "project-manager-icon.png").resolve()
        self.assertTrue(icon.is_file(), f"Missing required project icon: {icon}")
        locations = [
            f"{_relative(ref.qml_file)}:{ref.line}"
            for path in self._qml_files()
            for ref in _source_refs(path)
            if ref.resolved == icon
        ]
        self.assertTrue(
            locations,
            f"No static QML source uses project-root icon: {icon}",
        )

    def test_workbench_brand_and_minimal_home(self) -> None:
        studio = QML_DIR / "Studio.qml"
        sources = {ref.resolved for ref in _source_refs(studio)}
        self.assertIn((ROOT / "project-manager-icon.png").resolve(), sources)
        self.assertFalse(any(src.name.startswith("whale-") for src in sources))
        code = _read_qml(studio)
        self.assertIn("TaskComposer {", code)
        self.assertNotIn("常用工具", code)
        self.assertNotIn("任务示例", code)
        self.assertTrue((QML_DIR / "TaskComposer.qml").is_file())

    def test_agent_actions_are_in_composer_and_send_has_no_confirmation(self) -> None:
        studio = _read_qml(QML_DIR / "Studio.qml")
        composer = _read_qml(QML_DIR / "TaskComposer.qml")
        view = _read_qml(QML_DIR / "ConversationView.qml")
        self.assertNotIn("confirmModelSend", studio)
        self.assertNotIn("agentDialog.prepare", studio)
        self.assertIn("agent.runTask(", studio)
        for name in ("composerPlusMenu", "accessButton", "accessFull", "accessWorkspace", "accessRead",
                     "settingsFromPlus", "addFolder", "addFiles", "queueFollowUp"):
            self.assertIn('objectName: "' + name + '"', composer)
        self.assertIn("RunTrace {", view)
        self.assertIn("inlineReview", view)
        self.assertIn("undoInChat", view)

    def test_project_manager_ico_exists(self) -> None:
        ico = ROOT / "project-manager.ico"
        self.assertTrue(ico.is_file(), f"Missing required project icon file: {ico}")


if __name__ == "__main__":
    unittest.main()
