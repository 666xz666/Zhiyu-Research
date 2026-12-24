"""按需获取固定版本模型，镜像与原站均使用同一组校验值。"""

import hashlib
import os
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile

from src.config import MODELS

REPOS = {
    "ranker": (
        "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1",
        "1427fd652930e4ba29e8149678df786c240d8825",
    ),
    "bge": ("Xenova/bge-m3", "4de13258303883538bd53b696b452bf8099f0858"),
    "siglip": (
        "onnx-community/siglip2-base-patch16-224-ONNX",
        "dedd1e35000301332db9d8d769b3c0f9d5af72ad",
    ),
}

# 对应固定提交的 LFS SHA-256，防止镜像更新导致索引与查询使用不同权重。
DIGESTS = {
    (
        "ranker",
        "model_qint8_arm64.onnx",
    ): "1825907d6c1a9001ff78124780bbde20a614a8c3df3b63409cf3c72c6fe5c8b4",
    (
        "ranker",
        "tokenizer.json",
    ): "62c24cdc13d4c9952d63718d6c9fa4c287974249e16b7ade6d5a85e7bbb75626",
    (
        "bge",
        "model_quantized.onnx",
    ): "0826f8c1ab9edf1801db86c61919d4d108e8bfc0b809ec823ad366882ff0b77d",
    (
        "bge",
        "tokenizer.json",
    ): "6710678b12670bc442b99edc952c4d996ae309a7020c1fa0096dd245c2faf790",
    (
        "siglip",
        "vision_model_quantized.onnx",
    ): "5f2b401c1a4fc095702a5d45348e17ad46c4f87064085365b43c6e8eaa5c0070",
    (
        "siglip",
        "text_model_quantized.onnx",
    ): "3a0603d3a00c05a80a6ded4743c16aaac7b1e62cdcc7e362e7ce418659b96400",
    (
        "siglip",
        "tokenizer.json",
    ): "cb9140fae3ac5122c972d37adf83e1248471a38147ad76f8215c8872c6fd8322",
}


def verify(path: Path, digest: str) -> None:
    """流式校验单个文件，避免将整个权重读入内存。"""
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError(f"模型文件校验失败，请移走不完整文件后重试：{path}")


@lru_cache
def asset(kind: str, name: str) -> Path:
    """优先读取本地缓存，其次使用 ModelScope 镜像和固定版本原站。"""
    return obtain(MODELS, kind, name)


def obtain(
    root: Path,
    kind: str,
    name: str,
    source: str = "auto",
    progress: Callable[[int, int], None] | None = None,
) -> Path:
    """获取并核验单个固定版本文件，下载完成前不覆盖目标。

    Args:
        root: 受管模型目录。
        kind: 模型标识。
        name: 清单中的文件名。
        source: 自动、镜像或原站。
        progress: 接收已下载和总字节数，无长度时总数为零。
    Returns:
        已验证的文件路径。
    """
    import httpx

    path = root / kind / name
    digest = DIGESTS[kind, name]
    if path.is_file():
        verify(path, digest)
        return path
    if os.getenv("HF_HUB_OFFLINE") == "1":
        raise FileNotFoundError(f"离线模式缺少模型文件 {path}")
    repo, revision = REPOS[kind]
    filename = "onnx/" + name if name.endswith(".onnx") else name
    endpoint = os.getenv("HF_ENDPOINT", "https://huggingface.co").rstrip("/")
    urls = [
        f"https://modelscope.cn/models/{repo}/resolve/master/{filename}",
        f"{endpoint}/{repo}/resolve/{revision}/{filename}",
    ]
    if source != "auto":
        urls = [urls[{"modelscope": 0, "huggingface": 1}[source]]]
    path.parent.mkdir(parents=True, exist_ok=True)
    errors = []
    for url in urls:
        # 每个进程使用独立临时文件，校验通过后再原子替换。
        with NamedTemporaryFile(
            dir=path.parent, delete=False, suffix=".part"
        ) as output:
            temp = Path(output.name)
        try:
            with httpx.stream(
                "GET", url, follow_redirects=True, timeout=90
            ) as response:
                response.raise_for_status()
                size = int(response.headers.get("Content-Length", 0))
                with temp.open("wb") as output:
                    for chunk in response.iter_bytes():
                        output.write(chunk)
                        if progress:
                            progress(output.tell(), size)
            verify(temp, digest)
            temp.replace(path)
            return path
        except (httpx.HTTPError, ValueError) as exc:
            errors.append(str(exc))
        finally:
            temp.unlink(missing_ok=True)
    raise RuntimeError(f"无法下载 {name}，{'；'.join(errors)}")
