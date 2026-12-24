"""课程六接口黑盒验收，仅使用本地模型、样例副本和独立新索引。"""

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from src.config import ROOT


def digest(path: Path) -> bytes:
    """核对归档前后的文件内容，不依赖文件修改时间。"""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def verify(work: Path, data: Path) -> None:
    """从空索引运行真实命令，核对排名、页码、分类、文件内容和索引路径。

    Args:
        work: 新建的隔离工作目录。
        data: 包含课程论文与 COCO128 的根目录。
    """
    env = dict(
        os.environ,
        MULTIMODAL_INDEX=str(work / "index"),
        MULTIMODAL_HOME=str(work),
        MULTIMODAL_MODELS=os.getenv("MULTIMODAL_MODELS", str(ROOT / "models")),
        PYTHONUTF8="1",
    )
    inbox = work / "papers"
    inbox.mkdir()
    images = data / "coco128/images/train2017"
    expected = {"1512.03385.pdf": "CV", "1706.03762.pdf": "NLP", "1707.06347.pdf": "RL"}
    for name in expected:
        shutil.copyfile(data / "papers" / name, inbox / name)

    def run(*args):
        """所有命令经过根目录入口，保留原始 stdout 做路径断言。"""
        command = [sys.executable, str(ROOT / "main.py"), *map(str, args)]
        result = subprocess.run(
            command,
            cwd=work,
            env=env,
            stdout=subprocess.PIPE,
            encoding="utf8",
            check=True,
        )

        def compact(s):
            return s.replace(str(work) + os.sep, "").replace(str(ROOT) + os.sep, "")

        print("$ python main.py", compact(subprocess.list2cmdline(command[2:])))
        lines = compact(result.stdout).splitlines()
        print(
            "\n".join(
                lines
                if len(lines) <= 9
                else [*lines[:2], f"… 省略 {len(lines) - 4} 行 …", *lines[-2:]]
            ),
            flush=True,
        )
        return result.stdout

    def require(ok, detail):
        if not ok:
            raise RuntimeError(detail)

    run("index_papers", inbox)
    run("index_images", images)
    query = "残差网络如何缓解深层网络的退化？"
    hit = run("search_paper", query, "-k", 1)
    require(
        "1512.03385.pdf" in hit and "第 " in hit and " 页" in hit, "论文定位或页码异常"
    )
    image = run("search_image", "长颈鹿", "-k", 1, "--files-only").strip()
    require(
        Path(image).is_file()
        and Path(image).parent == images
        and Path(image).name in {"000000000072.jpg", "000000000144.jpg"},
        "图片首位未命中指定样例",
    )
    topics = ["--topics", "CV,NLP,RL"]
    resnet = inbox / "1512.03385.pdf"
    run("add_paper", resnet, *topics, "--dry-run")
    require(resnet.is_file() and not (inbox / "CV").exists(), "预览意外改动文件")
    run("add_paper", resnet, *topics)
    require((inbox / "CV" / resnet.name).is_file(), "单篇归档异常")
    run("organize_papers", inbox, *topics)
    final = {inbox / topic / name for name, topic in expected.items()}
    require(set(inbox.rglob("*.pdf")) == final, "批量分类路径异常")
    for path in final:
        require(digest(path) == digest(data / "papers" / path.name), "文件内容变化")
    hits = run("search_paper", query, "-k", 3, "--files-only").splitlines()
    require(
        len(hits) == 3 and set(map(Path, hits)) == final, "索引未同步或输出混入非路径"
    )
    require("文件 128，" in run("index_status", "--images"), "图片索引数量不符")
    require("失效路径 0" in run("index_status"), "存在失效索引")
    print("六个核心接口验收通过")


if __name__ == "__main__":
    root = ROOT / "tmp"
    root.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=root) as folder:
        verify(Path(folder).resolve(), ROOT / "data")
