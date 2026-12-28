"""百炼 Embedding 模型封装（OpenAI 兼容接口）。"""

from __future__ import annotations

from functools import lru_cache

from langchain_openai import OpenAIEmbeddings

from app.core.config import get_settings


@lru_cache
def get_embeddings() -> OpenAIEmbeddings:
    """获取 text-embedding-v4 实例。

    check_embedding_ctx_length=False：禁用 langchain_openai 默认的 tiktoken 分词并发送
    token id 数组的行为，否则 DashScope 兼容端点会报 "contents is neither str nor list of str"。
    chunk_size=10：适配百炼单次请求批量上限，分块较多时 SDK 自动分批发送。
    """
    settings = get_settings()
    return OpenAIEmbeddings(
        model=settings.dashscope_embedding_model,
        base_url=settings.dashscope_base_url,
        api_key=settings.dashscope_api_key,
        check_embedding_ctx_length=False,
        chunk_size=10,
    )
