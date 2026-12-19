"""业务异常定义。

每个异常携带对外契约所需的 HTTP 状态码、业务码与默认文案；
LLMConfigError 仅由模型工厂抛出，HTTP 错误码由调用方业务卡决定。
"""


class AppError(Exception):
    """业务异常基类。"""

    status_code: int = 500
    code: int = 5000
    default_message: str = "服务器内部错误，请稍后重试"

    def __init__(self, message: str | None = None) -> None:
        self.message = message if message is not None else self.default_message
        super().__init__(self.message)


class LLMConfigError(AppError):
    """模型工厂配置错误（未知 provider/model、缺少密钥或 base_url 等）。"""

    status_code = 500
    code = 5000
    default_message = "模型配置错误"


__all__ = ["AppError", "LLMConfigError"]
