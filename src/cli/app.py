"""命令行参数、依赖装配及结果展示。"""

import json
from collections.abc import Callable
from pathlib import Path
from time import perf_counter
from typing import Annotated

import typer
from rich.console import Console
from rich.progress import track

from src.cli.reports import report
from src.cli.vision import register
from src.config import IMAGES, INDEX
from src.embeddings.onnx import OnnxEncoder
from src.llm import create_provider
from src.llm.base import LLMError
from src.parsers.files import scan
from src.retrieval.images import photo_prompt
from src.retrieval.search import Mode, Search
from src.services.library import Library, open_library
from src.services.organizer import LocalClassifier, Organizer, parse_topics
from src.services.reading import SUMMARY, Evidence, read, retrieve, select_sections
from src.services.research import comparison
from src.services.topics import TopicClassifier
from src.storage.dialogue import Dialogue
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
Provider = Annotated[
    str | None,
    typer.Option("--llm", help="显式选择云端提供方，如 deepseek。会发送文本并可能计费"),
]
Cloud = Annotated[
    bool,
    typer.Option(
        "--deepseek",
        help="将主题与论文开头最多 1000 字符发送至 DeepSeek，预览也会调用计费 API",
    ),
]
NoIndex = Annotated[
    bool, typer.Option("--no-index", help="只做文件归档，已有索引仍同步路径")
]
Preview = Annotated[bool, typer.Option("--dry-run", help="仅预览，不移动文件")]


def library(images: bool) -> Library:
    """根据媒体类型装配独立的模型和集合。"""
    return open_library(images, INDEX, OnnxEncoder)


def batch(files: list[Path], action: Callable[[Path], str]) -> None:
    """隔离单文件错误，完成后报告失败数并返回非零退出码。"""
    failed = 0
    started = perf_counter()
    for path in track(
        files, description="文件处理", console=err, disable=not err.is_terminal
    ):
        try:
            typer.echo(f"{path}  {action(path)}")
        except Exception as exc:  # noqa: BLE001 — 隔离第三方解析器与推理后端的单文件错误
            failed += 1
            err.print(f"处理失败 {path}  {exc}")
    typer.echo(f"共 {len(files)} 个文件，成功 {len(files) - failed}，失败 {failed}")
    typer.echo(f"耗时 {perf_counter() - started:.2f} 秒")
    if failed:
        raise typer.Exit(1)


def ingest(root: Path, images: bool, rebuild: bool) -> None:
    """递归扫描并增量导入指定类型的文件。"""
    store = library(images)
    batch(
        scan(root, images),
        lambda p: "已索引" if store.ingest(p, rebuild) else "未变化或内容重复",
    )
    if rebuild:
        typer.echo(f"清理失效分块 {store.index.prune(root)} 条")


@app.command("index_papers")
def index_papers(dir_path: Directory, rebuild: bool = False) -> None:
    """递归导入 PDF 论文库。"""
    ingest(dir_path, False, rebuild)


@app.command("index_images")
def index_images(dir_path: Directory, rebuild: bool = False) -> None:
    """递归导入图片库。"""
    ingest(dir_path, True, rebuild)


def provider_name(llm: str | None, deepseek: bool) -> str | None:
    """解析兼容参数，避免向非预期的服务发送数据。

    Args:
        llm: 显式提供方。
        deepseek: 旧版快捷开关。
    Returns:
        模型名称，未指定时保持纯本地模式。
    """
    if deepseek and llm not in (None, "deepseek"):
        raise typer.BadParameter("--deepseek 与 --llm 指定的提供方冲突")
    return "deepseek" if deepseek else llm


