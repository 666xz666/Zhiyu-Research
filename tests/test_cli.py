"""离线集成测试使用确定性向量，实际运行 PDF 解析和 Chroma 持久化。"""

from pathlib import Path

import numpy as np
import pymupdf
import pytest
from PIL import Image
from typer.testing import CliRunner

from src.cli import app as cli
from src.services.organizer import destination, parse_topics
from src.storage.index import Index


class FixtureEncoder:
    """用两个正交方向隔离测试数据，避免测试依赖网络和模型冷启动。"""

    def __init__(self, images: bool = False) -> None:
        self.images = images

    def texts(self, texts: list[str]) -> np.ndarray:
        return np.array(
            [
                [1.0, 0.0]
                if "vision" in t.lower() or "red" in t.lower()
                else [0.0, 1.0]
                for t in texts
            ],
            dtype=np.float32,
        )

    def image(self, path: Path) -> np.ndarray:
        with Image.open(path) as im:
            return self.pixels(im)

    def pixels(self, im):
        red = im.getpixel((0, 0))[0] > 128
        return np.array([[1.0, 0.0] if red else [0.0, 1.0]], dtype=np.float32)


@pytest.fixture
def run(tmp_path, monkeypatch):
    """每个测试使用单独的持久化目录。"""
    monkeypatch.setattr(cli, "INDEX", tmp_path / "db")
    monkeypatch.setattr(cli, "OnnxEncoder", FixtureEncoder)
    runner = CliRunner()

    def invoke(*args, code=0):
        result = runner.invoke(cli.app, [str(arg) for arg in args])
        assert result.exit_code == code, (result.output, result.exception)
        return result.stdout

    return invoke


def paper(path: Path, *pages: str) -> Path:
    """生成可搜索的多页测试 PDF。"""
    with pymupdf.open() as doc:
        for text in pages:
            doc.new_page().insert_text((72, 72), text)
        doc.save(path)
    return path


def test_paper_lifecycle(tmp_path, run):
    root = tmp_path / "papers"
    root.mkdir()
    cv = paper(root / "a.PDF", "computer vision", "vision again")
    nlp = paper(root / "b.pdf", "language models")
    run("index_papers", root)
    assert run("index_papers", root).count("未变化") == 2
    paths = run("search_paper", "vision", "--files-only").splitlines()
    assert paths == [str(cv), str(nlp)]
    assert "第 1 页" in run("search_paper", "language", "-k", 1)
    run("add_paper", cv, "--topics", "CV,NLP", "--dry-run")
    assert cv.exists() and not (root / "CV").exists()
    run("add_paper", cv, "--topics", "CV,NLP")
    run("organize_papers", root, "--topics", "CV，NLP")
    assert (root / "NLP" / nlp.name).is_file()
    assert run("search_paper", "vision", "-k", 1, "--files-only").strip() == str(
        root / "CV" / cv.name
    )
    assert run("index_papers", root).count("未变化") == 2


def test_images(tmp_path, run):
    for color in ("red", "blue"):
        Image.new("RGB", (8, 8), color).save(tmp_path / f"{color}.png")
    run("index_images", tmp_path)
    assert run("search_image", "red", "-k", 1, "--files-only").strip() == str(
        tmp_path / "red.png"
    )
    assert not run("search_paper", "red", "--files-only")


def test_failed_file_and_collision(tmp_path, run):
    root = tmp_path / "papers"
    root.mkdir()
    (root / "bad.pdf").write_bytes(b"bad")
    source = paper(root / "a.pdf", "vision")
    run("index_papers", root, code=1)
    assert str(source) in run("search_paper", "vision")
    (root / "CV").mkdir()
    existing = root / "CV" / source.name
    existing.write_bytes(b"keep")
    run("add_paper", source, "--topics", "CV,NLP")
    assert existing.read_bytes() == b"keep"
    assert (root / "CV" / "a (1).pdf").exists()


