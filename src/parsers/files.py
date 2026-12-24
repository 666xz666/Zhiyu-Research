"""本地文件扫描和 PDF 解析，不依赖具体的向量模型。"""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff"}


@dataclass(frozen=True)
class Passage:
    """带原始页码的文本块，图片使用空文本和页码 0。"""

    text: str = ""
    page: int = 0


def scan(root: Path, images: bool = False) -> list[Path]:
    """生成稳定的文件快照，防止归档后的文件在同一轮被重复处理。"""
    extensions = IMAGE_SUFFIXES if images else {".pdf"}
    return sorted(
        p
        for p in root.resolve().rglob("*")
        if p.suffix.lower() in extensions and not p.is_symlink() and p.is_file()
    )


def passages(path: Path) -> Iterator[Passage]:
    """逐页提取正文并保留少量重叠，页码从 1 开始。"""
    import pymupdf

    with pymupdf.open(path) as pdf:
        if not pdf.is_pdf or pdf.needs_pass:
            raise ValueError("需要未加密的 PDF")
        found = False
        for number, page in enumerate(pdf, 1):
            text = " ".join(page.get_text("text", sort=True).split())
            if not text:
                continue
            found = True
            for start in range(0, len(text), 850):
                yield Passage(text[start : start + 1000], number)
                if start + 1000 >= len(text):
                    break
        if not found:
            raise ValueError("PDF 无可提取文字，扫描件需先做 OCR")
