"""图像查询预处理独立于图像编码，不需要重新构建图片索引。"""

import re


def photo_prompt(query: str) -> str:
    """将中英文类别名扩展为固定的图片描述。

    Args:
        query: 短类别名称，含汉字时使用中文句式。
    Returns:
        SigLIP 2 的文本输入。
    """
    label = query.strip()
    if not label:
        raise ValueError("类别名不能为空")
    if re.search(r"[\u3400-\u9fff]", label):
        return f"一张{label}的照片"
    article = "an" if label[0].lower() in "aeiou" else "a"
    return f"a photo of {article} {label}"
