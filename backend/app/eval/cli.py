"""T06 Prompt 离线评测命令行入口。

何时调用：由开发/评测人员在本机手动执行，用于对比同一出题 Prompt 的不同版本；
应用启动与线上请求不会调用本模块。执行时会真实调用上游 LLM 并产生 token 消耗：

    cd backend
    .\\.venv\\Scripts\\python.exe -m app.eval.cli --versions v1
    .\\.venv\\Scripts\\python.exe -m app.eval.cli --versions v1 v2 --limit 2
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

from app.eval.report import render_markdown_report
from app.eval.runner import (
    DEFAULT_DATASET_PATH,
    SUPPORTED_PROMPT_ID,
    evaluate_quiz_versions,
    load_eval_cases,
)
from app.llm import LLMConfigError, resolve_llm_target
from app.prompts.service import prompt_service

# backend/app/eval/cli.py -> parents[2] = backend/
DEFAULT_FAILURE_DEBUG_DIR = Path(__file__).resolve().parents[2] / "reports" / "eval"


def build_parser() -> argparse.ArgumentParser:
    """构建评测 CLI 参数解析器；``main`` 解析参数前调用。"""
    parser = argparse.ArgumentParser(
        description="Prompt 离线评测：对同一批样例运行多个 Prompt 版本并输出对比报告",
    )
    parser.add_argument(
        "--prompt-id",
        default=SUPPORTED_PROMPT_ID,
        help=f"要评测的 Prompt ID，目前仅支持 {SUPPORTED_PROMPT_ID}",
    )
    parser.add_argument(
        "--versions",
        nargs="+",
        default=None,
        help="要对比的 Prompt 版本列表；不传时使用当前生效版本",
    )
    parser.add_argument(
        "--provider",
        default=None,
        help="评测固定使用的模型 provider；不传时使用环境默认配置",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="评测固定使用的模型名称；不传时使用环境默认配置",
    )
    parser.add_argument(
        "--temperature",
        type=float,
        default=0.4,
        help="评测固定 temperature，默认 0.4 与线上出题一致",
    )
    parser.add_argument(
        "--dataset",
        default=str(DEFAULT_DATASET_PATH),
        help=f"评测样例 JSONL 文件路径，默认 {DEFAULT_DATASET_PATH}",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="只评测前 N 条样例（用于低成本冒烟验证）",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="可选：将 Markdown 与 JSON 报告写入该目录；不传时仅输出到终端",
    )
    parser.add_argument(
        "--capture-failures",
        action="store_true",
        help=(
            "可选：捕获失败样例的截断原始响应/解析错误并写入独立 JSON 调试文件；"
            "默认关闭，不进入普通报告"
        ),
    )
    return parser


async def run_from_args(args: argparse.Namespace) -> int:
    """执行一次评测流程并返回进程退出码。

    何时调用：``main`` 解析完命令行参数后调用；测试不直接调用本函数，
    而是分别测试构建器的输出与 ``evaluate_quiz_versions``。
    """
    if args.limit is not None and args.limit < 1:
        raise ValueError("--limit 必须大于等于 1")

    if args.provider and args.model:
        provider, model = args.provider, args.model
    else:
        default_provider, default_model = resolve_llm_target()
        provider = args.provider or default_provider
        model = args.model or default_model

    # 何时调用：未显式指定版本时，在发起 LLM 调用前读取当前生效版本作为评测目标。
    try:
        active_prompt = prompt_service.get_prompt(args.prompt_id)
    except KeyError as exc:
        raise ValueError(f"Prompt 未注册：{args.prompt_id}") from exc
    versions = args.versions or [active_prompt.version]

    dataset_path = Path(args.dataset).resolve()
    # 何时调用：配置确认后、调用 LLM 前加载固定样例集，避免配置错误浪费 token。
    cases = load_eval_cases(dataset_path)
    if args.limit is not None:
        cases = cases[: args.limit]

    # 何时调用：样例与模型条件确定后执行真实评测，逐版本逐样例调用 LLM。
    report = await evaluate_quiz_versions(
        prompt_id=args.prompt_id,
        versions=versions,
        cases=cases,
        provider=provider,
        model=model,
        temperature=args.temperature,
        dataset=str(dataset_path),
        capture_failures=args.capture_failures,
    )
    markdown = render_markdown_report(report)
    print(markdown, end="")

    timestamp = (
        datetime.now().strftime("%Y%m%d_%H%M%S")
        if args.output_dir or args.capture_failures
        else None
    )
    if args.output_dir:
        # 何时调用：评测完成且用户传入 --output-dir 时，落盘 Markdown 与 JSON 报告。
        output_dir = Path(args.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        markdown_path = output_dir / f"{args.prompt_id}_eval_{timestamp}.md"
        json_path = output_dir / f"{args.prompt_id}_eval_{timestamp}.json"
        markdown_path.write_text(markdown, encoding="utf-8")
        json_path.write_text(
            json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"Markdown 报告：{markdown_path}")
        print(f"JSON 报告：{json_path}")

    if args.capture_failures:
        # 何时调用：显式传入 --capture-failures 时，仅在存在失败样例时把失败现场
        # 写入独立调试 JSON（原始响应已截断）；普通报告与日志不包含原始响应正文。
        if not report.failure_debug:
            print("本次评测没有失败样例，未生成失败调试文件")
        else:
            debug_dir = Path(args.output_dir) if args.output_dir else DEFAULT_FAILURE_DEBUG_DIR
            debug_dir.mkdir(parents=True, exist_ok=True)
            debug_path = debug_dir / f"{args.prompt_id}_failures_{timestamp}.json"
            debug_path.write_text(
                json.dumps(
                    [item.model_dump(mode="json") for item in report.failure_debug],
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            print(f"失败调试文件：{debug_path}")

    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI 主入口；``python -m app.eval.cli`` 或测试传入 argv 时调用。"""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return asyncio.run(run_from_args(args))
    except KeyboardInterrupt:
        print("评测已中断", file=sys.stderr)
        return 130
    except (OSError, ValueError, LLMConfigError) as exc:
        print(f"评测失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
