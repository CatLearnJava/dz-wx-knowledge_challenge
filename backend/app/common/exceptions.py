"""业务异常定义。

每个异常携带对外契约所需的 HTTP 状态码、业务码与默认文案，
由 ``app.main`` 注册的统一异常处理器转换为 ``{code, message, data}`` 响应。
LLMConfigError 仅由模型工厂抛出；运行时 LLM 错误见 ``app.common.llm_errors``。
"""


class AppError(Exception):
    """业务异常基类。"""

    status_code: int = 500
    code: int = 5000
    default_message: str = "服务器内部错误，请稍后重试"

    def __init__(self, message: str | None = None) -> None:
        self.message = message if message is not None else self.default_message
        super().__init__(self.message)


class AuthenticationError(AppError):
    """鉴权失败：401 / 4010。"""

    status_code = 401
    code = 4010
    default_message = "未登录或登录已过期"


class ContentFilterError(AppError):
    """内容过滤异常：400 / 4000。"""

    status_code = 400
    code = 4000
    default_message = "输入内容包含敏感词，请修改后重试"


class KnowledgeBaseError(AppError):
    """知识库相关异常：400 / 4001。"""

    status_code = 400
    code = 4001
    default_message = "知识库操作失败"


class QuizGenerationError(AppError):
    """题库生成失败：500 / 5001。"""

    status_code = 500
    code = 5001
    default_message = "题库生成失败，请稍后重试"


class LLMConfigError(AppError):
    """模型工厂配置错误（未知 provider/model、缺少密钥或 base_url 等）。"""

    status_code = 500
    code = 5000
    default_message = "模型配置错误"


__all__ = [
    "AppError",
    "AuthenticationError",
    "ContentFilterError",
    "KnowledgeBaseError",
    "QuizGenerationError",
    "LLMConfigError",
]
