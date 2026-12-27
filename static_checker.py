"""不执行代码的机械静态检查。

这里刻意不调用 ast.parse：作业要求先把“程序自己能判断的问题”与“必须靠
语义理解的问题”分开。本模块只做三件事：去空、括号栈配对、语句块冒号检查。
引号与注释用一个小状态机屏蔽；它不是完整的 Python 词法分析器。
"""

from __future__ import annotations

import re


OPEN_TO_CLOSE = {"(": ")", "[": "]", "{": "}"}
CLOSE_TO_OPEN = {")": "(", "]": "[", "}": "{"}
HEADER_RE = re.compile(
    r"^(?P<kw>async\s+(?:def|for|with)|def|if|elif|else|for|while|try|except|finally|with|class)\b"
)


def mask_literals_and_comments(code: str) -> str:
    """把字符串内容和注释替换为空格，保留换行与字符位置。

    ``def f(x='"('):`` 里的括号不会进入栈；未被屏蔽的括号才参与配对。
    支持单/双引号、三引号、反斜杠转义以及 ``#`` 注释。
    """

    chars = list(code)
    i = 0
    n = len(chars)
    quote: str | None = None

    while i < n:
        ch = chars[i]
        if quote is not None:
            if quote in ("'", '"') and ch == "\\":
                chars[i] = " "
                if i + 1 < n:
                    if chars[i + 1] != "\n":
                        chars[i + 1] = " "
                    i += 2
                else:
                    i += 1
                continue
            if code.startswith(quote, i):
                for k in range(len(quote)):
                    chars[i + k] = " "
                i += len(quote)
                quote = None
                continue
            if ch == "\n":
                if len(quote) == 1:
                    # 单行引号遇到换行：按错误恢复处理，避免吞掉后文。
                    quote = None
                i += 1
                continue
            chars[i] = " "
            i += 1
            continue

        if ch == "#":
            while i < n and chars[i] != "\n":
                chars[i] = " "
                i += 1
            continue
        if ch in ("'", '"'):
            triple = ch * 3
            if code.startswith(triple, i):
                quote = triple
                chars[i : i + 3] = [" ", " ", " "]
                i += 3
            else:
                quote = ch
                chars[i] = " "
                i += 1
            continue
        i += 1
    return "".join(chars)


def check_brackets(code: str, masked: str | None = None) -> dict:
    """用列表模拟栈，检查 ()、[]、{} 的计数、闭合与类型。"""

    masked = mask_literals_and_comments(code) if masked is None else masked
    stack: list[tuple[str, int, int]] = []
    issues: list[dict] = []

    line = 1
    column = 1
    for ch in masked:
        if ch in OPEN_TO_CLOSE:
            stack.append((ch, line, column))
        elif ch in CLOSE_TO_OPEN:
            if not stack:
                issues.append(
                    {
                        "line": line,
                        "column": column,
                        "message": f"第 {line} 行第 {column} 列出现多余的 '{ch}'，找不到对应的左括号。",
                    }
                )
            elif stack[-1][0] != CLOSE_TO_OPEN[ch]:
                opener, open_line, open_column = stack.pop()
                issues.append(
                    {
                        "line": line,
                        "column": column,
                        "message": (
                            f"第 {line} 行第 {column} 列的 '{ch}' 与第 {open_line} 行"
                            f"第 {open_column} 列的 '{opener}' 类型不匹配。"
                        ),
                    }
                )
            else:
                stack.pop()
        if ch == "\n":
            line += 1
            column = 1
        else:
            column += 1

    for opener, line, column in reversed(stack):
        issues.append(
            {
                "line": line,
                "column": column,
                "message": f"第 {line} 行第 {column} 列的 '{opener}' 未闭合，缺少对应的 '{OPEN_TO_CLOSE[opener]}'。",
            }
        )

    return {
        "id": "brackets",
        "name": "括号配对",
        "status": "error" if issues else "pass",
        "summary": (
            f"发现 {len(issues)} 处括号问题。"
            if issues
            else "未发现括号计数、闭合或类型问题（字符串与注释已屏蔽）。"
        ),
        "issues": issues,
    }