def test_move_rollback(tmp_path, run, monkeypatch):
    source = paper(tmp_path / "a.pdf", "vision")

    def fail(*args):
        raise OSError("模拟更新失败")

    monkeypatch.setattr(Index, "relocate", fail)
    run("add_paper", source, "--topics", "CV,NLP", code=1)
    assert source.is_file() and not (tmp_path / "CV" / source.name).exists()


@pytest.mark.parametrize("value", ["", "CV,", "..", "../bad", "a/b", "a\\b"])
def test_invalid_topics(value):
    with pytest.raises(ValueError):
        parse_topics(value)


def test_symlink(tmp_path):
    (tmp_path / "CV").symlink_to(tmp_path.parent, target_is_directory=True)
    with pytest.raises(ValueError):
        destination(tmp_path / "a.pdf", tmp_path, "CV")


def test_cloud_failure_preserves_file(tmp_path, run, monkeypatch):
    """批量分类遇到鉴权错误时保留原文件，错误信息不得泄漏密钥。"""
    import httpx

    from src.llm import chat_completions

    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-placeholder")
    monkeypatch.setattr(
        chat_completions.httpx,
        "post",
        lambda *a, **kw: httpx.Response(401, text="sk-placeholder"),
    )
    source = paper(tmp_path / "sample.pdf", "computer vision")
    result = CliRunner().invoke(
        cli.app, ["organize_papers", str(tmp_path), "--topics", "CV,NLP", "--deepseek"]
    )
    assert result.exit_code == 1 and source.exists()
    assert "401" in result.output and "sk-placeholder" not in result.output


def test_index_controls(tmp_path, run):
    """检查重复内容、元数据查询、失效路径及幂等重建。"""
    root = tmp_path / "library"
    root.mkdir()
    original = paper(root / "1810.04805.pdf", "BERT vision")
    copy = root / "copy.pdf"
    copy.write_bytes(original.read_bytes())
    assert "重复" in run("index_papers", root)
    assert "文件 1，分块 1" in run("index_status")
    assert '"arxiv": "1810.04805"' in run("index_status", "--details")
    run("index_papers", root, "--rebuild")
    assert "文件 1，分块 1" in run("index_status")
    assert "移除 1" in run("remove_index", original)
    assert original.is_file()
    run("index_papers", root)
    original.unlink()
    assert "失效路径 1" in run("index_status")
    run("index_papers", root)
    assert str(copy) in run("search_paper", "vision", "--files-only")


def test_lexical_modes(tmp_path, run):
    """检验关键词召回、混合排序和被替换内容的删除。"""
    path = paper(tmp_path / "a.pdf", "rareword vision", "rareword vision")
    paper(tmp_path / "b.pdf", "translation")
    run("index_papers", tmp_path)
    for mode in ("bm25", "hybrid"):
        assert run(
            "search_paper", "rareword", "--mode", mode, "-k", 1, "--files-only"
        ).strip() == str(path)
    path.unlink()
    paper(path, "different text")
    run("index_papers", tmp_path)
    assert not run("search_paper", "rareword", "--mode", "bm25", "--files-only")
    assert "分块 2" in run("index_status")


def test_rebuild_scope_and_preserved_timestamp(tmp_path, run):
    """重建清理限定目录，普通导入识别保留时间戳的等长变更。"""
    import os

    root = tmp_path / "pics"
    root.mkdir()
    outside = tmp_path / "outside.bmp"
    source = root / "inside.bmp"
    Image.new("RGB", (5, 5), "red").save(source)
    Image.new("RGB", (6, 6), "blue").save(outside)
    run("index_images", tmp_path)
    stamp = source.stat().st_mtime_ns
    Image.new("RGB", (5, 5), "blue").save(source)
    os.utime(source, ns=(stamp, stamp))
    assert "已索引" in run("index_images", root)
    source.unlink()
    outside.unlink()
    run("index_images", root, "--rebuild")
    assert "文件 1，分块 1，失效路径 1" in run("index_status", "--images")


