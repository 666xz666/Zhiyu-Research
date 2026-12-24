"""仅在后端选择模型服务，凭据与会话身份分开。"""

import os
from hashlib import sha256
from urllib.parse import urlsplit

from src.llm.chat_completions import ChatCompletions


def configured_provider(name: str = "agent") -> str:
    """把界面传入的逻辑名称解析为注册项，配置错误时禁止隐式回退。"""
    if name != "agent":
        return name
    return os.getenv("MULTIMODAL_LLM_PROVIDER", "deepseek").strip()


def history_key(name: str | None) -> str | None:
    """兼容端点按地址和模型隔离历史，保留内置提供方原有会话。"""
    if name is None:
        return None
    provider = configured_provider(name)
    if provider != "compatible":
        return provider
    address, model = _settings()
    return "compatible-" + sha256((address + "\n" + model).encode()).hexdigest()


def _settings() -> tuple[str, str]:
    """从受信任的进程配置读取 API 基址和模型名。"""
    return (
        os.getenv("MULTIMODAL_LLM_BASE_URL", "").strip().rstrip("/"),
        os.getenv("MULTIMODAL_LLM_MODEL", "").strip(),
    )


def compatible_client() -> ChatCompletions:
    """创建兼容客户端，公网只允许 HTTPS，回环服务允许无密钥 HTTP。"""
    address, model = _settings()
    key = os.getenv("MULTIMODAL_LLM_API_KEY", "").strip()
    return endpoint(address, model, key)


def endpoint(address: str, model: str, key: str) -> ChatCompletions:
    """校验完整服务配置，严禁将环境凭据自动带到自定义地址。"""
    url = urlsplit(address)
    local = url.hostname in {"localhost", "127.0.0.1", "::1"}
    if (
        "\\" in address
        or not model
        or not url.hostname
        or url.username is not None
        or url.query
        or url.fragment
        or (url.scheme != "https" and not (local and url.scheme == "http"))
    ):
        raise ValueError("请配置模型名称和有效的 HTTPS 接口基址，本机服务可使用 HTTP")
    if (not local and not key) or (
        key and (not key.isascii() or not key.isprintable())
    ):
        raise ValueError("请检查 MULTIMODAL_LLM_API_KEY")
    return ChatCompletions(address + "/chat/completions", model, key)
