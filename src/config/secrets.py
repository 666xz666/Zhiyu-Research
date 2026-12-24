"""只在明确调用云端时加载指定服务的凭据。"""

import os
import re
import stat
from pathlib import Path


def deepseek_key() -> str:
    """优先使用进程环境变量，否则精确匹配私有文件中的 DeepSeek 分组。"""
    key = os.getenv("DEEPSEEK_API_KEY")
    if key is None:
        default = Path.home() / "Documents/Notes/Private/apikey_llm.txt"
        path = Path(os.getenv("MULTIMODAL_KEY_FILE", str(default))).expanduser()
        section = os.getenv("DEEPSEEK_PROFILE", "deepseek")
        if section not in {"deepseek", "deepseek-2"}:
            raise ValueError("不支持的 DeepSeek 凭据分组")
        try:
            with path.open(encoding="utf-8-sig") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or (
                    os.name == "posix"
                    and (info.st_uid != os.getuid() or info.st_mode & 0o077)
                ):
                    raise ValueError("密钥文件须归当前用户所有且仅所有者可访问")
                for line in stream:
                    if line.strip() == f"[{section}]":
                        endpoint = next(stream, "").strip().rstrip("/")
                        if endpoint not in {
                            "https://api.deepseek.com",
                            "https://api.deepseek.com/v1",
                        }:
                            raise ValueError("凭据分组的地址与 DeepSeek 官方域名不符")
                        key = next(stream, "").strip()
                        break
        except (OSError, UnicodeError):
            raise ValueError("无法读取密钥文件，请检查 MULTIMODAL_KEY_FILE") from None
    if not key or not re.fullmatch(r"sk-[A-Za-z0-9_-]+", key):
        raise ValueError("DeepSeek 凭据缺失或格式错误")
    return key
