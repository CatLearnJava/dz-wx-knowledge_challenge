"""出题 LLM 调用：ChatOpenAI 工厂、prompt 与结构化输出。"""

from functools import lru_cache

from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI

from app.core.config import get_settings
from app.core.logging import get_logger
from app.modules.quiz.llm_output_schemas import QuizOutput

logger = get_logger(__name__)

QUIZ_SYSTEM_PROMPT = (
    "你是一名专业的 AI 学习教练。请根据用户提供的学习内容设计闯关答题题目，"
    "必须通过提供的工具返回结构化结果，严格遵循工具定义的字段要求，"
    "不要输出任何与工具调用无关的内容。"
)

QUIZ_HUMAN_PROMPT = """请根据用户提供的学习内容生成一组用于小程序闯关答题的题目。

要求：
1. 题目总数为 {question_count} 题。
2. 题型包含：单选题(single)、多选题(multiple)、判断题(judge)，比例大致为 3:1:1。
3. 每道题必须包含：题目编号(id)、题型(type)、题干(stem)、选项(options)、正确答案(answer)、详细讲解(explanation)、知识点标签(knowledge_point)、难度(difficulty)。
4. 讲解必须适合初学者阅读，避免过度学术化。
5. 如果用户输入内容过短，可以基于常识进行合理补充，但不要偏离主题。
6. 难度要求：{difficulty}。
7. 判断题选项固定为 A 正确、B 错误。
8. 多选题的正确答案至少 2 个。
9. difficulty 只能取值 easy、medium、hard。

用户学习内容如下：
{user_input}"""


@lru_cache
def get_chat_model(temperature: float = 0.4) -> ChatOpenAI:
    settings = get_settings()
    return ChatOpenAI(
        model=settings.deepseek_model,
        base_url=settings.deepseek_base_url,
        api_key=settings.deepseek_api_key,
        temperature=temperature,
        max_tokens=4096,
    )


async def generate_quiz(
    user_input: str,
    question_count: int = 5,
    difficulty: str = "mixed",
) -> QuizOutput:
    """调用 LLM 生成结构化题目；失败时向上抛出原始异常，由 service 统一包装。"""
    # 显式指定 function_calling：LangChain 默认的 json_schema 走 OpenAI Structured Outputs API，
    # DeepSeek 不支持；function_calling 走 OpenAI 兼容的工具调用协议
    structured_llm = get_chat_model(temperature=0.4).with_structured_output(
        QuizOutput, method="function_calling"
    )
    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", QUIZ_SYSTEM_PROMPT),
            ("human", QUIZ_HUMAN_PROMPT),
        ]
    )
    chain = prompt | structured_llm
    result = await chain.ainvoke(
        {
            "user_input": user_input,
            "question_count": question_count,
            "difficulty": difficulty,
        }
    )
    logger.info("出题 LLM 返回成功：题目数=%s", len(result.questions))
    return result
