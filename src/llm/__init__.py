"""语言模型工厂。仅注册受信任的构造函数，选择提供方时才读取其凭据。"""

from collections.abc import Callable

from src.llm.base import LanguageModel
from src.llm.deepseek import DeepSeekClient

PROVIDERS: dict[str, Callable[[], LanguageModel]] = {"deepseek": DeepSeekClient}


def create_provider(name: str) -> LanguageModel:
    """按显式名称创建模型，未知名称无回退行为。

    Args:
        name: 本地注册的提供方名称。
    Returns:
        满足 LanguageModel 接口的独立客户端。
    """
    factory = PROVIDERS.get(name)
    if factory is None:
        raise ValueError("可选模型提供方为 " + ", ".join(sorted(PROVIDERS)))
    return factory()
