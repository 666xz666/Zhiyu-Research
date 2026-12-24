"""通过固定 HTTPS 地址调用 DeepSeek，禁止使用响应内容拼接路径。"""

import json

import httpx

from src.config.secrets import deepseek_key
from src.llm.base import Completion, LLMError

MODEL = "deepseek-flash"
URL = "https://api.deepseek.com/chat/completions"


class DeepSeekClient:
    """固定端点的结构化输出客户端。只向调用方暴露解析后的对象和用量。"""

    def __init__(self) -> None:
        self._key = deepseek_key()

    def generate(self, system: str, data: dict, max_tokens: int) -> Completion:
        """请求单个 JSON 对象，拒绝被截断的输出。

        Args:
            system: 由应用定义的系统指令。
            data: 必须经过调用方筛选的业务字段。
            max_tokens: 输出预算。
        Returns:
            经过基础类型检查的对象，业务字段由上层验证。
        """

        payload = {
            "model": MODEL,
            "thinking": {"type": "disabled"},
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": system,
                },
                {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
            ],
        }
        try:
            response = httpx.post(
                URL,
                headers={"Authorization": f"Bearer {self._key}"},
                json=payload,
                timeout=30,
                follow_redirects=False,
                trust_env=False,
            )
        except httpx.HTTPError:
            raise LLMError("DeepSeek 网络连接失败或超时") from None
        if response.status_code != 200:
            raise LLMError(f"DeepSeek 请求失败（HTTP {response.status_code}）")
        try:
            body = response.json()
            choice = body["choices"][0]
            # 仅保留计量字段，避免评测日志携带提示词、摘要或鉴权信息。
            usage = body.get("usage") or {}
            counts = {
                k: usage[k]
                for k in (
                    "prompt_tokens",
                    "completion_tokens",
                    "prompt_cache_hit_tokens",
                    "prompt_cache_miss_tokens",
                )
                if type(usage.get(k)) is int
            }
            result = json.loads(choice["message"]["content"])
            if choice["finish_reason"] == "stop" and isinstance(result, dict):
                return Completion(result, counts)
        except (KeyError, IndexError, TypeError, ValueError, AttributeError):
            pass
        raise LLMError("DeepSeek 返回无效的结构化响应")