def _line_scan(masked_line: str, depth: int) -> tuple[int, bool]:
    """返回扫描本行后的括号深度，以及是否在深度 0 看见块冒号。"""

    found_colon = False
    i = 0
    while i < len(masked_line):
        ch = masked_line[i]
        if ch in OPEN_TO_CLOSE:
            depth += 1
        elif ch in CLOSE_TO_OPEN:
            depth = max(0, depth - 1)
        elif ch == ":" and depth == 0:
            # x := f() 是赋值表达式，不是语句块冒号。
            if i + 1 < len(masked_line) and masked_line[i + 1] == "=":
                i += 2
                continue
            found_colon = True
        i += 1
    return depth, found_colon


def check_block_colons(code: str, masked: str | None = None) -> dict:
    """检查 def/if/for/class 等复合语句头是否缺冒号。

    使用屏蔽字符串和注释后的文本；跨行的括号语句头会合并为一个逻辑行。
    本检查不覆盖缩进、语法树合法性以及 match/case 软关键字。
    """

    masked = mask_literals_and_comments(code) if masked is None else masked
    issues: list[dict] = []
    header_count = 0
    pending_keyword: str | None = None
    pending_line = 0
    pending_has_colon = False
    depth = 0

    for line_no, line in enumerate(masked.splitlines(), start=1):
        if pending_keyword is None:
            match = HEADER_RE.match(line.lstrip())
            if not match:
                continue
            pending_keyword = match.group("kw")
            pending_line = line_no
            pending_has_colon = False
            depth = 0
            header_count += 1

        depth, found_here = _line_scan(line, depth)
        pending_has_colon = pending_has_colon or found_here
        continued = bool(line.rstrip().endswith("\\"))
        if depth == 0 and not continued:
            if not pending_has_colon:
                issues.append(
                    {
                        "line": pending_line,
                        "message": (
                            f"第 {pending_line} 行以 '{pending_keyword}' 开头的语句块缺少冒号 ':'。"
                        ),
                    }
                )
            pending_keyword = None
            pending_has_colon = False
            depth = 0

    if pending_keyword is not None and not pending_has_colon:
        issues.append(
            {
                "line": pending_line,
                "message": f"第 {pending_line} 行以 '{pending_keyword}' 开头的语句块缺少冒号 ':'。",
            }
        )

    return {
        "id": "colons",
        "name": "语句块冒号",
        "status": "error" if issues else "pass",
        "summary": (
            f"发现 {len(issues)} 处缺冒号；共检查 {header_count} 个复合语句头。"
            if issues
            else f"检查 {header_count} 个复合语句头，未发现缺冒号。"
        ),
        "issues": issues,
        "header_count": header_count,
    }


def run_static_checks(code: str) -> dict:
    """执行全部机械检查，返回可直接 JSON 序列化的结果。"""

    masked = mask_literals_and_comments(code)
    brackets = check_brackets(code, masked)
    colons = check_block_colons(code, masked)
    issue_count = len(brackets["issues"]) + len(colons["issues"])
    return {
        "checker_version": "1.0",
        "line_count": len(code.splitlines()),
        "has_issue": issue_count > 0,
        "issue_count": issue_count,
        "summary": (
            f"机械检查发现 {issue_count} 处问题。"
            if issue_count
            else "机械检查通过，未发现括号或语句块冒号问题。"
        ),
        "assumptions": [
            "引号内的括号按字符串内容屏蔽，不作为语法括号。",
            "单行注释和字符串内容不参与括号与冒号检查。",
            "仅检查括号配对和常见语句块头冒号，不执行代码，也不做完整语法树分析。",
            "match/case 软关键字、缩进和标识符拼写交由模型结合语义判断。",
        ],
        "checks": [brackets, colons],
    }


def format_check_report(result: dict) -> str:
    """把检查结果转为给模型和终端共用的简明中文报告。"""

    lines = [result["summary"]]
    for check in result["checks"]:
        flag = "异常" if check["status"] == "error" else "通过"
        lines.append(f"[{flag}] {check['name']}：{check['summary']}")
        for issue in check["issues"]:
            lines.append(f"  - {issue['message']}")
    return "\n".join(lines)
