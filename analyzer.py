"""把输入校验、机械检查、模型调用、解析和落盘串成一条可测试的流水线。"""

from __future__ import annotations

import time
import tokenize
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from config import Settings
from llm_client import LLMClient
from response_parser import AnswerFormatError, build_messages, parse_sections
from static_checker import run_static_checks
from storage import make_record_id, save_analysis, save_model_error


class InputError(ValueError):
    """用户输入不符合要求，例如空内容、路径错误或非 .py 文件。"""


@dataclass
class PreparedAnalysis:
    code: str
    source: dict
    check_result: dict
    messages: list[dict]


@dataclass
class AnalysisOutcome:
    record: dict
    path: Path
    sections: dict[str, str]
    elapsed_ms: int


def source_for_console() -> dict:
    return {"type": "console", "label": "控制台粘贴"}


def source_for_file(path: Path) -> dict:
    try:
        label = path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except (OSError, ValueError):
        label = path.name
    return {"type": "file", "label": label, "path": str(path)}


def load_source_file(path: Path) -> str:
    """按 Python 自身的编码声明读取 .py 文件；失败时转换为用户可读提示。"""

    if path.suffix.lower() != ".py":
        raise InputError(f"只接受 .py 源文件，当前文件为“{path.name}”。")
    if not path.exists():
        raise InputError(f"找不到文件：{path}。请检查路径或使用 --file 指定 .py 文件。")
    if not path.is_file():
        raise InputError(f"目标不是普通文件：{path}。")
    try:
        with tokenize.open(path) as handle:
            return handle.read()
    except (OSError, UnicodeError, SyntaxError) as exc:
        raise InputError(f"读取源文件失败（{path}）：{exc}。请确认文件可读且编码声明正确。") from exc


def prepare_analysis(code: str, source: dict, settings: Settings) -> PreparedAnalysis:
    """不访问网络，只做输入校验、机械检查与提示词构造。"""

    if not code or not code.strip():
        raise InputError("输入为空：未调用模型，也未写入历史。请贴入至少一行代码后以 END 结束。")
    if len(code) > settings.max_code_chars:
        raise InputError(
            f"代码共 {len(code)} 个字符，超过上限 {settings.max_code_chars}。"
            "请先拆分案例再分析，避免一次请求过长。"
        )
    check_result = run_static_checks(code)
    messages = build_messages(code, check_result, source.get("label", "未命名来源"))
    return PreparedAnalysis(str(code), dict(source), check_result, messages)


def _problem_summary(check_result: dict, sections: dict[str, str]) -> str:
    labels = [
        check["name"] for check in check_result["checks"] if check["status"] == "error"
    ]
    mechanical = "机械问题：" + "、".join(labels) if labels else "机械检查通过"
    location = " ".join(sections["问题位置"].split())
    if len(location) > 52:
        location = location[:51] + "…"
    return f"{mechanical}｜{location}"


def complete_analysis(
    prepared: PreparedAnalysis,
    client: LLMClient,
    settings: Settings,
    now: datetime | None = None,
) -> AnalysisOutcome:
    """调用模型、解析三段、写入 JSON。格式错误时单独留存原始回答。"""

    started = time.perf_counter()
    raw = client.chat(prepared.messages)
    elapsed_ms = int(round((time.perf_counter() - started) * 1000))

    try:
        sections = parse_sections(raw)
    except AnswerFormatError as exc:
        error_path: Path | None = None
        try:
            error_path = save_model_error(
                {
                    "record_id": make_record_id(now),
                    "analyzed_at": (now or datetime.now().astimezone()).isoformat(timespec="seconds"),
                    "source": prepared.source,
                    "code": prepared.code,
                    "static_check": prepared.check_result,
                    "model": {
                        "name": client.model,
                        "host": client.host,
                        "elapsed_ms": elapsed_ms,
                        "answer_raw": raw,
                    },
                    "error": str(exc),
                },
                settings.model_error_dir,
            )
        except OSError:
            error_path = None
        exc.error_path = error_path  # type: ignore[attr-defined]
        raise

    timestamp = now or datetime.now().astimezone()
    record = {
        "schema_version": 1,
        "record_id": make_record_id(timestamp),
        "analyzed_at": timestamp.isoformat(timespec="seconds"),
        "source": prepared.source,
        "code": prepared.code,
        "static_check": prepared.check_result,
        "model": {
            "name": client.model,
            "host": client.host,
            "elapsed_ms": elapsed_ms,
            "answer_raw": raw,
            "sections": sections,
        },
        "problem_summary": _problem_summary(prepared.check_result, sections),
    }
    path = save_analysis(record, settings.history_dir)
    record["record_id"] = path.stem
    return AnalysisOutcome(record=record, path=path, sections=sections, elapsed_ms=elapsed_ms)
