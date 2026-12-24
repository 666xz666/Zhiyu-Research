"""使用模拟响应验证凭据隔离、出站数据限制与归档边界。"""

import json
import os

import httpx
import pytest

from src.config.secrets import deepseek_key
from src.llm import create_provider
from src.services.topics import TopicClassifier


def test_profile(tmp_path, monkeypatch):
    path = tmp_path / "keys"
    path.write_text(
        "[deepseek-2]\nhttps://api.deepseek.com/v1\nsk-secondary\n[deepseek]\nhttps://api.deepseek.com/v1\nsk-primary\n"
    )
    path.chmod(0o600)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("DEEPSEEK_PROFILE", raising=False)
    monkeypatch.setenv("MULTIMODAL_KEY_FILE", str(path))
    assert deepseek_key() == "sk-primary"
    monkeypatch.setenv("DEEPSEEK_PROFILE", "deepseek-2")
    assert deepseek_key() == "sk-secondary"
    path.write_text("[deepseek-2]\nhttps://example.org\nsk-other")
    with pytest.raises(ValueError, match="域名"):
        deepseek_key()
    if os.name == "posix":
        path.chmod(0o644)
        with pytest.raises(ValueError, match="所有者"):
            deepseek_key()


@pytest.mark.parametrize("value", [-1, 2, True, "../bad", None, 1])
def test_topic_validation(value, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-placeholder")

    def post(url, **kwargs):
        assert url == "https://api.deepseek.com/chat/completions"
        assert kwargs["follow_redirects"] is False
        assert kwargs["trust_env"] is False
        data = json.loads(kwargs["json"]["messages"][1]["content"])
        assert data == {"topics": ["CV", "NLP"], "excerpt": "x" * 1000}
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": json.dumps({"index": value})},
                    }
                ]
            },
        )

    monkeypatch.setattr(httpx, "post", post)
    client = TopicClassifier(["CV", "NLP"], create_provider("deepseek"))
    if type(value) is int and value == 1:
        assert client.choose("x" * 2000) == "NLP"
    else:
        with pytest.raises(RuntimeError):
            client.choose("x" * 2000)
