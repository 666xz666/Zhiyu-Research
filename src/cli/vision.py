"""视觉命令的参数和装配。编码器与索引按任务延迟创建。"""

from collections.abc import Callable
from functools import wraps
from pathlib import Path
from typing import Annotated

import typer
from PIL import Image

from src.llm import create_vision_provider
from src.parsers.visuals import figures, visual
from src.services.vision import VisualEncoder, answer, rank
from src.storage.index import Index

File = Annotated[Path, typer.Argument(exists=True, dir_okay=False)]
Cloud = Annotated[
    str | None,
    typer.Option("--llm", help="上传所选图片或 PDF 页面至指定提供方，可能计费"),
]
DEFAULT_LABELS = "person,dog,cat,giraffe,elephant,zebra,bird,horse,car,train,boat,airplane,bicycle,food,building,landscape,chart,diagram,document"


def guarded(fn: Callable) -> Callable:
    """将解码和模型异常统一转换为命令行错误。"""

    @wraps(fn)
    def invoke(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (ValueError, RuntimeError, OSError, Image.DecompressionBombError) as exc:
            raise typer.BadParameter(str(exc)) from None

    return invoke


def register(
    app: typer.Typer, encoder: Callable[[], VisualEncoder], index: Callable[[], Index]
) -> None:
    """注册视觉任务，允许独立替换本地编码器及向量存储。

    Args:
        app: 命令行应用。
        encoder: 延迟构造双编码器。
        index: 延迟打开图片库。
    Returns:
        无。
    """

    @app.command("list_figures")
    @guarded
    def list_figures(
        path: File, page: int | None = None, output_dir: Path | None = None
    ) -> None:
        """列出 PDF 嵌入位图，可导出 PNG 到新目录。"""
        if output_dir:
            output_dir.mkdir(parents=True, exist_ok=False)
        count = 0
        for p, i, img in figures(path, page):
            count += 1
            typer.echo(f"第 {p} 页 · 图 {i} · {img.width}×{img.height}")
            if output_dir:
                with (output_dir / f"page-{p}-figure-{i}.png").open("xb") as stream:
                    img.save(stream, format="PNG")
        if not count:
            typer.echo("未找到嵌入位图，可指定 --page 理解整页")

    @app.command("similar_image")
    @guarded
    def similar_image(
        path: File,
        top_k: Annotated[int, typer.Option("-k", "--top-k", min=1)] = 5,
        page: int | None = None,
        figure: int | None = None,
        include_self: bool = False,
        files_only: bool = False,
    ) -> None:
        """使用图片或 PDF 视觉对象检索本地图片库。"""
        vector = encoder().pixels(visual(path, page, figure))
        hits = index().search(vector, top_k + 1)
        selected = [h for h in hits if include_self or h.path != path.resolve()][:top_k]
        for hit in selected:
            typer.echo(str(hit.path) if files_only else f"{hit.score:.4f}  {hit.path}")
        if not selected and not files_only:
            typer.echo("没有匹配图片")

    @app.command("describe_image")
    @guarded
    def describe_image(
        path: File,
        page: int | None = None,
        figure: int | None = None,
        labels: str | None = None,
        llm: Cloud = None,
    ) -> None:
        """本地匹配标签，或指定 --llm 生成自然语言描述。"""
        if llm is not None and labels is not None:
            raise ValueError("标签匹配仅支持本地模式")
        img = visual(path, page, figure)
        if llm is not None:
            typer.echo(answer(img, create_vision_provider(llm)))
        else:
            typer.echo("候选标签与相似度")
            for name, score in rank(
                img, labels if labels is not None else DEFAULT_LABELS, encoder()
            )[:3]:
                typer.echo(f"{name}  {score:.4f}")

    @app.command("ask_image")
    @guarded
    def ask_image(
        path: File,
        question: str,
        page: int | None = None,
        figure: int | None = None,
        choices: str | None = None,
        llm: Cloud = None,
    ) -> None:
        """通过 --choices 本地匹配答案，或指定 --llm 自由问答。"""
        if not question.strip() or len(question) > 1000:
            raise ValueError("问题长度须为 1 至 1000 个字符")
        if (llm is None) == (choices is None):
            raise ValueError("必须且只能指定 --choices 或 --llm")
        img = visual(path, page, figure)
        if llm is not None:
            typer.echo(answer(img, create_vision_provider(llm), question))
        else:
            name, score = rank(img, choices, encoder(), question)[0]
            typer.echo(f"候选答案 {name}  相似度 {score:.4f}")
