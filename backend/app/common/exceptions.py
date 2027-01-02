"""业务异常定义。

每个异常携带对外契约所需的 HTTP 状态码、业务码与默认文案，
由 ``app.core.exception_handlers`` 注册的统一异常处理器转换为
``{code, message, data, trace_id}`` 响应。
LLM 配置错误见 ``app.llm.errors.LLMConfigError``，运行时错误见 ``app.llm.errors``。
"""

from enum import IntEnum


class ErrorCode(IntEnum):
    """统一业务错误码（沿用既有切片取值，避免前端契约变化）。"""

    SUCCESS = 0

    BAD_REQUEST = 4000
    KNOWLEDGE_BASE = 4001
    UNAUTHORIZED = 4010
    FORBIDDEN = 4030
    NOT_FOUND = 4040
    METHOD_NOT_ALLOWED = 4050
    CONFLICT = 4090
    VALIDATION_ERROR = 4220
    RATE_LIMITED = 4290

    INTERNAL_ERROR = 5000
    QUIZ_GENERATION_FAILED = 5001
    LLM_CALL_FAILED = 5002
    LLM_CONFIG_ERROR = 5003
    REPORT_GENERATION_FAILED = 5004


class AppError(Exception):
    """业务异常基类。"""

    status_code: int = 500
    code: int = int(ErrorCode.INTERNAL_ERROR)
    default_message: str = "服务器内部错误，请稍后重试"

    def __init__(self, message: str | None = None, data: object | None = None) -> None:
        self.message = message if message is not None else self.default_message
        self.data = data
        super().__init__(self.message)


class AuthenticationError(AppError):
    """鉴权失败：401 / 4010。"""

    status_code = 401
    code = int(ErrorCode.UNAUTHORIZED)
    default_message = "未登录或登录已过期"


class PermissionDeniedError(AppError):
    """权限不足：403 / 4030。"""

    status_code = 403
    code = int(ErrorCode.FORBIDDEN)
    default_message = "无权限访问"


class NotFoundError(AppError):
    """资源不存在：404 / 4040。"""

    status_code = 404
    code = int(ErrorCode.NOT_FOUND)
    default_message = "资源不存在"


class ConflictError(AppError):
    """请求冲突：409 / 4090（如幂等键被不同请求复用）。"""

    status_code = 409
    code = int(ErrorCode.CONFLICT)
    default_message = "请求冲突，请检查后重试"


class RateLimitError(AppError):
    """请求过于频繁或并发任务超限：429 / 4290。"""

    status_code = 429
    code = int(ErrorCode.RATE_LIMITED)
    default_message = "请求过于频繁，请稍后再试"


class ContentFilterError(AppError):
    """内容过滤异常：400 / 4000。"""

    status_code = 400
    code = int(ErrorCode.BAD_REQUEST)
    default_message = "输入内容包含敏感词，请修改后重试"


class BadRequestError(AppError):
    """通用请求参数错误：400 / 4000。"""

    status_code = 400
    code = int(ErrorCode.BAD_REQUEST)
    default_message = "请求参数错误"


class StorageError(AppError):
    """对象存储等文件服务异常：500 / 5000。"""

    status_code = 500
    code = int(ErrorCode.INTERNAL_ERROR)
    default_message = "文件存储服务异常，请稍后重试"


class KnowledgeBaseError(AppError):
    """知识库相关异常：400 / 4001。"""

    status_code = 400
    code = int(ErrorCode.KNOWLEDGE_BASE)
    default_message = "知识库操作失败"


class QuizGenerationError(AppError):
    """题库生成失败：500 / 5001。"""

    status_code = 500
    code = int(ErrorCode.QUIZ_GENERATION_FAILED)
    default_message = "题库生成失败，请稍后重试"


class ReportGenerationError(AppError):
    """报告生成失败：500 / 5004。"""

    status_code = 500
    code = int(ErrorCode.REPORT_GENERATION_FAILED)
    default_message = "报告生成失败，请稍后重试"


__all__ = [
    "ErrorCode",
    "AppError",
    "AuthenticationError",
    "PermissionDeniedError",
    "NotFoundError",
    "ConflictError",
    "RateLimitError",
    "ContentFilterError",
    "BadRequestError",
    "StorageError",
    "KnowledgeBaseError",
    "QuizGenerationError",
    "ReportGenerationError",
]
