"""只读取 PDF 内嵌元数据与前两页的排版，不联网查询或填写虚构作者。"""

import re
from pathlib import Path

import pymupdf


def describe(path: Path) -> dict[str, str]:
    """从元数据或首页字号层次提取论文信息，无法识别的字段留空。

    Args:
        path: 本地 PDF 文件。
    Returns:
        标题、作者、摘要和 arXiv 标识，作者栏可能包含机构。
    """
    with pymupdf.open(path) as doc:
        info = doc.metadata or {}
        # 步骤1：禁用图片解码，按视觉行恢复标题，避免将页边 arXiv 水印当正文。
        lines = []
        for block in doc[0].get_text(
            "dict", flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
        )["blocks"]:
            for line in block.get("lines", []):
                if line["dir"][0] < 0.9:
                    continue
                spans = line["spans"]
                text = "".join(s["text"] for s in spans).strip()
                if text and spans:
                    lines.append((text, max(round(s["size"], 1) for s in spans)))
        blocks = [b[4].strip() for b in doc[0].get_text("blocks")]
        body = "\n".join(doc[i].get_text() for i in range(min(len(doc), 2)))
    # 步骤2：只在首页上方定位题名，排除正文的大号章节编号。
    header = lines[:20]
    top = max((size for text, size in header if len(text) > 4), default=0)
    title_lines = [
        i
        for i, (text, size) in enumerate(header)
        if size >= top - 0.4 and len(text) > 4
    ]
    title = info.get("title") or ""
    authors = info.get("author") or ""
    if title_lines:
        first = title_lines[0]
        last = first
        while last + 1 in title_lines:
            last += 1
        if not title or title.lower() in {"untitled", "anonymous"}:
            title = " ".join(t for t, _ in lines[first : last + 1])
        if not authors or "anonymous" in authors.lower():
            values = []
            for text, size in lines[last + 1 : last + 9]:
                if (
                    re.search(
                        r"abstract|https?://|\w@\w|^1\s+intro|^摘要",
                        text,
                        re.IGNORECASE,
                    )
                    or len(text) > 140
                ):
                    break
                if values and size < lines[last + 1][1] - 0.5:
                    break
                values.append(text)
            authors = " ".join(values)
    # 步骤3：摘要可能跨页，截断在首个引言标题或长度上限。
    match = re.search(r"(?im)^\s*(?:abstract\b|摘\s*要)\s*[:.：—-]*\s*", body)
    abstract = ""
    if match:
        text = re.split(
            r"(?im)^\s*(?:1[.\s]+)?(?:introduction|引言)\b", body[match.end() :], 1
        )[0]
        abstract = " ".join(text.split())[:2400]
    else:
        # 无摘要标题时，只接受引言前连续的长段落，排除长作者名单和机构。
        lead = []
        for block in blocks:
            if re.match(r"(?i)^(?:1[.\s]+)?introduction\b", block):
                break
            if (
                len(block) > 80
                and (block.startswith("We ") or block.count(",") < len(block) / 35)
                and "http" not in block
                and "Authors listed" not in block
            ):
                lead.append(block)
            elif lead and len(" ".join(lead)) > 300:
                break
            else:
                lead.clear()
        if len(" ".join(lead)) > 300:
            abstract = " ".join(" ".join(lead).split())[:2400]
    identifier = re.search(
        r"arxiv:\s*(\d{4}\.\d{4,5})", body, re.IGNORECASE
    ) or re.fullmatch(r"(\d{4}\.\d{4,5})(?:v\d+)?", path.stem)
    # 仅使用明确标注的出版线索，不以文件修改日期充当出版年份。
    doi = re.search(r"(?i)(?:doi:\s*|doi.org/)(10\.\d{4,9}/[^\s<>]+)", body[:2500])
    year = re.search(
        r"(?:©|Copyright|Published in)\s*(?:\(c\)\s*)?((?:19|20)\d{2})",
        body[:2500],
        re.IGNORECASE,
    )
    venue = re.search(
        r"(?im)^(?:published in|venue|journal)\s*[:：]\s*([^\n]{2,140})", body[:2500]
    )
    return {
        "year": year[1] if year else "",
        "doi": doi[1].rstrip(".,;") if doi else "",
        "venue": venue[1].strip() if venue else "",
        "title": title.strip() or path.stem,
        "authors": authors.strip(),
        "abstract": abstract,
        "arxiv": identifier[1] if identifier else "",
    }
