"""LLM 基础设施包：模型工厂、错误体系、调用元数据与统一调用包装。

业务模块统一从 ``app.llm`` 导入，不再直接依赖 ``app.common`` 下的旧模块。
"""

from app.llm.call import LLMCallResult, run_llm_call
from app.llm.errors import (
    LLMConfigError,
    LLMProviderAuthError,
    LLMProviderBadRequestError,
    LLMProviderConnectionError,
    LLMProviderError,
    LLMProviderHTTPError,
    LLMProviderRateLimitError,
    LLMProviderResponseParseError,
    LLMProviderTimeoutError,
    translate_llm_exception,
)
from app.llm.factory import clear_llm_cache, create_chat_model, resolve_llm_target
from app.llm.meta import (
    LLMCallMeta,
    LLMUsage,
    build_call_meta,
    extract_finish_reason,
    extract_request_id,
    extract_usage,
)

__all__ = [
    "LLMConfigError",
    "LLMProviderError",
    "LLMProviderTimeoutError",
    "LLMProviderHTTPError",
    "LLMProviderAuthError",
    "LLMProviderRateLimitError",
    "LLMProviderBadRequestError",
    "LLMProviderConnectionError",
    "LLMProviderResponseParseError",
    "translate_llm_exception",
    "create_chat_model",
    "clear_llm_cache",
    "resolve_llm_target",
    "LLMUsage",
    "LLMCallMeta",
    "extract_usage",
    "extract_finish_reason",
    "extract_request_id",
    "build_call_meta",
    "LLMCallResult",
    "run_llm_call",
]
