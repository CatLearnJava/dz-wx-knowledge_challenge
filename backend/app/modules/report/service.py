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
    """生成报告：幂等预查 → LLM → 登录态单事务落库（失败静默）→ 返回报告响应。"""
    score_summary = compute_score_summary(req.answer_records)

    # 登录态幂等预查：同一用户已完成报告直接返回，避免重复调用 LLM
    if user_id is not None:
        existing = await repository.find_report_for_user(
            session, quiz_id=req.quiz_id, user_id=user_id
        )
        if existing is not None:
            return ReportGenerateResponse.model_validate(existing.report_json)
        # 结束只读事务，避免 LLM 调用期间占用数据库事务/连接（只读无写入，commit 结束即可）
        await session.commit()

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

    generated_response = ReportGenerateResponse(
        accuracy=report_output.accuracy,
        mastered_points=report_output.mastered_points,
        weak_points=report_output.weak_points,
        three_line_summary=report_output.three_line_summary,
        advice=report_output.advice,
        share_quote=report_output.share_quote,
    )

    # 仅登录态落库：答题记录、报告、XP 在单事务内同成败；失败回滚全部并静默返回报告
    if user_id is not None:
        try:
            _, existing = await repository.persist_report_atomic(
                session,
                quiz_id=req.quiz_id,
                user_id=user_id,
                records_json=[r.model_dump() for r in req.answer_records],
                total_questions=score_summary["total"],
                correct_count=score_summary["correct"],
                accuracy=score_summary["accuracy"],
                report_json=report_output.model_dump(),
                # 完成闯关 +10，每答对一题 +2
                xp_gain=10 + score_summary["correct"] * 2,
            )
            if existing is not None:
                # 并发重复提交：返回已落库的本人报告，保证响应与数据库一致
                return ReportGenerateResponse.model_validate(existing.report_json)
        except Exception as exc:
            logger.error("报告落库失败：quiz_id=%s, error=%s", req.quiz_id, exc)

    return generated_response
