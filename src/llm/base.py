"""语言模型契约，只描述结构化输入输出，不依赖网络库和具体供应商。"""

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class Completion:
    """单次生成的 JSON 对象与用量，避免共享客户端的跨请求状态。"""

    data: dict
    usage: dict[str, int] = field(default_factory=dict)


class LLMError(RuntimeError):
    """客户端可安全显示的调用异常，禁止包含密钥、原文和响应体。"""


class LanguageModel(Protocol):
    """各提供方执行结构化生成的最小接口。"""

    def generate(self, system: str, data: dict, max_tokens: int) -> Completion:
        """生成一个完整的 JSON 对象，调用失败时抛出 LLMError。

        Args:
            system: 可信系统指令。
            data: 应用层筛选后的可序列化用户输入。
            max_tokens: 最大输出 token 数。
        Returns:
            结果对象与可选的标准化用量。
        """
        ...
