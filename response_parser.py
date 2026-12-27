"""提示词构造与模型三段回答解析。"""

from __future__ import annotations

import re

from static_checker import format_check_report


SECTION_TITLES = ("问题位置", "原因", "修改建议")

SYSTEM_PROMPT = (
    "你是一名严谨、克制的 Python 程序设计课程助教。你只依据用户给出的代码和机械检查结果"
    "做静态分析，不能声称已经运行程序，也不能虚构文件、报错栈或代码中不存在的行号。"
)


class AnswerFormatError(ValueError):
    """模型回答不是约定的三段结构。"""

    def __init__(self, message: str, raw_response: str = "") -> None:
        super().__init__(message)
        self.raw_response = raw_response


def _numbered_code(code: str) -> str:
    lines = code.splitlines()
    width = max(2, len(str(len(lines))))
    return "\n".join(f"{i:0{width}d} | {line}" for i, line in enumerate(lines, start=1))


def build_messages(code: str, check_result: dict, source_label: str = "控制台粘贴") -> list[dict]:
    """构造 Ollama /api/chat 所需的消息列表。"""

    check_text = format_check_report(check_result)
    user_prompt = f"""请分析下面这段 Python 代码。
【来源】{source_label}
【机械检查结果（程序结论，可作为线索，但请结合代码复核）】
{check_text}

【待分析代码】
以下每行前面的“行号 |”由程序添加，仅用于定位，不属于源代码：
```python
{_numbered_code(code)}
```

请严格按以下三段输出，标题必须各占一行，顺序不能变：
【问题位置】
指出具体行号或语句；若机械检查已定位，请先回应它的结论。
【原因】
解释为什么会出错；区分“确定错误”和“可能的逻辑风险”。
【修改建议】
给出局部、可执行的修改办法；必要时只展示改动的几行，并用一句话说明改动目的。

约束：
1. 只输出这三段，不要输出开场白、总结、Markdown 代码块或额外标题。
2. 每段控制在 180 字以内，全文控制在 500 字左右，优先说最关键的问题。
3. 不要重写整段代码；修改建议应尽量落在具体行或具体表达式上。
4. 不要编造运行结果或未出现的错误信息。代码正确或证据不足时，要明确说明“未发现确定性问题”或“仅凭静态信息无法确认”，不要为了凑满三段而硬找错误。
5. 引号内文本、注释、缩进和变量命名不在机械检查范围内，请你从语义上判断。"""
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]


def _strip_outer_fence(text: str) -> str:
    lines = text.strip().splitlines()
    if len(lines) >= 2 and lines[0].strip().startswith("```") and lines[-1].strip() == "```":
        return "\n".join(lines[1:-1])
    return text.strip()


def _match_header(line: str) -> tuple[str, str] | None:
    """识别常见但有限的标题装饰，正文中的普通句子不会被误当标题。"""

    s = line.strip()
    s = re.sub(r"^#{1,6}\s*", "", s)
    s = s.replace("**", "").strip()
    s = re.sub(r"^[-*]\s+", "", s).strip()
    if not s:
        return None
    for title in SECTION_TITLES:
        if s == title:
            return title, ""
        bracket = re.match(rf"^【\s*{title}\s*】\s*(.*)$", s)
        if bracket:
            return title, bracket.group(1)
        square = re.match(rf"^\[\s*{title}\s*\]\s*(.*)$", s)
        if square:
            return title, square.group(1)
        colon = re.match(rf"^{title}\s*[:：]\s*(.*)$", s)
        if colon:
            return title, colon.group(1)
    return None


def parse_sections(raw_response: str) -> dict[str, str]:
    """从模型回答提取三段；缺失、重复、顺序错误或空段均抛 AnswerFormatError。"""

    raw = raw_response.strip()
    if not raw:
        raise AnswerFormatError("模型返回为空，无法解析为三段回答。", raw_response)

    text = _strip_outer_fence(raw)
    buffers: dict[str, list[str]] = {}
    seen_order: list[str] = []
    current: str | None = None

    for line in text.splitlines():
        header = _match_header(line)
        if header is not None:
            title, inline = header
            if title in buffers:
                raise AnswerFormatError(f"模型回答中标题“{title}”出现了多次。", raw_response)
            buffers[title] = [inline] if inline.strip() else []
            seen_order.append(title)
            current = title
        elif current is not None:
            buffers[current].append(line)

    missing = [title for title in SECTION_TITLES if title not in buffers]
    if missing:
        raise AnswerFormatError(
            "解析失败：缺少标题 " + "、".join(f"“{title}”" for title in missing) + "。",
            raw_response,
        )
    if tuple(seen_order) != SECTION_TITLES:
        raise AnswerFormatError(
            "解析失败：三段标题的顺序应为 “问题位置 → 原因 → 修改建议”。", raw_response
        )

    sections: dict[str, str] = {}
    for title in SECTION_TITLES:
        content = "\n".join(buffers[title]).strip()
        if not content:
            raise AnswerFormatError(f"解析失败：标题“{title}”下没有有效内容。", raw_response)
        sections[title] = content
    return sections


def format_sections(sections: dict[str, str]) -> str:
    """按固定顺序输出三段，供终端和报告复用。"""

    blocks = []
    for title in SECTION_TITLES:
        blocks.append(f"【{title}】\n{sections[title]}")
    return "\n\n".join(blocks)