def test_custom_classifier_provider(tmp_path, run, monkeypatch):
    """新提供方无需继承 DeepSeek 类，也无需读取其密钥。"""
    from src.llm import PROVIDERS
    from src.llm.base import Completion

    class Custom:
        def generate(self, system, data, max_tokens):
            assert data["topics"] == ["CV", "NLP"]
            assert set(data) == {"topics", "excerpt"}
            return Completion({"index": 1})

    monkeypatch.setitem(PROVIDERS, "custom", Custom)
    path = paper(tmp_path / "test.pdf", "computer vision")
    assert "NLP/test.pdf" in run(
        "add_paper", path, "--topics", "CV,NLP", "--llm", "custom", "--dry-run"
    )
    run(
        "add_paper", path, "--topics", "CV,NLP", "--llm", "custom", "--deepseek", code=2
    )
    run("add_paper", path, "--topics", "CV,NLP", "--llm", "unknown", code=1)
    assert path.exists()


def test_reading_commands(tmp_path, run, monkeypatch):
    """未建库的 PDF 可直接摘要，问答使用同一可替换模型接口。"""
    from src.llm import PROVIDERS
    from src.llm.base import Completion

    class Custom:
        def generate(self, system, data, max_tokens):
            return Completion(
                {"claims": [{"id": 1, "text": "视觉模型", "quote": "computer vision"}]}
            )

    monkeypatch.setitem(PROVIDERS, "example", Custom)
    source = paper(tmp_path / "example.pdf", "We propose a computer vision model.")
    assert "computer vision" in run("summarize", source)
    assert "视觉模型" in run("summarize", source, "--llm", "example")
    assert "没有可用证据" in run("ask", "vision")
    run("index_papers", tmp_path)
    assert "本地原文摘录" in run("ask", "vision")
    answer = run("ask", "vision", "--llm", "example")
    assert "视觉模型" in answer and str(source) in answer and "第 1 页" in answer
    run("ask", "vision", "--top-k", 7, code=2)


def test_research_workflow(tmp_path, run):
    """验证报告、独立会话、重复文件及输出保护。"""
    from src.storage.dialogue import Dialogue

    a = paper(tmp_path / "a.pdf", "We propose a vision model for red objects.")
    b = paper(tmp_path / "b.pdf", "We achieve higher accuracy on vision tasks.")
    run("index_papers", tmp_path)
    run("ask", "vision", "--session", "demo")
    local = Dialogue(tmp_path / "db", "demo", None)
    other = Dialogue(tmp_path / "db", "demo", "other")
    assert local.recent() and not other.recent()
    for i in range(4):
        other.append(str(i), "result")
    assert [r["question"] for r in other.recent()] == ["1", "2", "3"]
    run("clear_session", "demo")
    assert not local.recent() and not other.recent()
    out = tmp_path / "report.md"
    run("compare", a, b, "--output", out)
    assert all(p.name in out.read_text() for p in (a, b))
    run("compare", a, b, "--output", out, code=2)
    run("compare", a, a, code=2)
    assert "论文摘要" in run("summarize", a, "--structured")
    assert "文献综述" in run("review", "vision")


def test_report_validation(tmp_path):
    """拒绝不在输入证据中的引文。"""
    from src.llm.base import Completion, LLMError
    from src.services.research import analyze, comparison

    class Stub:
        def generate(self, system, data, max_tokens):
            assert str(tmp_path) not in str(data)
            return Completion(
                {
                    "points": [
                        {
                            "section": "方法差异",
                            "text": "结论",
                            "refs": [{"id": 1, "quote": "invalid quotation"}],
                        }
                    ]
                }
            )

    sources = comparison(
        [
            paper(tmp_path / f"{i}.pdf", f"We introduce method number {i}.")
            for i in range(2)
        ]
    )
    with pytest.raises(LLMError, match="原文核验"):
        analyze("compare", "方法", sources, Stub())


