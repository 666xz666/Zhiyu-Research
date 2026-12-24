"""面向 Chat Completions 兼容接口的文本和图像适配器。"""

import base64
import json

import httpx

from src.llm.base import Completion, ImageInput, LLMError


class ChatCompletions:
    """共享消息封装和响应校验，供应商参数由受信任的客户端提供。"""

    def __init__(
        self, url: str, model: str, key: str, *, options: dict | None = None
    ) -> None:
        """构造客户端，端点与密钥不从浏览器请求中读取。"""
        self.url = url
        self.model = model
        self._key = key
        self.options = options or {}

    def generate(self, system: str, data: dict, max_tokens: int) -> Completion:
        """请求单个 JSON 对象，拒绝被截断的输出。

        Args:
            system: 由应用定义的系统指令。
            data: 必须经过调用方筛选的业务字段。
            max_tokens: 输出预算。
        Returns:
            经过基础类型检查的对象，业务字段由上层验证。
        """

        return self._request(system, json.dumps(data, ensure_ascii=False), max_tokens)

    def generate_visual(
        self, system: str, data: dict, images: tuple[ImageInput, ...], max_tokens: int
    ) -> Completion:
        """把通用图片转换为供应商的内联图片格式。

        Args:
            system: 系统指令。
            data: 任务输入。
            images: 本地处理后的图像。
            max_tokens: 输出预算。
        Returns:
            结构化生成结果。
        """
        if not images or any(
            i.mime_type not in {"image/jpeg", "image/png"} for i in images
        ):
            raise LLMError("需要 JPEG 或 PNG 图像")
        parts = []
        for image in images:
            encoded = base64.b64encode(image.content).decode("ascii")
            parts.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{image.mime_type};base64,{encoded}"},
                }
            )
        parts.append({"type": "text", "text": json.dumps(data, ensure_ascii=False)})
        return self._request(system, parts, max_tokens)

    def _request(
        self, system: str, content: str | list[dict], max_tokens: int
    ) -> Completion:
        """统一处理两类请求的鉴权、错误脱敏和 JSON 解码。"""
        payload = {
            "model": self.model,
            **self.options,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": system,
                },
                {"role": "user", "content": content},
            ],
        }
        try:
            response = httpx.post(
                self.url,
                headers={"Authorization": f"Bearer {self._key}"} if self._key else {},
                json=payload,
                timeout=30,
                follow_redirects=False,
                trust_env=False,
            )
        except httpx.HTTPError:
            raise LLMError("模型服务网络连接失败或超时") from None
        if response.status_code != 200:
            raise LLMError(f"模型服务请求失败（HTTP {response.status_code}）")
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
        raise LLMError("模型服务返回无效的结构化响应")
