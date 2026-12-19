"""基于关键词的内容安全过滤。

词表来自 ``Settings.blocked_keywords``（逗号分隔，可经环境变量覆盖），
默认沿用源项目的 11 个关键词；匹配语义同源项目：转小写后按子串判断。
"""

from app.core.config import get_settings


def get_blocked_keywords() -> list[str]:
    """解析配置中的敏感词表，忽略空项与首尾空白。"""
    raw = get_settings().blocked_keywords
    return [keyword.strip() for keyword in raw.split(",") if keyword.strip()]


def check_content(text: str) -> bool:
    """检查文本是否包含敏感词，返回 True 表示安全。"""
    text_lower = text.lower()
    return not any(keyword.lower() in text_lower for keyword in get_blocked_keywords())