def test_local_visual_commands(tmp_path, run):
    """本地候选排序和相似检索共享图像编码。"""
    red = tmp_path / "red.png"
    blue = tmp_path / "blue.png"
    Image.new("RGB", (20, 20), "red").save(red)
    Image.new("RGB", (20, 20), "blue").save(blue)
    run("index_images", tmp_path)
    assert run("similar_image", red, "--files-only").strip() == str(blue)
    assert run(
        "similar_image", red, "--include-self", "--files-only", "-k", 1
    ).strip() == str(red)
    assert "red  1.0000" in run("describe_image", red, "--labels", "blue,red")
    assert "候选答案 red" in run("ask_image", red, "color", "--choices", "blue,red")
    run("ask_image", red, "color", code=2)
    run("describe_image", red, "--page", 1, code=2)


def test_pdf_visual_provider(tmp_path, run, monkeypatch):
    """验证独立视觉提供方、图片隔离和越界检查。"""
    from io import BytesIO

    from src.llm import PROVIDERS, create_provider, create_vision_provider
    from src.llm.base import Completion

    path = tmp_path / "private.pdf"
    png = BytesIO()
    Image.new("RGB", (50, 40), "red").save(png, format="PNG")
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.insert_text((20, 20), "private caption")
        page.insert_image((50, 50, 100, 90), stream=png.getvalue())
        doc.save(path)
    sizes = []

    class VisionOnly:
        def generate_visual(self, system, data, images, max_tokens):
            assert "private" not in str(data)
            assert len(images) == 1 and images[0].mime_type == "image/jpeg"
            with Image.open(BytesIO(images[0].content)) as img:
                assert not img.getexif()
                sizes.append(img.size)
            return Completion({"answer": "红色"})

    monkeypatch.setitem(PROVIDERS, "visual", VisionOnly)
    monkeypatch.setitem(PROVIDERS, "unsupported", object)
    with pytest.raises(ValueError):
        create_provider("visual")
    with pytest.raises(ValueError):
        create_vision_provider("unsupported")
    out = tmp_path / "figures"
    assert "50×40" in run("list_figures", path, "--output-dir", out)
    assert (out / "page-1-figure-1.png").exists()
    run("list_figures", path, "--output-dir", out, code=2)
    run("describe_image", path, "--llm", "visual", code=2)
    run("describe_image", path, "--page", 0, "--llm", "visual", code=2)
    run("describe_image", path, "--page", 1, "--figure", 2, "--llm", "visual", code=2)
    assert "红色" in run(
        "ask_image", path, "颜色", "--page", 1, "--figure", 1, "--llm", "visual"
    )
    run("describe_image", path, "--page", 1, "--llm", "visual")
    assert sizes[0] == (50, 40) and len(sizes) == 2 and max(sizes[1]) == 1600


def test_agent_workflow(tmp_path, run):
    """临时索引验证任务串联、移动确认与路径同步。"""
    a = paper(tmp_path / "a.pdf", "We propose a vision algorithm for image processing.")
    run("index_papers", tmp_path)
    assert "第 1 页" in run("agent", "先查论文 vision，然后总结第一篇")
    command = ["agent", "把 a.pdf 移动到 CV"]
    run(*command, "--plan-only")
    runner = CliRunner()
    assert runner.invoke(cli.app, command, input="n\n").exit_code == 0
    assert a.exists() and not (tmp_path / "CV").exists()
    assert runner.invoke(cli.app, command, input="y\n").exit_code == 0
    target = tmp_path / "CV" / a.name
    assert target.exists() and not a.exists()
    assert str(target) in run("search_paper", "vision", "--files-only")
    run("agent", "把 a.pdf 移到 ../other", code=2)
    run("agent", "删除 a.pdf", code=2)


def test_agent_permissions():
    """拒绝云端虚构路径、注入额外参数及只读环境下的移动请求。"""
    from src.agent.core import plan
    from src.agent.workspace import registry
    from src.llm.base import Completion

    class Stub:
        def generate(self, system, data, max_tokens):
            return Completion({"steps": [item]})

    for item in [
        {"tool": "move", "query": "other.pdf", "folder": "CV"},
        {"tool": "move", "query": "a.pdf", "folder": "CV", "confirm": True},
        {"tool": "shell", "query": "ls"},
    ]:
        with pytest.raises(ValueError):
            plan("把 a.pdf 移到 CV", registry(cli.library, lambda *_: True), Stub())
    with pytest.raises(ValueError):
        plan("把 a.pdf 移到 CV", registry(cli.library))


