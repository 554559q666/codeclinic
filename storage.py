"""分析记录的 JSON 持久化与历史读取。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass
class HistoryEntry:
    path: Path
    record_id: str
    analyzed_at: str
    summary: str
    source_label: str
    sections: dict[str, str]


@dataclass
class HistoryListing:
    entries: list[HistoryEntry]
    skipped: list[str]


def now_local() -> datetime:
    return datetime.now().astimezone()


def make_record_id(now: datetime | None = None) -> str:
    now = now or now_local()
    return now.strftime("%Y%m%d_%H%M%S_%f")


def _unique_path(directory: Path, stem: str, suffix: str = ".json") -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    candidate = directory / f"{stem}{suffix}"
    counter = 1
    while candidate.exists():
        candidate = directory / f"{stem}_{counter}{suffix}"
        counter += 1
    return candidate


def _atomic_write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    temp.write_text(text, encoding="utf-8")
    temp.replace(path)


def save_analysis(record: dict, history_dir: Path) -> Path:
    """原子写入一次成功分析；返回真实保存路径。"""

    record = dict(record)
    record_id = record.get("record_id") or make_record_id()
    path = _unique_path(history_dir, record_id)
    record["record_id"] = path.stem
    _atomic_write_json(path, record)
    return path


def save_model_error(payload: dict, error_dir: Path) -> Path:
    """保存格式异常时的原始回答，便于排查，不混入正式历史。"""

    payload = dict(payload)
    record_id = payload.get("record_id") or make_record_id()
    path = _unique_path(error_dir, record_id)
    payload["record_id"] = path.stem
    _atomic_write_json(path, payload)
    return path


def list_history(history_dir: Path, limit: int = 10) -> HistoryListing:
    """读取最近记录；损坏或结构不符的 JSON 跳过并给出文件名。"""

    entries: list[HistoryEntry] = []
    skipped: list[str] = []
    if not history_dir.exists():
        return HistoryListing([], [])

    for path in sorted(history_dir.glob("*.json"), key=lambda p: p.name, reverse=True):
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict):
                raise ValueError("顶层不是对象")
            sections = data["model"]["sections"]
            if not isinstance(sections, dict) or any(
                not isinstance(sections.get(key), str) or not sections[key].strip()
                for key in ("问题位置", "原因", "修改建议")
            ):
                raise ValueError("三段回答字段不完整")
            analyzed_at = data["analyzed_at"]
            timestamp = datetime.fromisoformat(analyzed_at)
            summary = data["problem_summary"]
            source = data.get("source", {})
            source_label = str(source.get("label") or source.get("path") or source.get("type") or "未知来源")
            if not isinstance(summary, str) or not summary.strip():
                raise ValueError("缺少问题摘要")
            entries.append(
                HistoryEntry(
                    path=path,
                    record_id=str(data.get("record_id") or path.stem),
                    analyzed_at=analyzed_at,
                    summary=summary,
                    source_label=source_label,
                    sections=sections,
                )
            )
            # 只用于排序，避免格式异常的极端时间值影响读取。
            _ = timestamp.timestamp()
        except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError, ValueError):
            skipped.append(path.name)

    entries.sort(key=lambda item: (item.analyzed_at, item.record_id), reverse=True)
    return HistoryListing(entries[:limit], skipped)
