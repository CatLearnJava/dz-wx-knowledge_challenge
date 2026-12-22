"""报告生成服务：本地得分统计 → LLM 结构化报告 → 登录态落库与 XP 结算。"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.common.exceptions import ReportGenerationError
from app.core.logging import get_logger
from app.llm.errors import LLMProviderError
from app.modules.quiz.schemas import AnswerRecord
from app.modules.report import repository
from app.modules.report.llm import generate_report
from app.modules.report.schemas import ReportGenerateRequest, ReportGenerateResponse
from app.modules.user import repository as user_repository

logger = get_logger(__name__)


def compute_score_summary(answer_records: list[AnswerRecord]) -> dict[str, int]:
    """何时调用：报告生成 service 在调用 LLM 前计算本地得分统计（口径同源项目）。"""
    total = len(answer_records)
    correct = sum(1 for record in answer_records if record.is_correct)
    accuracy = round(correct / total * 100) if total > 0 else 0
    avg_duration = (
        round(sum(record.duration_ms for record in answer_records) / total)
        if total > 0
        else 0
    )
    return {
        "total": total,
        "correct": correct,
        "wrong": total - correct,
        "accuracy": accuracy,
        "avg_duration_ms": avg_duration,
    }


async def handle_report_generate(
    session: AsyncSession,
    req: ReportGenerateRequest,
    user_id: int | None = None,
) -> ReportGenerateResponse:
    """生成本地统计 → 调 LLM → 登录态落库（失败静默）→ 返回报告响应。"""
    score_summary = compute_score_summary(req.answer_records)

    try:
        report_output = await generate_report(
            topic=req.topic,
            questions=req.questions,
            answer_records=req.answer_records,
            score_summary=score_summary,
        )
    except LLMProviderError as exc:
        # 仅记录安全文案；raw_error 细节由 app.llm.errors 统一写日志，不透传给前端
        logger.error(
            "报告生成 LLM 调用失败：provider=%s, message=%s", exc.provider, exc.message
        )
        raise ReportGenerationError(f"报告生成失败：{exc.message}") from exc
    except Exception as exc:
        logger.error("报告生成 LLM 调用失败：%s", exc)
        raise ReportGenerationError(f"报告生成失败：{exc}") from exc

    # 仅登录态落库；三步写操作同源语义：任一失败则回滚并静默忽略（重复 quiz_id 也不影响响应）
    if user_id is not None:
        try:
            await repository.save_answer_record(
                session,
                quiz_id=req.quiz_id,
                user_id=user_id,
                records_json=[r.model_dump() for r in req.answer_records],
                total_questions=score_summary["total"],
                correct_count=score_summary["correct"],
                accuracy=score_summary["accuracy"],
            )
            await repository.save_report(
                session,
                quiz_id=req.quiz_id,
                user_id=user_id,
                report_json=report_output.model_dump(),
            )
            # 累加经验值：完成闯关 +10，每答对一题 +2
            xp_gain = 10 + score_summary["correct"] * 2
            await user_repository.add_user_xp(session, user_id, xp_gain)
        except Exception as exc:
            await session.rollback()
            logger.error("报告落库失败：quiz_id=%s, error=%s", req.quiz_id, exc)

    return ReportGenerateResponse(
        accuracy=report_output.accuracy,
        mastered_points=report_output.mastered_points,
        weak_points=report_output.weak_points,
        three_line_summary=report_output.three_line_summary,
        advice=report_output.advice,
        share_quote=report_output.share_quote,
    )
