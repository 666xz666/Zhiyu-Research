"""将不可信的助手答复转换为受限的 Markdown 展示片段。"""

from markdown_it import MarkdownIt

# 禁用原始 HTML，表格和删除线通过内置规则解析。
_parser = MarkdownIt("commonmark", {"html": False, "breaks": True}).enable(
    ["table", "strikethrough"]
)


def render_answer(text: str) -> str:
    """渲染答复，保留代码和排版，只允许显式访问网页链接。

    Args:
        text: 模型原文或历史文本。
    Returns:
        仅供回复正文使用的 HTML，数据库和模型上下文仍保留原文。
    """
    tokens = _parser.parse(text)
    for block in tokens:
        link_tag = "span"
        for token in block.children or ():
            if token.type == "image":
                token.type = "text"
            elif token.type == "link_open":
                url = token.attrGet("href") or ""
                if url.lower().startswith(("https://", "http://")):
                    link_tag = "a"
                    token.attrs = {
                        "href": url,
                        "target": "_blank",
                        "rel": "noopener noreferrer",
                    }
                else:
                    link_tag = "span"
                    token.attrs = {}
                token.tag = link_tag
            elif token.type == "link_close":
                token.tag = link_tag
    return _parser.renderer.render(tokens, _parser.options, {})
