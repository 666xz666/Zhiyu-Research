"""语言模型工厂。仅注册受信任的构造函数，选择提供方时才读取其凭据。"""

from collections.abc import Callable

from src.llm.base import LanguageModel, VisionModel
from src.llm.deepseek import DeepSeekClient
from src.llm.settings import compatible_client

PROVIDERS: dict[str, Callable[[], LanguageModel | VisionModel]] = {
    "deepseek": DeepSeekClient,
    "compatible": compatible_client,
}


class CapabilityError(ValueError):
    """选定的提供方无法完成指定类型的任务。"""


def _client(name: str) -> LanguageModel | VisionModel:
    """按显式名称创建模型，未知名称无回退行为。

    Args:
        name: 本地注册的提供方名称。
    Returns:
        已注册的独立客户端。
    """
    factory = PROVIDERS.get(name)
    if factory is None:
        raise ValueError("可选模型提供方为 " + ", ".join(sorted(PROVIDERS)))
    return factory()


def create_provider(name: str) -> LanguageModel:
    """按名称创建文本客户端，调用前检查文本能力。"""
    client = _client(name)
    if not isinstance(client, LanguageModel):
        raise CapabilityError("提供方不支持文本生成")
    return client


def create_vision_provider(name: str) -> VisionModel:
    """按名称创建视觉客户端，缺少能力时禁止回退至其他服务。"""
    client = _client(name)
    if not isinstance(client, VisionModel):
        raise CapabilityError("提供方不支持图像输入")
    return client
