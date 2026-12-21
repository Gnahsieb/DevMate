"""Create downloads from a reply without reading model paths or executing any content."""
import csv
from contextlib import suppress
from io import BytesIO, StringIO
from pathlib import Path
import re
import uuid
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from answer_steps import fence_marker
from conversation import display_html, inline
from reply_blocks import safe_filename, table_rows

OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
REL = "http://schemas.openxmlformats.org/package/2006/relationships"


def _clean(text):
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", text)


def _archive(entries):
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as zip_file:
        for name, data in entries:
            zip_file.writestr(name, data)
    return buffer.getvalue()


def _relationships(links):
    rows = "".join(f'<Relationship Id="rId{i}" Type="{OFFICE}/{kind}" Target="{path}"/>'
                   for i, (path, kind) in enumerate(links, 1))
    return XML + f'<Relationships xmlns="{REL}">{rows}</Relationships>'


def _office(parts):
    """Package the minimal set of OOXML parts. No formulas, macros or external relationships."""
    overrides = "".join(f'<Override PartName="/{path}" ContentType="application/vnd.openxmlformats-officedocument.{part}+xml"/>'
                        for path, part, _ in parts if part)
    types = XML + ('<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>' + overrides + '</Types>')
    return _archive([("[Content_Types].xml", types),
                     ("_rels/.rels", _relationships([(parts[0][0], "officeDocument")]))]
                    + [(path, contents) for path, _, contents in parts])


def _word_line(line, header=False, code=False):
    heading = None if code else re.match(r"^(#{1,6})\s+(.+)", line)
    if heading:
        line = heading[2]
    if not code:
        line = re.sub(r"^[-*+]\s+", "•  ", line)
    size = max(24, 40 - len(heading[1]) * 4) if heading else 21
    color = "162238" if heading or header else "28354A"
    runs = []
    chunks = [line] if code else re.split(r"(\*\*[^*]+\*\*|`[^`]+`)", line)
    for i, chunk in enumerate(chunks):
        bold = header or heading or i % 2 and chunk.startswith("**")
        mono = code or i % 2 and chunk.startswith("`")
        if i % 2:
            chunk = chunk[1:-1] if mono else chunk[2:-2]
        font = "Consolas" if mono else "Calibri"
        props = (f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:eastAsia="Microsoft YaHei"/>'
                 f'<w:color w:val="{color}"/><w:sz w:val="{size}"/>' + ("<w:b/>" if bold else ""))
        value = escape(chunk).replace("\t", '</w:t><w:tab/><w:t xml:space="preserve">')
        runs.append(f'<w:r><w:rPr>{props}</w:rPr><w:t xml:space="preserve">{value}</w:t></w:r>')
    after = 0 if code else 110
    return f'<w:p><w:pPr><w:spacing w:after="{after}"/></w:pPr>' + "".join(runs) + "</w:p>"


def _document(text):
    lines = _clean(text).splitlines()
    pos, fence = 0, None
    while pos < len(lines):
        line = lines[pos]
        mark = fence_marker(line)
        if mark and not fence:
            fence = mark
        elif fence and mark and mark[0] == fence[0] and mark[1] >= fence[1] and not mark[2].strip():
            fence = None
        elif fence:
            yield "code", line
        elif rows := table_rows(lines, pos):
            yield "table", rows
            pos += len(rows)
        else:
            yield "text", line
        pos += 1


def _docx(text):
    body = []
    for kind, content in _document(text):
        if kind != "table":
            body.append(_word_line(content, code=kind == "code"))
            continue
        cols = len(content[0])
        width = 9600 // cols
        body.append('<w:tbl><w:tblPr><w:tblW w:w="5000" w:type="pct"/></w:tblPr><w:tblGrid>'
                    + f'<w:gridCol w:w="{width}"/>' * cols + '</w:tblGrid>')
        for i, row in enumerate(content):
            fill = "DBE6F2" if not i else "F3F6F9" if i % 2 else "FFFFFF"
            body.append("<w:tr>")
            for cell in row:
                body.append(f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/><w:shd w:fill="{fill}"/>'
                            '</w:tcPr>' + _word_line(cell, header=i == 0) + '</w:tc>')
            body.append("</w:tr>")
        body.append("</w:tbl><w:p/>")
    document = XML + ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                      '<w:body>' + "".join(body) + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
                      '<w:pgMar w:top="1200" w:right="1150" w:bottom="1200" w:left="1150" '
                      'w:header="650" w:footer="650" w:gutter="0"/></w:sectPr></w:body></w:document>')
    return _office([("word/document.xml", "wordprocessingml.document.main", document)])


