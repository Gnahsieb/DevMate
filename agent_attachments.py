"""Files explicitly chosen by the user. Expose names and contents, never host paths."""
import base64
from pathlib import Path
import stat

from agent_workspace import AgentError, clean_path, read_small, safe_text, text_of, _link
from brief_reader import read_brief

IMAGE = {".jpg": "jpeg", ".jpeg": "jpeg", ".png": "png", ".webp": "webp"}
FILTER = ("文档、代码和图片 (*.docx *.txt *.md *.py *.js *.jsx *.vue *.ts *.tsx *.cs *.json "
          "*.css *.html *.qml *.java *.sql *.xml *.yaml *.png *.jpg *.jpeg *.webp);;"
          "需求文档 (*.docx *.md *.txt);;图片 (*.jpg *.jpeg *.png *.webp);;其他源码 (*.*)")


def names(value):
    return "、".join(Path(p).name for p in value.splitlines() if p)


def _picture(path, kind, size):
    if size > 5 * 1024 * 1024:
        raise AgentError("单张图片请控制在 5 MB 内")
    with path.open("rb") as stream:
        data = stream.read(size + 1)
    signatures = dict(jpeg=b"\xff\xd8\xff", png=b"\x89PNG\r\n\x1a\n", webp=b"RIFF")
    if (len(data) != size or not data.startswith(signatures[kind])
            or (kind == "webp" and data[8:12] != b"WEBP")):
        raise AgentError("无法识别图片或图片在读取时发生变化")
    return "data:image/" + kind + ";base64," + base64.b64encode(data).decode("ascii")


def collect(value, *, model=True, reader=read_brief):
    paths = list(dict.fromkeys(p for p in value.splitlines() if p))
    if len(paths) > 8:
        raise AgentError("一次最多添加 8 个文件")
    parts, images = [], []
    total = 0
    for filename in paths:
        path = Path(filename)
        extension = path.suffix.lower()
        try:
            if extension in IMAGE:
                info = path.lstat()
                if _link(info) or info.st_nlink != 1 or not stat.S_ISREG(info.st_mode):
                    raise AgentError("只支持普通文件，请不要添加链接")
                if not model:
                    raise AgentError("识别图片需要支持图像输入的模型")
                total += info.st_size
                if total > 8 * 1024 * 1024:
                    raise AgentError("图片合计请控制在 8 MB 内")
                images.append(_picture(path, IMAGE[extension], info.st_size))
                parts.append("图片 " + path.name)
                continue
            if extension in (".docx", ".txt", ".md"):
                text = reader(filename)
            else:
                clean_path(path.name)
                text = text_of(read_small(path))
            text = safe_text(text)
            if len(paths) > 1:
                text = "附件 " + path.name + "\n" + text
            parts.append(text)
        except OSError:
            raise AgentError("无法读取附件，请检查文件是否仍然存在") from None
    if sum(map(len, parts)) > 60000:
        raise AgentError("附件正文总长度请控制在 60000 字以内")
    return "\n\n".join(parts), images


def user_content(text, images):
    if not images:
        return text
    return [{"type": "text", "text": text}, *(
        {"type": "image_url", "image_url": {"url": image}} for image in images)]
