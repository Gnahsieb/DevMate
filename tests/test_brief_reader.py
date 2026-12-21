"""brief_reader 的单元测试，仅使用临时虚构文本和自造极小 DOCX。"""

import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from brief_reader import read_brief

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _p(text: str) -> str:
    return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"


def _table(rows) -> str:
    body = "".join(
        "<w:tr>"
        + "".join(f"<w:tc>{_p(cell)}</w:tc>" for cell in row)
        + "</w:tr>"
        for row in rows
    )
    return f"<w:tbl>{body}</w:tbl>"


def _document_xml(body: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{W_NS}"><w:body>{body}</w:body></w:document>'
    )


class BriefReaderTests(unittest.TestCase):
    def setUp(self):
        self._temp = TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.root = Path(self._temp.name)
        self._counter = 0

    def _new_path(self, suffix: str) -> Path:
        self._counter += 1
        return self.root / f"sample_{self._counter}{suffix}"

    def _write_bytes(self, suffix: str, data: bytes) -> Path:
        path = self._new_path(suffix)
        path.write_bytes(data)
        return path

    def _write_docx(self, body: str = "", *, xml: str | None = None,
                    extra_members: dict[str, str] | None = None) -> Path:
        path = self._new_path(".docx")
        document = _document_xml(body) if xml is None else xml
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("word/document.xml", document)
            for name, content in (extra_members or {}).items():
                archive.writestr(name, content)
        return path

    def test_txt_utf8_bom_crlf_and_trim(self):
        data = "\ufeff  虚构甲\r\n虚构乙\r虚构丙  \r\n".encode("utf-8")
        path = self._write_bytes(".TXT", data)
        self.assertEqual(read_brief(str(path)), "虚构甲\n虚构乙\n虚构丙")

    def test_md_utf16_bom_little_and_big_endian(self):
        text = "虚构甲\r\n虚构乙"
        cases = [
            (".md", b"\xff\xfe" + text.encode("utf-16-le")),
            (".Md", b"\xfe\xff" + text.encode("utf-16-be")),
        ]
        for suffix, data in cases:
            with self.subTest(data=data[:2]):
                path = self._write_bytes(suffix, data)
                self.assertEqual(read_brief(path), "虚构甲\n虚构乙")

    def test_md_gb18030_without_bom(self):
        data = "虚构甲\r\n虚构乙".encode("gb18030")
        path = self._write_bytes(".md", data)
        self.assertEqual(read_brief(path), "虚构甲\n虚构乙")

    def test_docx_paragraphs_and_table_in_document_order(self):
        body = (
            _p("  前段虚构")
            + _table([["甲一", "乙一"], ["甲二", "乙二"]])
            + _p("后段虚构  ")
        )
        path = self._write_docx(body)
        self.assertEqual(
            read_brief(path),
            "前段虚构\n甲一\n乙一\n甲二\n乙二\n后段虚构",
        )

    def test_docx_runs_tabs_and_line_breaks(self):
        body = (
            "<w:p>"
            "<w:r><w:t>虚构</w:t></w:r>"
            "<w:r><w:t>文本</w:t><w:tab/><w:t>缩进</w:t></w:r>"
            "<w:r><w:br/><w:t>下一行</w:t><w:cr/><w:t>再下一行</w:t></w:r>"
            "</w:p>"
            + _p("结尾")
        )
        path = self._write_docx(body)
        self.assertEqual(
            read_brief(path),
            "虚构文本\t缩进\n下一行\n再下一行\n结尾",
        )

    def test_docx_only_reads_document_xml(self):
        extra = {
            "word/header1.xml": _document_xml(_p("页眉虚构")),
            "word/document2.xml": _document_xml(_p("另一正文虚构")),
        }
        path = self._write_docx(_p("正文虚构"), extra_members=extra)
        self.assertEqual(read_brief(path), "正文虚构")

    def test_invalid_suffix_missing_and_non_regular_files(self):
        bad_suffix = self._write_bytes(".pdf", b"fictional")
        missing = self.root / "missing.txt"
        directory = self.root / "folder.txt"
        directory.mkdir()
        for path in (bad_suffix, missing, directory):
            with self.subTest(path=path.name):
                with self.assertRaises(ValueError):
                    read_brief(path)

    def test_empty_bom_only_and_whitespace_documents_rejected(self):
        cases = [
            (".txt", b""),
            (".md", b"\xef\xbb\xbf"),
            (".txt", b" \t\r\n"),
            (".md", "\u3000\u00a0".encode("utf-8")),
        ]
        for suffix, data in cases:
            with self.subTest(data=data):
                path = self._write_bytes(suffix, data)
                with self.assertRaises(ValueError):
                    read_brief(path)

        for body in ("", _p("   ")):
            with self.subTest(docx_body=body):
                path = self._write_docx(body)
                with self.assertRaises(ValueError):
                    read_brief(path)

    def test_binary_control_characters_rejected(self):
        for control in (b"\x00", b"\x07", b"\x0b", b"\x1b", "\u0085".encode("utf-8")):
            with self.subTest(control=control):
                data = "虚构".encode("utf-8") + control + "文本".encode("utf-8")
                path = self._write_bytes(".txt", data)
                with self.assertRaises(ValueError):
                    read_brief(path)

    def test_invalid_text_encoding_rejected(self):
        cases = [b"\xff\xff\xff", b"\xef\xbb\xbf\xff", b"\xff\xfe\x41"]
        for data in cases:
            with self.subTest(data=data):
                path = self._write_bytes(".txt", data)
                with self.assertRaises(ValueError):
                    read_brief(path)

    def test_broken_docx_rejected(self):
        path = self._write_bytes(".docx", b"this is not a zip file")
        with self.assertRaises(ValueError):
            read_brief(path)

    def test_docx_missing_document_xml_rejected(self):
        path = self._new_path(".docx")
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("word/header1.xml", _document_xml(_p("页眉虚构")))
        with self.assertRaises(ValueError):
            read_brief(path)

    def test_docx_malformed_xml_or_structure_rejected(self):
        malformed = (
            '<?xml version="1.0"?>'
            f'<w:document xmlns:w="{W_NS}"><w:body>'
        )
        no_body = f'<w:document xmlns:w="{W_NS}"/>'
        for xml in (malformed, no_body):
            with self.subTest(xml=xml):
                path = self._write_docx(xml=xml)
                with self.assertRaises(ValueError):
                    read_brief(path)

    def test_docx_dtd_and_entity_rejected(self):
        cases = [
            '<!DOCTYPE w:document [<!ENTITY xxe "虚构实体">]>',
            '<!DOCTYPE w:document [<!ENTITY xxe SYSTEM "fictional-external.txt">]>',
        ]
        for doctype in cases:
            xml = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                + doctype
                + f'<w:document xmlns:w="{W_NS}"><w:body>'
                + _p("&xxe;")
                + "</w:body></w:document>"
            )
            with self.subTest(doctype=doctype):
                path = self._write_docx(xml=xml)
                with self.assertRaises(ValueError) as caught:
                    read_brief(path)
                self.assertIn("DTD", str(caught.exception))

    def test_file_size_limit(self):
        limit = 8 * 1024 * 1024
        within = self._write_bytes(".txt", b" " * (limit - 3) + b"abc")
        self.assertEqual(read_brief(within), "abc")

        over = self._write_bytes(".TXT", b" " * (limit + 1))
        with self.assertRaises(ValueError):
            read_brief(over)

    def test_docx_xml_size_limit(self):
        limit = 5 * 1024 * 1024
        body = "<!--" + " " * (limit + 1) + "-->" + _p("虚构小字")
        path = self._write_docx(body)
        with self.assertRaises(ValueError):
            read_brief(path)

    def test_output_character_limit(self):
        limit = 60_000
        exact_text = "虚" * limit
        exact = self._write_bytes(".txt", exact_text.encode("utf-8"))
        self.assertEqual(read_brief(exact), exact_text)

        over = self._write_bytes(".md", ("虚" * (limit + 1)).encode("utf-8"))
        with self.assertRaises(ValueError):
            read_brief(over)


if __name__ == "__main__":
    unittest.main()
