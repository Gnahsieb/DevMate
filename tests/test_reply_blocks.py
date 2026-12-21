"""Model replies are untrusted text. No network, Office install or real user profile needed."""
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from answer_steps import extract_steps
from reply_blocks import for_display, parse_reply, safe_filename, table_rows
from reply_files import bundle, file_bytes, save_bytes


def document(text, name, lang="markdown"):
    return dict(filename=name, language=lang, value=text)


class BlockTests(unittest.TestCase):
    def test_interleaved_prose_code_steps_and_tables(self):
        text = ('## 清单\n- [ ] A\n\n```python filename="入库.py"\r\n'
                '\tprint("<img>")  \r\n- [ ] 这是代码\r\n```\r\n'
                '> 注意 <img src="bad">\n\n|物料|状态|\n|---|---|\n|货品|已验证|\n'
                '- [ ] B\n最后一步')
        parsed = parse_reply(text, extract_steps(text))
        self.assertEqual([p["kind"] for p in parsed["parts"]],
                         ["text", "step", "code", "quote", "table", "step", "text"])
        self.assertEqual(parsed["parts"][5]["step"], 1)
        self.assertNotIn("<img", parsed["parts"][3]["html"])
        self.assertEqual(parsed["files"][0]["filename"], "入库.py")
        self.assertEqual(file_bytes(parsed["files"][0]), '\tprint("<img>")  \r\n- [ ] 这是代码\r\n'.encode())

    def test_tilde_and_nested_fences(self):
        src = "````markdown file=说明.md\n```sh\n  echo test\n```\n````\n~~~c#\n// ok\n~~~~\n"
        body = parse_reply(src)
        self.assertEqual(body["count"], 2)
        self.assertEqual(body["files"][0]["value"], "```sh\n  echo test\n```\n")
        self.assertEqual(body["files"][1]["filename"], "代码-2.cs")

    def test_filename_forms_and_code_path_suggestions(self):
        cases = [
            ('```js filename="src/Hello world.js"', "Hello world.js"),
            ('```File: util.go', "util.go"),
            ('```text title="文件名.txt"', "文件名.txt"),
            ('```python test.py', "test.py"),
            ('```java:Demo.java', "Demo.java"),
            ('**文件：`a/b.py`**\n\n```python', "b.py"),
            ('```Dockerfile', "Dockerfile"),
            ('```', "代码.txt"),
        ]
        for prefix, expected in cases:
            with self.subTest(prefix=prefix):
                info = parse_reply(prefix + '\nfoo\n```')["files"][0]
                self.assertEqual(info["filename"], expected)

    def test_unsafe_name_cannot_choose_a_directory(self):
        for suggestion in (r"X:\user\..\xyz.py", "../../xyz.py", r"\\server\share\xyz.py"):
            self.assertEqual(safe_filename(suggestion, "默认.txt"), "xyz.py")
        for name in ("a.lnk", "bad.exe", "invisible\u202e.exe", "x.dll", "test.url", "a.exe   ."):
            self.assertTrue(safe_filename(name, "默认.txt").endswith(".txt"))
        self.assertEqual(safe_filename("CON.txt", "默认.txt"), "_CON.txt")
        self.assertNotIn(":", safe_filename("x:abcd.py", "代码.py"))
        self.assertEqual(safe_filename("src/.gitignore", "默认.txt"), ".gitignore")
        with self.assertRaises(ValueError):
            bundle([document("x", "../a.txt")])

    def test_streaming_and_unclosed_fences_are_not_exports(self):
        code = "```js filename=ok.js\nok()\n```\n```python filename=a.py\nprint(3)"
        self.assertFalse(parse_reply(code, streaming=True)["files"])
        parsed = parse_reply(code)
        self.assertEqual(len(parsed["files"]), 1)
        self.assertFalse(parsed["parts"][-1]["closed"])
        self.assertEqual(parsed["parts"][-1]["value"], "print(3)")

    def test_fallback_when_model_omits_file_metadata(self):
        output = parse_reply("## 概要\n规则", prompt="整理成一个 Word 文件")
        self.assertEqual(output["parts"][-1]["kind"], "download")
        self.assertEqual(output["files"][0]["filename"], "回复.docx")
        text = '```python\nprint("1")\n```'
        self.assertEqual(parse_reply(text, prompt="生成 脚本.py")["files"][0]["filename"], "脚本.py")
        self.assertFalse(parse_reply("普通说明", prompt="介绍 Word 怎么用")["files"])
        self.assertFalse(parse_reply("[文件](sandbox:/demo.pdf)", prompt="生成 PDF 文件")["files"])
        self.assertNotIn("files", for_display(output))

    def test_table_parsing(self):
        header = ["| 名称 | 描述 |", "|:---|---:|", r"| a\|b | 说明 |", "| foo |", "结论"]
        self.assertEqual(table_rows(header), [["名称", "描述"], ["a|b", "说明"], ["foo", ""]])
        self.assertEqual(table_rows(["foo | bar", "注意 | 继续"]), [])

    def test_web_links_do_not_allow_local_file_or_embedded_html(self):
        text = ("[文档](https://example.org/help?k=1&n=2) [本机](file:///x.txt) "
                "![图片](https://example.org/a.png) <a href='x'>x</a> `[链接](https://example.org)`")
        view = parse_reply(text)["parts"][0]["html"]
        self.assertEqual(view.count("<a href="), 1)
        self.assertIn("help?k=1&amp;n=2", view)
        self.assertIn("&lt;a href=", view)

    def test_duplicate_names_in_zip_and_distinct_bytes(self):
        data = "```js file=a/test.js\n1\n```\n```js file=b/TEST.js\n2\n```"
        files = parse_reply(data)["files"]
        with ZipFile(BytesIO(bundle(files))) as archive:
            self.assertEqual(archive.namelist(), ["test.js", "TEST-2.js"])
            self.assertEqual(archive.read("test.js"), b"1\n")
            self.assertEqual(archive.read("TEST-2.js"), b"2\n")


