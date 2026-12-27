"""仅用于离线验收的 Ollama 协议测试替身。

它实现了真实的 HTTP 传输和 /api/chat 响应格式，但回答是按预设样例选择的，
不具备语言模型的理解能力。单元测试与断网演示使用它；正式使用时请不要启动它，
而应连接真实的 Ollama。运行：python tests/mock_ollama.py --port 18434
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


RESPONSES: dict[str, str] = {
    "def calc_total(price, count)": """【问题位置】
第2行 `def calc_total(price, count)` 的函数头末尾缺少冒号。
【原因】
Python 用冒号标记复合语句头的开始；缺少冒号时，解释器无法确定函数体从哪里开始，会报语法错误。第3—4行虽然缩进正确，也无法被识别为函数体。
【修改建议】
将第2行改为 `def calc_total(price, count):`，保持第3—4行缩进不变；第6行调用不需要改动。""",
    'print("平均分：", average(scores)': """【问题位置】
第6行的 `print(...)` 调用只闭合了内层 `average(scores)`，最外层 `print` 的右括号没有出现。
【原因】
括号按栈的顺序由内向外闭合：`average(scores)` 的 `)` 先匹配 `average(`，`print(` 仍留在栈中，因此整行表达式不完整。
【修改建议】
将第6行末尾写成 `print("平均分：", average(scores))`，在末尾补一个 `)`；其他代码不变。""",
    "return items[0)": """【问题位置】
第3行 `return items[0)` 的列表访问部分：左括号是 `[`，右括号却写成了 `)`。
【原因】
`items[0` 用方括号开始索引，必须用 `]` 闭合；圆括号不能代替方括号，括号类型不匹配会触发 `SyntaxError`。
【修改建议】
将第3行改为 `return items[0]`；第5行对 `first_item` 的调用无需修改。""",
    'tip = "if (name: welcome [draft"': """【问题位置】
第2—4行整体未发现确定性错误。
【原因】
第3行字符串中的 `(`、`[`，行尾注释中的 `)`、`}`，以及第4行 f-string 里的括号都位于引号或注释内，不会被当作语法括号；`{name}` 的插值写法也正确。
【修改建议】
无需修改。若想让 `tip` 的文本更完整，可调整第3行的提示语，但这只是可读性建议，不影响程序运行。""",
    "def collect(item, bucket=[]):": """【问题位置】
第2行 `bucket=[]` 的默认参数，以及第3行对 `bucket` 的原地修改。
【原因】
默认参数只在函数定义时创建一次，多次调用会共享同一个列表。于是第7行 `first` 和第8行 `second` 指向同一对象，`second` 的追加会同时改变两者，打印时会出现两个 `"B"`。
【修改建议】
把第2行改为 `def collect(item, bucket=None):`，并在函数体开头补 `if bucket is None: bucket = []`，每次调用时再创建新列表。""",
    "print(average([]))": """【问题位置】
第3行 `sum(values) / len(values)` 在 `values` 为空时会除以 0，第6行 `average([])` 会触发它。
【原因】
空列表的和为 0，长度也为 0；函数没有先处理空列表，也没有约定此时应返回什么，所以会抛出 `ZeroDivisionError`。
【修改建议】
在 `return` 前加保护：`if not values: return 0.0`。若业务上认为空列表无意义，也可改为 `raise ValueError("values 不能为空")`，并同步处理第6行。""",
    "def show_squares(numbers):": """【问题位置】
第4行 `print(number * number)` 的缩进与第3行 `for` 相同，没有进入循环体。
【原因】
第3行 `for ...:` 的冒号要求后面是一个缩进块。第4行缺少一级缩进，解释器会报 `IndentationError: expected an indented block`；括号和冒号检查本身无法发现这个问题。
【修改建议】
将第4行向右缩进 4 个空格，使其位于 `for` 的循环体内；第6行调用不变。""",
    'print(f"平均分：{average(scores):.1f}")': """【问题位置】
