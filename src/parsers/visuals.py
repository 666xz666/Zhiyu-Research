"""统一读取独立图片、PDF 页面和页面上的独立位图。"""

from collections.abc import Iterator
from io import BytesIO
from pathlib import Path

import pymupdf
from PIL import Image, ImageOps


def _pages(doc: pymupdf.Document, page: int | None) -> Iterator[pymupdf.Page]:
    """按物理页码遍历，避免负数索引意外选择末页。"""
    if page is None:
        yield from doc
    elif 1 <= page <= len(doc):
        yield doc[page - 1]
    else:
        raise ValueError("PDF 页码超出范围")


def figures(
    path: Path, page: int | None = None
) -> Iterator[tuple[int, int, Image.Image]]:
    """按页面内容流顺序读取嵌入位图，包含行内图像。

    Args:
        path: PDF 路径。
        page: 可选的物理页码。
    Returns:
        逐张产生页码、页内序号和像素，不包含相邻页面文字。
    """
    if path.suffix.lower() != ".pdf":
        raise ValueError("需要 PDF 文件")
    with pymupdf.open(path) as doc:
        for sheet in _pages(doc, page):
            number = 0
            for block in sheet.get_text("dict", flags=pymupdf.TEXT_PRESERVE_IMAGES)[
                "blocks"
            ]:
                if block["type"] != 1:
                    continue
                number += 1
                with Image.open(BytesIO(block["image"])) as image:
                    rgb = image.convert("RGB")
                    if block.get("mask"):
                        with Image.open(BytesIO(block["mask"])) as mask:
                            rgb = Image.composite(
                                rgb,
                                Image.new("RGB", rgb.size, "white"),
                                mask.convert("L").resize(rgb.size),
                            )
                    yield sheet.number + 1, number, rgb


def visual(
    path: Path, page: int | None = None, figure: int | None = None
) -> Image.Image:
    """读取指定视觉对象，PDF 必须显式选择页面。

    Args:
        path: 普通图片或 PDF。
        page: 从 1 开始的 PDF 页码。
        figure: 页内位图序号，缺省渲染整页。
    Returns:
        独立 RGB 像素。
    """
    if path.suffix.lower() != ".pdf":
        if page is not None or figure is not None:
            raise ValueError("仅 PDF 支持页码和插图序号")
        with Image.open(path) as image:
            return ImageOps.exif_transpose(image).convert("RGB")
    if page is None:
        raise ValueError("PDF 必须指定 --page")
    if figure is not None:
        for _, i, image in figures(path, page):
            if i == figure:
                return image
        raise ValueError("页面没有指定序号的位图")
    # 矢量图与正文一并渲染，控制渲染分辨率。
    with pymupdf.open(path) as doc:
        sheet = next(_pages(doc, page))
        scale = 1600 / max(sheet.rect.width, sheet.rect.height)
        pix = sheet.get_pixmap(
            matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB
        )
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
