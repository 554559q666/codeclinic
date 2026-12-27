"""码诊台 CodeClinic：命令行入口、交互循环与输出排版。"""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from analyzer import (
    InputError,
    AnalysisOutcome,
    PreparedAnalysis,
    complete_analysis,
    load_source_file,
    prepare_analysis,
    source_for_console,
    source_for_file,
)
from config import Settings, ensure_data_dirs
from llm_client import (
    LLMClient,
    LLMResponseError,
    LLMServiceError,
    LLMTimeoutError,
)
from response_parser import AnswerFormatError, SECTION_TITLES
from static_checker import format_check_report
from storage import list_history


VERSION = "1.0.0"
RULE_WIDTH = 66


def _positive_int(value: str) -> int:
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("必须是正整数")
    return number


def _positive_float(value: str) -> float:
    number = float(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("必须大于 0")
    return number


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python main.py",
        description="码诊台 CodeClinic：Python 代码错题智能分析助手（先机械检查，再请求本地模型）。",
        epilog=(
            "示例：\n"
            "  python main.py                        进入粘贴模式，单独一行 END 结束\n"
            "  python main.py --file examples/01_missing_colon.py\n"
            "  python main.py --history 5            查看最近 5 次分析\n"
            "  python main.py --model qwen2.5:1.5b-instruct --timeout 90\n\n"
            "不带 --history 或 --file 时进入交互模式。程序不会执行被分析的代码。"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"CodeClinic {VERSION}")
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--file",
        "-f",
        type=Path,
        metavar="FILE.py",
        help="直接分析一个 .py 文件；自动读取源码并保存结构化记录。",
    )
    group.add_argument(
        "--history",
        nargs="?",
        const=10,
        type=_positive_int,
        metavar="N",
        help="不调用模型，列出最近 N 次分析（默认 10 次）。",
    )
    parser.add_argument("--host", default=None, help="Ollama 服务地址，默认读取 CODECLINIC_HOST。")
    parser.add_argument("--model", default=None, help="模型名称，默认 qwen2.5:1.5b-instruct。")
    parser.add_argument("--timeout", type=_positive_float, default=None, help="请求超时秒数，默认 60。")
    parser.add_argument("--data-dir", type=Path, default=None, help="数据目录，默认项目下的 data。")
    return parser


def build_settings(args: argparse.Namespace) -> Settings:
    settings = Settings.from_env()
    overrides = {}
    if args.host:
        overrides["host"] = args.host.rstrip("/")
    if args.model:
        overrides["model"] = args.model
    if args.timeout:
        overrides["timeout"] = args.timeout
    if args.data_dir:
        overrides["data_dir"] = args.data_dir.expanduser().resolve()
    return replace(settings, **overrides) if overrides else settings


def setup_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


def rule(title: str) -> str:
    return f"\n{'─' * RULE_WIDTH}\n{title}\n{'─' * RULE_WIDTH}"


def display_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except (OSError, ValueError):
        return str(path)


def print_banner(settings: Settings, client: LLMClient) -> None:
    print("=" * RULE_WIDTH)
    print("  CODE CLINIC / 码诊台")
    print("  Python 代码错题智能分析助手 · 作业3")
    print("=" * RULE_WIDTH)
    print(f"模型 {client.model} @ {client.host} | 超时 {settings.timeout:g}s")
    print(f"数据目录 {display_path(settings.data_dir)} | 本工具只做静态分析，不执行代码")


def print_static_result(prepared: PreparedAnalysis) -> None:
    print(rule("1. 静态检查（程序先给出机械结论）"))
    for line in format_check_report(prepared.check_result).splitlines():
        print(line)


def print_outcome(outcome: AnalysisOutcome) -> None:
    print(f"\n[已保存] {display_path(outcome.path)} | 模型耗时 {outcome.elapsed_ms} ms")
    print("提示：可在交互模式输入 :history，或运行 python main.py --history 5 回看。")
    print("=" * RULE_WIDTH)


def print_error(title: str, message: object) -> None:
    print(f"\n[{title}] {message}")


def execute_prepared(
    prepared: PreparedAnalysis, client: LLMClient, settings: Settings
) -> tuple[int, AnalysisOutcome | None]:
    """先展示机械结论，再请求模型；所有可预期失败都转为可读提示。"""

    print_static_result(prepared)
    print(rule(f"2. 模型分析（{client.model}）"))
    print("正在请求本地模型，请稍候……")
    try:
        outcome = complete_analysis(prepared, client, settings)
    except LLMTimeoutError as exc:
        print_error("请求超时", exc)
        return 3, None
    except LLMServiceError as exc:
        print_error("服务不可用", exc)
        return 3, None
    except LLMResponseError as exc:
        print_error("模型返回异常", f"{exc} 本次未写入历史。")
        return 4, None
    except AnswerFormatError as exc:
        message = str(exc)
        if message.startswith("解析失败："):
            message = message[len("解析失败：") :]
        print_error("解析失败", f"{message} 本次回答未写入正式历史。")
        error_path = getattr(exc, "error_path", None)
        if error_path:
            print(f"原始回答已留存在：{display_path(error_path)}")
        preview = " ".join(exc.raw_response.split())
        if len(preview) > 260:
            preview = preview[:259] + "…"
        print(f"模型原始回答预览：{preview or '（空）'}")
        return 4, None

    print("\n[三段式分析结果]")
    for index, title in enumerate(SECTION_TITLES, start=1):
        if index > 1:
            print()
        print(f"【{title}】")
        print(outcome.sections[title])
    print_outcome(outcome)
    return 0, outcome