def test_web_workspace(tmp_path, run):
    """验证本机边界、页面定位与 Web 工具权限。"""
    from fastapi.testclient import TestClient

    from src.web.server import create_app

    source = paper(tmp_path / "a.pdf", "We propose a vision algorithm.", "Second page.")
    run("index_papers", tmp_path)
    Image.new("RGB", (20, 20), "red").save(tmp_path / "sample.png")
    run("index_images", tmp_path)
    with TestClient(
        create_app(cli.library), base_url="http://127.0.0.1:8765"
    ) as client:
        assert client.get("/api/health").json() == {"status": "ready"}
        assert client.get("/", headers={"Host": "external.example"}).status_code == 403
        assert (
            client.get(
                "/api/library", headers={"Origin": "https://external.example"}
            ).status_code
            == 403
        )
        rows = client.get("/api/library").json()
        assert len(rows) == 2 and str(tmp_path) not in str(rows)
        for row in rows:
            preview = client.get("/api/preview/" + row["id"])
            assert preview.headers["content-type"] == "image/jpeg"
            if not row["images"]:
                assert preview.headers["x-pages"] == "2"
                assert (
                    client.get("/api/preview/" + row["id"] + "?page=3").status_code
                    == 400
                )
        assert client.get("/api/preview/missing").status_code == 404
        assert (
            client.post("/api/search", json={"text": "vision"}).json()[0]["page"] == 1
        )
        assert (
            client.post("/api/agent", json={"text": "把 a.pdf 移到 CV"}).status_code
            == 400
        )
        assert source.exists()


def test_workspace_actions(tmp_path, run, monkeypatch):
    """覆盖浏览器导入、确认失效、跨模型隔离及引用回跳。"""
    from uuid import uuid4

    from fastapi.testclient import TestClient

    from src.llm import PROVIDERS
    from src.llm.base import Completion
    from src.web.server import create_app

    calls = []

    class Stub:
        def generate(self, system, data, max_tokens):
            calls.append(data)
            return Completion(
                {"claims": [{"id": 1, "quote": "vision model", "text": "视觉模型"}]}
            )

    monkeypatch.setitem(PROVIDERS, "stub", Stub)
    root = tmp_path / "library"
    api = create_app(cli.library, root=root, db=tmp_path / "db")
    pdf = paper(tmp_path / "a.pdf", "We propose a vision model for dogs.")
    with TestClient(api, base_url="http://127.0.0.1:8765") as c:
        assert (
            c.post("/api/import?name=a.pdf", content=pdf.read_bytes()).status_code
            == 403
        )
        c.headers["X-Zhiyu"] = "workspace"
        for name in ("../a.pdf", "a.exe"):
            assert (
                c.post(
                    "/api/import", params={"name": name}, content=pdf.read_bytes()
                ).status_code
                == 400
            )
        assert (
            c.post("/api/import?name=a.pdf", content=pdf.read_bytes()).json()["name"]
            == "a.pdf"
        )
        assert (
            c.post("/api/import?name=a.pdf", content=pdf.read_bytes()).json()["name"]
            is None
        )
        item = c.get("/api/library").json()[0]
        body = {"id": item["id"], "folder": "CV"}
        assert c.post("/api/moves", json={**body, "folder": ".."}).status_code == 400

        def prepare():
            return "/api/moves/" + c.post("/api/moves", json=body).json()["token"]

        url = prepare()
        assert not c.post(url).json()["moved"]
        assert c.post(url + "?confirm=true").status_code == 409
        src = root / "papers/a.pdf"
        url = prepare()
        src.write_bytes(b"changed")
        assert c.post(url + "?confirm=true").status_code == 400
        src.write_bytes(pdf.read_bytes())
        assert c.post(prepare() + "?confirm=true").json()["moved"]
        assert (root / "papers/CV/a.pdf").exists() and not src.exists() and pdf.exists()
        chat = {"session": str(uuid4()), "text": "vision"}
        assert c.post("/api/chat", json=chat).json()[0]["id"] == item["id"]
        chat["provider"] = "stub"
        assert c.post("/api/chat", json=chat).status_code == 403
        chat["consent"] = True
        for _ in range(2):
            assert c.post("/api/chat", json=chat).json()[0]["page"] == 1
        assert (
            "history" not in calls[0] and calls[1]["history"][0]["answer"] == "视觉模型"
        )
        assert len(c.post("/api/history", json=chat).json()) == 2
        c.post("/api/clear", json=chat)
        assert c.post("/api/history", json=chat).json() == []


