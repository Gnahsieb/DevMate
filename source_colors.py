"""Lightweight, non-executing syntax colours for the plain text shown in a code panel."""
import re

from PySide6.QtGui import QColor, QSyntaxHighlighter, QTextCharFormat

WORDS = set("""
as and async await abstract boolean break case catch class const continue default def delete do double
elif else enum except export extends false final finally float fn for foreach from func function if
implements import in instanceof int interface is lambda let long match namespace new none not null
of on or override package pass private protected public raise readonly return self static string struct
super switch this throw true try type typeof undefined use using var void while with yield
select distinct count insert into values update set where having by join inner left right group order
table create drop alter primary key limit desc asc
""".split())
BASE = (
    r'(?P<string>"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|`(?:\\.|[^`\\])*`)'
    r'|(?P<number>\b(?:0[xX][0-9a-fA-F]+|\d+(?:\.\d+)?)(?:[eE][+-]?\d+)?\b)'
    r'|(?P<word>[a-zA-Z_$][\w$]*)'
)
TOKENS = {
    style: re.compile(r"(?P<comment>" + comment + r")|" + BASE)
    for style, comment in {
        "hash": r"#.*", "sql": r"--.*|/\*.*?\*/",
        "slash": r"//.*|/\*.*?\*/", "xml": r"<!--.*?-->|//.*",
    }.items()
}


class SourceColors(QSyntaxHighlighter):
    def __init__(self, document):
        super().__init__(document)
        self.pattern = None
        self.styles = {}
        self.diff = False

    def configure(self, language, dark):
        language = language.casefold()
        self.diff = language in ("diff", "patch")
        if language in ("txt", "text", "md", "markdown", "csv", "tsv", "plaintext"):
            self.pattern = None
        elif language in ("py", "python", "ps1", "powershell", "pwsh", "sh", "shell", "bash",
                          "zsh", "rb", "ruby", "yaml", "toml", "yml", "dockerfile", "r"):
            self.pattern = TOKENS["hash"]
        elif language in ("sql", "lua"):
            self.pattern = TOKENS["sql"]
        elif language in ("xml", "html", "vue", "svg", "xaml", "jsx", "tsx"):
            self.pattern = TOKENS["xml"]
        else:
            self.pattern = TOKENS["slash"]
        for name, light, night in (
            ("keyword", "#8042a7", "#dda7ff"), ("string", "#0b704c", "#91deb6"),
            ("number", "#ad4f25", "#ffbd84"), ("function", "#155aac", "#84c3ff"),
            ("comment", "#657080", "#98b4c5"),
            ("+", "#087154", "#72e4b8"), ("-", "#b52f45", "#ff95a5"),
            ("@", "#3562b0", "#87bafa")
        ):
            style = QTextCharFormat()
            style.setForeground(QColor(night if dark else light))
            self.styles[name] = style
        self.rehighlight()

    def highlightBlock(self, line):
        if self.diff:
            if line and line[0] in "+-@":
                self.setFormat(0, len(line.encode("utf-16-le")) // 2, self.styles[line[0]])
            return
        if not self.pattern or len(line) > 6000:
            return
        # Qt text offsets use UTF-16 code units, including after emoji in a comment or string.
        extra, last = 0, 0
        for match in self.pattern.finditer(line):
            kind = match.lastgroup
            if kind == "word":
                if match[0].casefold() in WORDS:
                    kind = "keyword"
                elif line[match.end():match.end()+1] == "(" or line[max(0, match.start()-1):match.start()] == "<":
                    kind = "function"
                else:
                    continue
            extra += len(line[last:match.start()].encode("utf-16-le")) // 2 - (match.start()-last)
            length = len(match[0].encode("utf-16-le")) // 2
            self.setFormat(match.start() + extra, length, self.styles[kind])
            extra += length - len(match[0])
            last = match.end()