def organize(
    files: list[Path],
    root: Path,
    topics: str,
    dry_run: bool,
    provider: str | None,
    no_index: bool,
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
        store = library(False)
        classifier = (
            TopicClassifier(labels, create_provider(provider))
            if provider is not None
            else LocalClassifier(store.encoder, labels)
        )
    except ValueError as exc:
        err.print(str(exc))
        raise typer.Exit(1) from None
    organizer = Organizer(classifier, store, labels, ingest=not no_index)
    prefix = "预览 → " if dry_run else "→ "
    batch(files, lambda p: prefix + str(organizer.organize(p, root, dry_run)))


@app.command("add_paper")
def add_paper(
    path: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    topics: Topics,
    dry_run: Preview = False,
    no_index: NoIndex = False,
    deepseek: Cloud = False,
    llm: Provider = None,
) -> None:
    """分类并移动单篇 PDF 至同级主题目录。"""
    if path.is_symlink() or path.suffix.lower() != ".pdf":
        raise typer.BadParameter("需要普通 PDF 文件")
    source = path.resolve()
    root = source.parent
    organize([source], root, topics, dry_run, provider_name(llm, deepseek), no_index)


@app.command("organize_papers")
def organize_papers(
    dir_path: Directory,
    topics: Topics,
    dry_run: Preview = False,
    no_index: NoIndex = False,
    deepseek: Cloud = False,
    llm: Provider = None,
) -> None:
    """递归分类并归档到指定目录下的主题子目录。"""
    organize(
        scan(dir_path),
        dir_path,
        topics,
        dry_run,
        provider_name(llm, deepseek),
        no_index,
    )


@app.command("index_status")
def index_status(images: bool = False, details: bool = False) -> None:
    """统计文件、分块和已失效路径，--details 逐条打印元数据。"""
    catalog = library(images).index.catalog()
    missing = sum(not p.is_file() for p in catalog)
    typer.echo(
        f"文件 {len(catalog)}，分块 {sum(m['count'] for m in catalog.values())}，失效路径 {missing}"
    )
    if details:
        for path, meta in sorted(catalog.items()):
            typer.echo(json.dumps({"path": str(path), **meta}, ensure_ascii=False))


@app.command("remove_index")
def remove_index(path: Path, images: bool = False) -> None:
    """只移除指定文件的索引，保留源文件。"""
    count = library(images).index.remove(path.resolve())
    typer.echo(f"已移除 {count} 条索引记录")


def search(
    query: str, top_k: int, images: bool, files_only: bool, mode: Mode = Mode.DENSE
) -> None:
    """输出排序结果，纯路径模式将诊断信息写入标准错误。"""
    if not query.strip():
        raise typer.BadParameter("搜索词不能为空")
    store = library(images)
    results = (
        store.search(query, top_k)
        if images
        else Search(store).search(query, top_k, mode)
    )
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
def search_paper(
    query: str, top_k: Limit = 5, files_only: bool = False, mode: Mode = Mode.DENSE
) -> None:
    """按语义检索论文，使用 --files-only 仅返回文件路径。"""
    search(query, top_k, False, files_only, mode)


@app.command("search_image")
def search_image(
    query: str, top_k: Limit = 5, files_only: bool = False, photo: bool = False
) -> None:
    """使用自然语言查找匹配图片，--photo 将短类别名扩展成描述。"""
    if photo and query.strip():
        query = photo_prompt(query)
    search(query, top_k, True, files_only)


ReadingCloud = Annotated[
    bool,
    typer.Option(
        "--deepseek",
        help="将问题和最多 6 段各 1000 字符的原文提交 DeepSeek 生成回答，可能计费",
    ),
]


def show_reading(
    question: str,
    sources: list[Evidence],
    provider: str | None,
    dialogue: Dialogue | None = None,
) -> None:
    """呈现带出处的生成结论或本地摘录。

    Args:
        question: 问题或摘要指令。
        sources: 允许引用的本地片段。
        provider: 显式选择的模型名称。
        dialogue: 可选的隔离会话。
    Returns:
        无，结果写入终端。
    """
    if not sources:
        typer.echo("没有可用证据，请检查论文索引与检索条件")
        return
    try:
        model = create_provider(provider) if provider is not None else None
        claims = read(question, sources, model, dialogue.recent() if dialogue else None)
    except (ValueError, LLMError) as exc:
        err.print(str(exc))
        raise typer.Exit(1) from None
    if not claims:
        typer.echo("现有证据不足以回答")
        return
    if dialogue:
        dialogue.append(question, " ".join(c.text or c.quote for c in claims))
    typer.echo("生成结果与原文引用" if model else "本地原文摘录")
    for i, claim in enumerate(claims, 1):
        typer.echo(f"[{i}] {claim.source.path}  第 {claim.source.passage.page} 页")
        if claim.text:
            typer.echo(claim.text)
        typer.echo(f"  {claim.quote}")


@app.command("ask")
def ask(
    question: str,
    session: str | None = None,
    top_k: Annotated[int, typer.Option("-k", "--top-k", min=1, max=6)] = 3,
    mode: Mode = Mode.DENSE,
    llm: Provider = None,
    deepseek: ReadingCloud = False,
) -> None:
    """检索论文并提取证据，指定 --llm 后生成带原文引用的回答。"""
    if not question.strip() or len(question) > 1000:
        raise typer.BadParameter("问题长度须为 1 至 1000 个字符")
    provider = provider_name(llm, deepseek)
    try:
        dialogue = Dialogue(INDEX, session, provider) if session is not None else None
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from None
    history = dialogue.recent() if dialogue else []
    query = " ".join([question] + [r["question"][:150] for r in history[-2:][::-1]])
    sources = retrieve(Search(library(False)), query, top_k, mode)
    show_reading(question, sources, provider, dialogue)


@app.command("summarize")
def summarize(
    path: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    structured: bool = False,
    output: Path | None = None,
    llm: Provider = None,
    deepseek: ReadingCloud = False,
) -> None:
    """按章节抽取单篇论文要点，可选生成带引用摘要，无需预先建库。"""
    if path.is_symlink() or path.suffix.lower() != ".pdf":
        raise typer.BadParameter("需要普通 PDF 文件")
    provider = provider_name(llm, deepseek)
    try:
        sources = select_sections(path.resolve())
    except (ValueError, RuntimeError, OSError) as exc:
        err.print(f"论文解析失败 {exc}")
        raise typer.Exit(1) from None
    if structured or output:
        report("summary", SUMMARY, sources, provider, output)
    else:
        show_reading(SUMMARY, sources, provider)


@app.command("clear_session")
def clear_session(session: str) -> None:
    """清除本地指定会话在所有模型下的历史。"""
    Dialogue(INDEX, session, None).clear()
    typer.echo("会话已清除")


@app.command("compare")
def compare(
    paths: list[Path],
    focus: str = "研究问题、方法、实验和局限",
    llm: Provider = None,
    deepseek: ReadingCloud = False,
    output: Path | None = None,
) -> None:
    """按指定维度比较二至六篇本地论文。"""
    try:
        sources = comparison(paths)
    except (ValueError, RuntimeError, OSError) as exc:
        raise typer.BadParameter(str(exc)) from None
    report("compare", focus, sources, provider_name(llm, deepseek), output)


@app.command("review")
def review(
    topic: str,
    top_k: Annotated[int, typer.Option("-k", "--top-k", min=2, max=6)] = 5,
    mode: Mode = Mode.HYBRID,
    llm: Provider = None,
    deepseek: ReadingCloud = False,
    output: Path | None = None,
) -> None:
    """按主题检索论文并整理综述，可选输出到新的 Markdown 文件。"""
    if not topic.strip() or len(topic) > 1000:
        raise typer.BadParameter("主题长度须为 1 至 1000 个字符")
    sources = retrieve(Search(library(False)), topic, top_k, mode)
    report("review", topic, sources, provider_name(llm, deepseek), output)


register(app, lambda: OnnxEncoder(True), lambda: Index(INDEX, IMAGES))


@app.command("agent")
def agent(request: str, llm: Provider = None, plan_only: bool = False) -> None:
    """规划并执行资料库任务。--llm 仅发送指令和工具说明，移动前逐项确认。"""
    from src.agent.core import execute, plan
    from src.agent.workspace import registry

    def confirm(source: Path, target: Path) -> bool:
        """明确显示实际路径，默认拒绝。"""
        return typer.confirm(
            f"确认移动 {str(source)!r} → {str(target)!r}？", default=False
        )

    tools = registry(library, confirm)
    try:
        steps = plan(request, tools, create_provider(llm) if llm is not None else None)
        for i, s in enumerate(steps, 1):
            typer.echo(f"{i}. {s.tool}  {s.query} {s.folder}".rstrip())
        if plan_only:
            return
        for result in execute(steps, tools):
            typer.echo(result.text)
    except (ValueError, RuntimeError, OSError) as exc:
        raise typer.BadParameter(str(exc)) from None


@app.command("web")
def web(
    port: Annotated[int, typer.Option(min=0, max=65535)] = 8765, built: bool = False
) -> None:
    """启动仅供本机访问的资料库工作台。"""
    import uvicorn

    from src.web.server import STATIC, create_app

    assets = STATIC.parent / "dist" if built else STATIC
    if not (assets / "index.html").is_file():
        raise typer.BadParameter(
            "找不到前端资源，请先执行 npm --prefix src/web run build"
        )
    uvicorn.run(
        create_app(library, assets), host="127.0.0.1", port=port, proxy_headers=False
    )