def test_background_tasks(tmp_path, run):
    """通过真实 HTTP 路由验证四种离线任务、云端权限和会话隔离。"""
    from time import sleep
    from uuid import uuid4

    from fastapi.testclient import TestClient

    from src.web.server import create_app

    for i, color in enumerate(["red", "blue"]):
        Image.new("RGB", (16, 16), color).save(tmp_path / f"{color}.png")
        paper(tmp_path / f"{i}.pdf", f"We propose a vision model for {color} images.")
    run("index_papers", tmp_path)
    run("index_images", tmp_path)
    owner = {"session": str(uuid4())}
    with TestClient(
        create_app(cli.library),
        base_url="http://127.0.0.1:8765",
        headers={"X-Zhiyu": "workspace"},
    ) as c:
        rows = c.get("/api/library").json()
        red = next(r["id"] for r in rows if r["name"] == "red.png")
        papers = [r["id"] for r in rows if not r["images"]]

        def submit(**payload):
            result = c.post("/api/jobs/submit", json={**owner, **payload})
            assert result.status_code == 202, result.text
            key = result.json()["id"]
            for _ in range(200):
                job = next(
                    j
                    for j in c.post("/api/jobs/list", json=owner).json()
                    if j["id"] == key
                )
                if job["status"] not in {"queued", "running"}:
                    assert job["status"] == "done", job
                    return job["result"]
                sleep(0.01)
            pytest.fail("任务未完成")

        assert submit(kind="similar", ids=[red])["matches"][0]["name"] == "blue.png"
        assert (
            "red  1.0000"
            in submit(kind="vision", ids=[red], text="color?", choices="red,blue")[
                "answer"
            ]
        )
        assert len(submit(kind="compare", ids=papers, text="vision")["references"]) == 2
        assert "主题综述" in submit(kind="review", text="vision")["markdown"]
        assert c.post("/api/jobs/list", json={"session": str(uuid4())}).json() == []
        assert (
            c.post(
                "/api/jobs/submit",
                json={
                    **owner,
                    "kind": "vision",
                    "ids": [red],
                    "text": "color?",
                    "provider": "deepseek",
                },
            ).status_code
            == 403
        )
        assert (
            c.post(
                "/api/jobs/submit",
                json={
                    **owner,
                    "kind": "compare",
                    "ids": papers[:1] * 2,
                    "text": "vision",
                },
            ).status_code
            == 400
        )


def test_task_cancellation():
    """用事件阻塞首个任务，确认排队任务可以撤回且不会越权执行。"""
    from threading import Event

    from src.services.jobs import Jobs

    start, release = Event(), Event()
    jobs = Jobs(2)

    def running():
        start.set()
        release.wait(5)
        return {}

    try:
        key = jobs.submit("one", "任务一", running)
        assert start.wait(2)
        pending = jobs.submit("one", "任务二", lambda: pytest.fail("不应执行"))
        assert not jobs.remove("one", key) and not jobs.remove("other", pending)
        with pytest.raises(ValueError):
            jobs.submit("one", "任务三", dict)
        assert jobs.remove("one", pending)
        assert jobs.list_for("one")[0]["status"] == "cancelled"
    finally:
        release.set()
        jobs.shutdown()