class DownloadTests(unittest.TestCase):
    def _xml(self, file, path):
        with ZipFile(BytesIO(file_bytes(file))) as z:
            self.assertIsNone(z.testzip())
            for child in z.namelist():
                ET.fromstring(z.read(child))
                self.assertNotIn(b'TargetMode="External"', z.read(child))
            return ET.fromstring(z.read(path))

    def test_word_has_real_paragraphs_and_table(self):
        src = "# 记录\n\n原文 <abc> & **文本**\n\n|条码|状态|\n|---|---|\n|123|在库|\n"
        xml = self._xml(document(src, "日志.docx"), "word/document.xml")
        self.assertIn("原文 <abc> & 文本", "".join(xml.itertext()))
        self.assertEqual(len(xml.findall(".//{*}tr")), 2)

    def test_excel_is_data_not_formulas(self):
        sheet = self._xml(document('条码\t数量\t描述\n0005\t3\t=1+2\n', "记录.xlsx", "tsv"),
                          "xl/worksheets/sheet1.xml")
        self.assertFalse(sheet.findall(".//{*}f"))
        self.assertEqual([c.text for c in sheet.findall(".//{*}v")], ["3"])
        self.assertIn("0005", "".join(sheet.itertext()))
        self.assertIn("=1+2", "".join(sheet.itertext()))

    def test_source_saving_is_atomic_and_cleans_partial_temp(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "源代码.ts"
            save_bytes(file, b"original")
            with patch.object(Path, "replace", side_effect=OSError("locked")), self.assertRaises(OSError):
                save_bytes(file, b"new")
            self.assertEqual(file.read_bytes(), b"original")
            self.assertEqual(list(file.parent.iterdir()), [file])
