"""命令行参数、依赖装配及结果展示。"""

from collections.abc import Callable
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from src.config import IMAGES, INDEX, PAPERS
from src.embeddings.onnx import OnnxEncoder
from src.parsers.files import scan
from src.services.deepseek import DeepSeekClassifier
from src.services.library import Library
from src.services.organizer import LocalClassifier, Organizer, parse_topics
from src.storage.index import Index

app = typer.Typer(
    no_args_is_help=True, pretty_exceptions_enable=False, help="本地文献与图像管理助手"
)
err = Console(stderr=True, markup=False, highlight=False)
Directory = Annotated[
    Path, typer.Argument(exists=True, file_okay=False, resolve_path=True)
]
Topics = Annotated[str, typer.Option("--topics", help="逗号分隔的主题，如 CV,NLP,RL")]
Limit = Annotated[int, typer.Option("--top-k", "-k", min=1)]
Cloud = Annotated[
    bool,
    typer.Option(
        "--deepseek",
        help="将主题与论文开头最多 1000 字符发送至 DeepSeek，预览也会调用计费 API",
    ),
]
Preview = Annotated[bool, typer.Option("--dry-run", help="仅预览，不移动文件")]


def library(images: bool) -> Library:
    """根据媒体类型装配独立的模型和集合。"""
    return Library(
        OnnxEncoder(images), Index(INDEX, IMAGES if images else PAPERS), images
    )


def batch(files: list[Path], action: Callable[[Path], str]) -> None:
    """隔离单文件错误，完成后报告失败数并返回非零退出码。"""
    failed = 0
    for path in files:
        try:
            typer.echo(f"{path}  {action(path)}")
        except Exception as exc:  # noqa: BLE001 — 隔离第三方解析器与推理后端的单文件错误
            failed += 1
            err.print(f"处理失败 {path}  {exc}")
    typer.echo(f"共 {len(files)} 个文件，成功 {len(files) - failed}，失败 {failed}")
    if failed:
        raise typer.Exit(1)


def ingest(root: Path, images: bool) -> None:
    """递归扫描并增量导入指定类型的文件。"""
    store = library(images)
    batch(scan(root, images), lambda p: "已索引" if store.ingest(p) else "未变化")


@app.command("index_papers")
def index_papers(dir_path: Directory) -> None:
    """递归导入 PDF 论文库。"""
    ingest(dir_path, False)


@app.command("index_images")
def index_images(dir_path: Directory) -> None:
    """递归导入图片库。"""
    ingest(dir_path, True)


def organize(
    files: list[Path], root: Path, topics: str, dry_run: bool, deepseek: bool
) -> None:
    """对文件快照执行统一分类，批次内复用主题向量。"""
    try:
        labels = parse_topics(topics)
    except ValueError as exc:
        raise typer.BadParameter(str(exc), param_hint="--topics") from exc
    if not files:
        typer.echo("未找到 PDF")
        return
    try:
        classifier = (
            DeepSeekClassifier(labels)
            if deepseek
            else LocalClassifier(OnnxEncoder(), labels)
        )
    except ValueError as exc:
        err.print(str(exc))
        raise typer.Exit(1) from None
    organizer = Organizer(classifier, Index(INDEX, PAPERS), labels)
    prefix = "预览 → " if dry_run else "→ "
    batch(files, lambda p: prefix + str(organizer.organize(p, root, dry_run)))


@app.command("add_paper")
def add_paper(
    path: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    topics: Topics,
    dry_run: Preview = False,
    deepseek: Cloud = False,
) -> None:
    """分类并移动单篇 PDF 至同级主题目录。"""
    if path.is_symlink() or path.suffix.lower() != ".pdf":
        raise typer.BadParameter("需要普通 PDF 文件")
    source = path.resolve()
    root = source.parent
    organize([source], root, topics, dry_run, deepseek)


@app.command("organize_papers")
def organize_papers(
    dir_path: Directory,
    topics: Topics,
    dry_run: Preview = False,
    deepseek: Cloud = False,
) -> None:
    """递归分类并归档到指定目录下的主题子目录。"""
    organize(scan(dir_path), dir_path, topics, dry_run, deepseek)


def search(query: str, top_k: int, images: bool, files_only: bool) -> None:
    """输出排序结果，纯路径模式将诊断信息写入标准错误。"""
    if not query.strip():
        raise typer.BadParameter("搜索词不能为空")
    results = library(images).search(query, top_k)
    if not results:
        err.print("没有可用结果，请先导入对应文件库")
    for hit in results:
        if files_only:
            typer.echo(str(hit.path))
            continue
        typer.echo(f"{hit.score:.4f}  {hit.path}")
        if not images:
            typer.echo(f"  第 {hit.passage.page} 页  {hit.passage.text[:220]}")


@app.command("search_paper")
def search_paper(query: str, top_k: Limit = 5, files_only: bool = False) -> None:
    """按语义检索论文，使用 --files-only 仅返回文件路径。"""
    search(query, top_k, False, files_only)


@app.command("search_image")
def search_image(query: str, top_k: Limit = 5, files_only: bool = False) -> None:
    """使用自然语言查找匹配图片。"""
    search(query, top_k, True, files_only)
