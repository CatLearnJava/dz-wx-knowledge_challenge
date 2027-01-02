"""出题接口契约模型"""

from typing import Literal

from pydantic import BaseModel, Field


class QuestionOption(BaseModel):
    key: str = Field(description="选项标识，如 A、B、C、D")
    text: str = Field(description="选项文本")


class Question(BaseModel):
    id: str = Field(description="题目编号，如 q1")
    type: Literal["single", "multiple", "judge"] = Field(description="题型")
    stem: str = Field(description="题干")
    options: list[QuestionOption] = Field(description="选项列表")
    answer: list[str] = Field(description="正确答案的 key 列表")
    explanation: str = Field(description="详细讲解")
    knowledge_point: str = Field(description="知识点标签")
    difficulty: Literal["easy", "medium", "hard"] = Field(description="难度")
    image_url: str | None = Field(
        default=None, description="AI 生成的题目配图 URL（可选）"
    )
    image_failed: bool = Field(
        default=False,
        description="AI 配图是否生成失败（开启配图且该题尝试生图失败时为 true，前端展示默认失败占位图）",
    )


class AnswerRecord(BaseModel):
    """单题答题记录（闯关页本地判分后上报给报告接口）。"""

    question_id: str = Field(description="题目编号")
    selected_answers: list[str] = Field(description="用户选择的选项 key 列表")
    is_correct: bool = Field(description="是否答对")
    duration_ms: int = Field(ge=0, description="作答耗时（毫秒）")


class QuizGenerateRequest(BaseModel):
    user_input: str = Field(
        min_length=1,
        max_length=2000,
        description="用户输入的学习内容",
    )
    question_count: int = Field(default=5, ge=3, le=10, description="题目数量")
    difficulty: Literal["easy", "medium", "hard", "mixed"] = Field(
        default="mixed", description="难度"
    )
    doc_id: str | None = Field(
        default=None, description="可选，指定基于某篇知识库文档出题（需登录且文档 ready）"
    )
    use_web_search: bool = Field(
        default=False,
        description="仅在 doc_id 非空时生效：知识库为主，是否额外调用联网搜索作为补充",
    )
    generate_images: bool = Field(
        default=False, description="是否为每道题目生成配图"
    )


class QuizGenerateResponse(BaseModel):
    quiz_id: str
    title: str
    summary: str
    questions: list[Question]
    image_notice: str | None = Field(
        default=None,
        description="配图相关的提示信息（如未登录/额度已用完/部分题目未配图等），无异常时为 None",
    )


class QuizTaskCreateResponse(BaseModel):
    """异步出题任务创建响应（对齐原项目契约）。"""

    task_id: str


class QuizTaskStatusResponse(BaseModel):
    """异步出题任务轮询响应（在原项目契约上追加 progress_message 可选阶段提示）。"""

    task_id: str
    status: Literal["pending", "running", "completed", "failed"]
    result: QuizGenerateResponse | None = None
    error_message: str | None = None
    progress_message: str | None = Field(
        default=None,
        description=(
            "任务进行中的阶段提示（如联网搜索降级、模型出题重试），"
            "仅 pending/running 且存在阶段事件时有值，供前端按钮展示"
        ),
    )