通读第2—5行，未发现确定性的语法或逻辑错误。
【原因】
第3—4行先处理了空列表，避免 `len(values)` 为 0；非空时求平均值的公式正确，f-string 的格式说明也合法，给定 `scores` 下不会除以零。
【修改建议】
无需修改。如果外部调用可能传入非数值元素，可在调用前校验元素类型；当前代码在示例数据上行为正确。""",
    "def find_pairs(groups, target):": """【问题位置】
第4—8行的嵌套循环，重点是第7行 `break` 和第8行 `hits.append(group)`。
【原因】
`break` 只结束最近的内层 `for value` 循环，外层 `for group` 仍会继续；第8行又无条件追加当前组，因此没有命中目标的组也会进入 `hits`。
【修改建议】
把第5—8行改成先判断 `if target in group:` 再执行 `hits.append(group)`，从而删除内层循环和 `break`；若必须保留双层循环，可用 `found` 标记并仅在命中时追加。""",
    "def make_matrix(rows, cols):": """【问题位置】
第3行把局部变量命名为 `list`，并在第4—5行继续使用它。
【原因】
`list` 是 Python 内置类型名，被赋值为二维列表后会遮蔽内置名。当前函数只是索引和返回，所以暂时能运行；若后续还要调用 `list(...)` 构造列表，就会因局部变量不可调用而报 `TypeError`。
【修改建议】
将第3—5行的变量名 `list` 统一改为 `matrix`（或 `grid`）；第2行函数签名和第8行调用不需要改动。""",
}


def choose_response(prompt: str) -> str:
    for marker, response in RESPONSES.items():
        if marker in prompt:
            return response
    return """【问题位置】
未定位到特定行；通读待分析代码，未发现固定测试替身能够判定的确定性问题。
【原因】
请求已通过 HTTP 到达本地协议测试替身，机械检查结果也已一并送达；但替身不进行真正的语义推理，只能验证返回格式与数据链路。
【修改建议】
请在同一终端改用真实 Ollama 模型重新运行本案例；若服务未启动，可先执行 `ollama serve` 和 `ollama pull qwen2.5:1.5b-instruct`。"""


class MockOllamaHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "MockOllama/1.0"
    quiet = True

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        if not self.quiet:
            super().log_message(format, *args)

    def _send_json(self, status: int, data: dict) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            pass

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/api/tags":
            self._send_json(200, {"models": [{"name": "mock-qwen2.5:1.5b-instruct"}]})
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/api/chat":
            self._send_json(404, {"error": "unknown endpoint"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            messages = payload.get("messages", [])
            prompt = str(messages[-1].get("content", "")) if messages else ""
        except (ValueError, UnicodeDecodeError, TypeError):
            self._send_json(400, {"error": "bad request json"})
            return

        if payload.get("model") == "missing-model":
            self._send_json(404, {"error": "model 'missing-model' not found"})
            return
        if "MOCK_HTTP_500" in prompt:
            self._send_json(500, {"error": "mock internal failure"})
            return
        if "MOCK_BAD_JSON" in prompt:
            body = b"this is not json"
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if "MOCK_SLOW" in prompt:
            time.sleep(1.2)

        content: str
        if "MOCK_EMPTY_CONTENT" in prompt:
            content = ""
        elif "MOCK_BAD_FORMAT" in prompt:
            content = "问题位置：第 1 行附近。\n原因：这里故意缺少“修改建议”标题。"
        elif "MOCK_REORDER" in prompt:
            content = "【原因】\n测试顺序。\n【问题位置】\n第 1 行。\n【修改建议】\n无需修改。"
        else:
            content = choose_response(prompt)

        self._send_json(
            200,
            {
                "model": payload.get("model", "mock-qwen2.5:1.5b-instruct"),
                "message": {"role": "assistant", "content": content},
                "done": True,
                "done_reason": "stop",
            },
        )


class MockOllamaServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def make_server(port: int = 0, host: str = "127.0.0.1") -> MockOllamaServer:
    return MockOllamaServer((host, port), MockOllamaHandler)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CodeClinic 离线验收用的 Ollama 协议测试替身")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18434)
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)
    MockOllamaHandler.quiet = not args.verbose
    server = make_server(args.port, args.host)
    print(f"Mock Ollama listening on http://{args.host}:{args.port} (test double only)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