def _column(n):
    letters = ""
    while n:
        n, remainder = divmod(n - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


def _xlsx(text, language):
    source = _clean(text).strip("\r\n")
    lines = source.splitlines()
    rows = table_rows(lines)
    if not rows:
        if language not in {"tsv", "csv"} and any("|" in line for line in lines):
            rows = next((value for kind, value in _document(source) if kind == "table"), [])
        if not rows:
            delimiter = "\t" if "\t" in source else ","
            rows = list(csv.reader(StringIO(source), delimiter=delimiter))
    if not rows or not any(rows):
        raise ValueError("没有可写入工作表的数据")
    max_columns = max(map(len, rows))
    if max_columns > 16384 or any(len(cell.encode("utf-16-le")) > 65534 for row in rows for cell in row):
        raise ValueError("单元格或列数超过工作表限制，请拆分表格后再试")
    namespace = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    workbook = XML + (f'<workbook xmlns="{namespace}" xmlns:r="{OFFICE}"><sheets>'
                      '<sheet name="数据" sheetId="1" r:id="rId1"/></sheets></workbook>')
    widths = [12] * max_columns
    output = []
    for row_id, row in enumerate(rows, 1):
        output.append(f'<row r="{row_id}">')
        for col, cell in enumerate(row, 1):
            widths[col-1] = max(widths[col-1], min(55, 3 + sum(1 if ord(c) < 128 else 2 for c in cell)))
            ref = _column(col) + str(row_id)
            if row_id > 1 and re.fullmatch(r"-?(?:0|[1-9][0-9]{0,13})(?:\.[0-9]{1,10})?", cell) and len(cell) <= 15:
                output.append(f'<c r="{ref}"><v>{cell}</v></c>')
            else:
                output.append(f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{escape(cell)}</t></is></c>')
        output.append("</row>")
    cols = "".join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths, 1))
    worksheet = XML + (f'<worksheet xmlns="{namespace}"><sheetViews><sheetView workbookViewId="0">'
                       '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
                       '</sheetView></sheetViews><cols>' + cols + '</cols><sheetData>' + "".join(output)
                       + f'</sheetData><autoFilter ref="A1:{_column(max_columns)}{len(rows)}"/></worksheet>')
    return _office([("xl/workbook.xml", "spreadsheetml.sheet.main", workbook),
                    ("xl/_rels/workbook.xml.rels", "", _relationships([("worksheets/sheet1.xml", "worksheet")])),
                    ("xl/worksheets/sheet1.xml", "spreadsheetml.worksheet", worksheet)])


def _pdf(text):
    from html import escape as html_escape
    from PySide6.QtCore import QBuffer, QIODevice, QMarginsF
    from PySide6.QtGui import QFont, QPageSize, QPdfWriter, QTextDocument

    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    writer = QPdfWriter(buffer)
    writer.setResolution(96)
    writer.setPageSize(QPageSize(QPageSize.A4))
    writer.setPageMargins(QMarginsF(18, 18, 18, 18))
    body = []
    for kind, value in _document(text):
        if kind == "code":
            body.append('<div style="white-space:pre-wrap;font-family:Consolas">' + html_escape(value) + "</div>")
        elif kind == "table":
            body.append('<table width="100%" cellpadding="6" cellspacing="1">')
            for idx, row in enumerate(value):
                bg = "#DEE7F3" if not idx else "#F0F4F8"
                body.append("<tr>" + "".join(f'<td bgcolor="{bg}">{inline(cell)}</td>' for cell in row) + "</tr>")
            body.append("</table>")
        else:
            body.append(display_html(value) if value else "<br/>")
    doc = QTextDocument()
    doc.setDefaultFont(QFont("Microsoft YaHei UI", 11))
    doc.setHtml("".join(body))
    doc.print_(writer)
    del writer
    return bytes(buffer.data())


def file_bytes(file):
    value = file["value"]
    suffix = Path(file["filename"]).suffix.lower()
    if suffix == ".docx":
        return _docx(value)
    if suffix == ".xlsx":
        return _xlsx(value, file["language"])
    if suffix == ".pdf":
        return _pdf(value)
    if suffix == ".csv":
        return value.encode("utf-8-sig")
    return value.encode("utf-8")


def bundle(files):
    # Only the already flattened, known basenames may become ZIP entries.
    if any(safe_filename(f["filename"], "代码.txt") != f["filename"] for f in files):
        raise ValueError("文件名不适合打包，请单独保存")
    return _archive((f["filename"], file_bytes(f)) for f in files)


def save_bytes(path, data):
    """Save only to the user's chosen path, replacing after a complete write."""
    path = Path(path)
    temp = path.with_name("." + uuid.uuid4().hex + ".tmp")
    try:
        with temp.open("xb") as dest:
            dest.write(data)
        temp.replace(path)
    finally:
        with suppress(OSError):
            temp.unlink(missing_ok=True)
