"""内置服务的固定端点和专用参数。"""

from src.config.secrets import deepseek_key
from src.llm.chat_completions import ChatCompletions

MODEL = "deepseek-flash"
URL = "https://api.deepseek.com/chat/completions"


class DeepSeekClient(ChatCompletions):
    """从独立凭据分组读取密钥，仅发送至官方端点。"""

    def __init__(self) -> None:
        super().__init__(
            URL, MODEL, deepseek_key(), options={"thinking": {"type": "disabled"}}
        )
