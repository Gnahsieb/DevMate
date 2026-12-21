"""本地纯文本读取模块，支持 .txt、.md 和 .docx 文件。"""

import io
import re
import stat
import zipfile
import zlib
from pathlib import Path
from xml.etree import ElementTree as ET

__all__ = ["read_brief"]

MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_XML_BYTES = 5 * 1024 * 1024
MAX_OUTPUT_CHARS = 60_000

_ALLOWED_SUFFIXES = {".txt", ".md", ".docx"}
_DOCX_XML_PATH = "word/document.xml"
_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_W = f"{{{_W_NS}}}"
_FORBIDDEN_XML = "DOCX 禁止 DTD、实体和外部内容"

# 除制表符、换行、回车外的 C0/C1 控制字符。
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


def read_brief(path: str | Path) -> str:
    """读取常规文件 .txt、.md 或 .docx 的纯文本内容。"""
    file_path = Path(path)
    suffix = file_path.suffix.lower()
    if suffix not in _ALLOWED_SUFFIXES:
        raise ValueError("不支持的文件后缀，仅支持 .txt、.md、.docx")

    try:
        file_stat = file_path.lstat()
    except OSError:
        raise ValueError("文件不存在或无法读取") from None
    if (not stat.S_ISREG(file_stat.st_mode) or file_stat.st_nlink != 1
            or getattr(file_stat, "st_file_attributes", 0) & 0x400):
        raise ValueError("不是常规文件")
    if file_stat.st_size > MAX_FILE_BYTES:
        raise ValueError("文件超过 8 MiB 上限")

    data = _read_file(file_path)
    if suffix == ".docx":
        return _read_docx(data)
    return _read_plain_text(data)


def _read_file(path: Path) -> bytes:
    try:
        with path.open("rb") as stream:
            data = stream.read(MAX_FILE_BYTES + 1)
    except OSError:
        raise ValueError("文件读取失败") from None
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("文件超过 8 MiB 上限")
    return data


def _read_plain_text(data: bytes) -> str:
    if data.startswith(b"\xef\xbb\xbf"):
        return _finish(_decode(data, "utf-8-sig"))
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return _finish(_decode(data, "utf-16"))

    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        try:
            text = data.decode("gb18030")
        except UnicodeDecodeError:
            raise ValueError("文本编码无效或文件破损") from None
    return _finish(text)


def _decode(data: bytes, encoding: str) -> str:
    try:
        return data.decode(encoding)
    except UnicodeDecodeError:
        raise ValueError("文本编码无效或文件破损") from None


def _finish(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if _CONTROL_RE.search(text):
        raise ValueError("文档包含二进制控制字符")
    if text == "":
        raise ValueError("文档为空")
    text = text.strip()
    if text == "":
        raise ValueError("文档仅含空白")
    if len(text) > MAX_OUTPUT_CHARS:
        raise ValueError("输出超过 60000 字上限")
    return text


def _read_docx(data: bytes) -> str:
    xml_data = _read_document_xml(data)
    root = _parse_document_xml(xml_data)
    if root.tag != _W + "document":
        raise ValueError("DOCX 文档结构无效")

    body = root.find(_W + "body")
    if body is None:
        raise ValueError("DOCX 文档结构无效")

    paragraphs = list(_iter_paragraphs(body))
    return _finish("\n".join(paragraphs))


def _read_document_xml(data: bytes) -> bytes:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            try:
                info = archive.getinfo(_DOCX_XML_PATH)
            except KeyError:
                raise ValueError("DOCX 缺少 word/document.xml") from None
            if info.is_dir():
                raise ValueError("DOCX 缺少 word/document.xml")
            if info.file_size > MAX_XML_BYTES:
                raise ValueError("document.xml 解压后超过 5 MiB 上限")

            with archive.open(info, "r") as member:
                xml_data = member.read(MAX_XML_BYTES + 1)
    except zipfile.BadZipFile:
        raise ValueError("DOCX 文档破损") from None
    except (RuntimeError, EOFError, zlib.error, NotImplementedError):
        raise ValueError("DOCX 文档破损或不支持其格式") from None

    if len(xml_data) > MAX_XML_BYTES:
        raise ValueError("document.xml 解压后超过 5 MiB 上限")
    return xml_data


def _parse_document_xml(xml_data: bytes) -> ET.Element:
    class DocumentTree(ET.TreeBuilder):
        def doctype(self, name, pubid, system):
            raise ValueError(_FORBIDDEN_XML)

    try:
        return ET.fromstring(xml_data, parser=ET.XMLParser(target=DocumentTree()))
    except (ET.ParseError, LookupError):
        raise ValueError("DOCX XML 破损") from None


def _iter_paragraphs(body: ET.Element):
    """按文档顺序遍历正文和表格中的段落。"""
    stack = list(reversed(list(body)))
    while stack:
        element = stack.pop()
        if element.tag == _W + "p":
            yield _paragraph_text(element)
        else:
            stack.extend(reversed(list(element)))


def _paragraph_text(paragraph: ET.Element) -> str:
    parts = []
    for element in paragraph.iter():
        if element.tag == _W + "t":
            if element.text:
                parts.append(element.text)
        elif element.tag == _W + "tab":
            parts.append("\t")
        elif element.tag in (_W + "br", _W + "cr"):
            parts.append("\n")
    return "".join(parts)