def test_catalog_notes(tmp_path, run):
    """跨重启与归档保留个人标注，切换检索模式不影响文件身份。"""
    from fastapi.testclient import TestClient

    from src.web.server import create_app

    paper(tmp_path / "test.pdf", "We propose a vision algorithm.")
    run("index_papers", tmp_path)

    def client():
        return TestClient(
            create_app(cli.library, db=tmp_path / "notes"),
            base_url="http://127.0.0.1",
            headers={"X-Zhiyu": "workspace"},
        )

    with client() as c:
        key = c.get("/api/library").json()[0]["id"]
        assert c.post(
            "/api/annotation/" + key,
            json={"title": "标题", "favorite": True, "notes": "正文"},
        ).is_success
        assert (
            c.post(
                "/api/search", json={"text": "vision", "mode": "bm25", "limit": None}
            ).json()[0]["id"]
            == key
        )
        plan = c.post("/api/moves", json={"id": key, "folder": "CV"}).json()
        assert c.post("/api/moves/" + plan["token"] + "?confirm=true").is_success
    with client() as c:
        row = c.get("/api/library").json()[0]
        assert (row["id"], row["notes"], row["favorite"], row["folder"]) == (
            key,
            "正文",
            True,
            "CV",
        )


def test_batch_undo(tmp_path, run):
    """批量分类先预览，内容变化时拒绝移动，撤销不覆盖已存在文件。"""
    from fastapi.testclient import TestClient

    from src.web.server import create_app

    a = paper(tmp_path / "a.pdf", "We propose a vision algorithm.")
    b = paper(tmp_path / "b.pdf", "We propose a text model.")
    run("index_papers", tmp_path)
    with TestClient(
        create_app(cli.library, db=tmp_path / "db"),
        base_url="http://127.0.0.1",
        headers={"X-Zhiyu": "workspace"},
    ) as c:
        ids = [item["id"] for item in c.get("/api/library").json()]
        assert (
            c.post(
                "/api/organize/preview", json={"ids": ids, "topics": "../bad"}
            ).status_code
            == 400
        )
        plan = c.post(
            "/api/organize/preview", json={"ids": ids, "topics": "CV,NLP"}
        ).json()
        assert a.exists() and b.exists() and len(plan["rows"]) == 2
        b.write_bytes(b"changed")
        url = "/api/organize/apply/" + plan["token"]
        result = c.post(url, json={"ids": ids}).json()
        assert result["failed"] == ["b.pdf"] and not a.exists()
        assert c.post(url, json={"ids": ids}).status_code == 409
        undo = "/api/organize/undo/" + result["done"][0]
        a.write_bytes(b"occupied")
        assert c.post(undo).status_code == 400
        assert a.read_bytes() == b"occupied"
        a.unlink()
        assert c.post(undo).is_success and a.exists()
        assert c.post(undo).status_code == 409


def test_course_direct_import(tmp_path, run):
    """从空索引直接归档，预览不建库，实际归档后即可检索最终路径。"""
    root = tmp_path / "inbox"
    root.mkdir()
    a = paper(root / "first.pdf", "computer vision")
    b = paper(root / "second.pdf", "language models")
    topics = ["--topics", "CV,NLP"]
    run("add_paper", a, *topics, "--dry-run")
    assert a.exists() and "文件 0，" in run("index_status")
    run("add_paper", a, *topics)
    assert run("search_paper", "vision", "--files-only").strip() == str(
        root / "CV" / a.name
    )
    run("organize_papers", root, *topics)
    assert run("search_paper", "language", "--files-only", "-k", 1).strip() == str(
        root / "NLP" / b.name
    )
    run("organize_papers", root, *topics)
    assert "文件 2，分块 2，失效路径 0" in run("index_status")
    third = paper(root / "third.pdf", "third language model")
    run("add_paper", third, *topics, "--no-index")
    assert (root / "NLP" / third.name).exists() and "文件 2，" in run("index_status")