def print_history(settings: Settings, limit: int) -> int:
    listing = list_history(settings.history_dir, limit)
    print(rule(f"历史记录（最近 {limit} 条）"))
    if listing.skipped:
        print(f"[历史警告] 跳过 {len(listing.skipped)} 个损坏或字段不全的 JSON：")
        for name in listing.skipped[:5]:
            print(f"  - {name}")
        if len(listing.skipped) > 5:
            print("  - ……")
    if not listing.entries:
        print("还没有成功分析记录。先运行一次分析，结果会自动保存到 data/history/。")
        return 0
    for index, entry in enumerate(listing.entries, start=1):
        try:
            stamp = datetime.fromisoformat(entry.analyzed_at).strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            stamp = entry.analyzed_at
        print(f"[{index:02d}] {stamp} | {entry.source_label}")
        print(f"     摘要：{entry.summary}")
        print(f"     文件：{display_path(entry.path)}")
    return 0


def print_help() -> None:
    print("贴入一行或多行代码，最后单独一行输入大写 END 结束本次输入。")
    print("在尚未贴入代码时，可以使用：")
    print("  :history  查看最近 10 次分析的时间与问题摘要")
    print("  :help     显示本帮助")
    print("  :quit     退出（:exit 等价）")
    print("空白输入不会调用模型；所有成功记录自动存入 data/history/。")


def interactive_loop(client: LLMClient, settings: Settings) -> int:
    print(rule("粘贴模式 / INTERACTIVE"))
    print("贴入代码，单独一行 END 结束；:history 看历史，:help 看帮助，:quit 退出。")
    while True:
        lines: list[str] = []
        try:
            while True:
                prompt = f"代码 {len(lines) + 1:02d}> " if lines else "代码 01> "
                line = input(prompt)
                stripped = line.strip()
                if not lines:
                    if not stripped:
                        continue
                    if stripped in (":quit", ":exit"):
                        print("再见。")
                        return 0
                    if stripped == ":history":
                        print_history(settings, settings.history_limit)
                        break
                    if stripped == ":help":
                        print_help()
                        break
                if stripped == "END":
                    if not lines:
                        print_error(
                            "输入错误",
                            "输入为空：未调用模型，也未写入历史。请贴入至少一行代码后以 END 结束。",
                        )
                    break
                lines.append(line)
        except EOFError:
            if not lines:
                print("\n输入结束，退出。")
                return 0
            print("\n检测到输入结束，按当前缓冲区分析。")
        except KeyboardInterrupt:
            print("\n已取消输入，退出。")
            return 0

        if not lines:
            continue
        code = "\n".join(lines)
        try:
            prepared = prepare_analysis(code, source_for_console(), settings)
        except InputError as exc:
            print_error("输入错误", exc)
            continue
        try:
            execute_prepared(prepared, client, settings)
        except KeyboardInterrupt:
            print("\n已中断本次请求。")
            continue


def run_file_mode(path: Path, client: LLMClient, settings: Settings) -> int:
    print(rule("文件模式 / FILE"))
    try:
        code = load_source_file(path)
    except InputError as exc:
        print_error("文件错误", exc)
        return 2
    try:
        prepared = prepare_analysis(code, source_for_file(path), settings)
    except InputError as exc:
        print_error("输入错误", exc)
        return 2
    status, _ = execute_prepared(prepared, client, settings)
    return status


def main(argv: list[str] | None = None) -> int:
    setup_console()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        settings = build_settings(args)
    except ValueError as exc:
        print_error("配置错误", f"环境变量配置无效：{exc}")
        return 2
    try:
        ensure_data_dirs(settings)
    except OSError as exc:
        print_error("数据目录错误", f"无法创建 {settings.data_dir}：{exc}")
        return 2

    client = LLMClient(settings.host, settings.model, settings.timeout)
    print_banner(settings, client)

    if args.history is not None:
        return print_history(settings, args.history)
    if args.file is not None:
        return run_file_mode(args.file, client, settings)
    return interactive_loop(client, settings)


if __name__ == "__main__":
    raise SystemExit(main())
