import io
import json
import socket
import threading
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import main
from tests.mock_ollama import MockOllamaHandler, make_server
from tests.support import local_tempdir


PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = PROJECT_ROOT / "examples"


class CLITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        MockOllamaHandler.quiet = True
        cls.server = make_server(0)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def setUp(self):
        self.temp = local_tempdir()
        self.root = Path(self.temp.name)
        self.data = self.root / "data"
        self.common = [
            "--host",
            f"http://127.0.0.1:{self.port}",
            "--model",
            "mock-qwen2.5:1.5b-instruct",
            "--data-dir",
            str(self.data),
        ]

    def tearDown(self):
        self.temp.cleanup()

    def run_main(self, args):
        output = io.StringIO()
        with redirect_stdout(output):
            code = main.main(args)
        return code, output.getvalue()

    def test_help_contains_examples_and_flags(self):
        output = io.StringIO()
        with redirect_stdout(output):
            with self.assertRaises(SystemExit) as ctx:
                main.main(["--help"])
        self.assertEqual(ctx.exception.code, 0)
        text = output.getvalue()
        self.assertIn("--file", text)
        self.assertIn("--history", text)
        self.assertIn("END", text)

    def test_file_mode_success_outputs_three_sections_and_saves(self):
        code, text = self.run_main(
            ["--file", str(EXAMPLES / "01_missing_colon.py"), *self.common]
        )
        self.assertEqual(code, 0)
        self.assertIn("1. 静态检查", text)
        self.assertIn("[异常] 语句块冒号", text)
        self.assertIn("【问题位置】", text)
        self.assertIn("【原因】", text)
        self.assertIn("【修改建议】", text)
        self.assertIn("[已保存]", text)
        self.assertEqual(len(list((self.data / "history").glob("*.json"))), 1)

    def test_history_lists_time_and_summary(self):
        self.run_main(["--file", str(EXAMPLES / "05_mutable_default.py"), *self.common])
        code, text = self.run_main(["--history", "5", *self.common])
        self.assertEqual(code, 0)
        self.assertIn("历史记录", text)
        self.assertRegex(text, r"2026-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")
        self.assertIn("机械检查通过", text)
        self.assertIn("摘要：", text)

    def test_history_mode_does_not_need_running_model(self):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        dead_port = sock.getsockname()[1]
        sock.close()
        code, text = self.run_main(
            ["--history", "--host", f"http://127.0.0.1:{dead_port}", "--data-dir", str(self.data)]
        )
        self.assertEqual(code, 0)
        self.assertIn("还没有成功分析记录", text)

    def test_history_skips_corrupt_json_but_shows_valid(self):
        self.run_main(["--file", str(EXAMPLES / "08_correct_basic.py"), *self.common])
        (self.data / "history" / "20261227_bad.json").write_text("{oops", encoding="utf-8")
        code, text = self.run_main(["--history", *self.common])
        self.assertEqual(code, 0)
        self.assertIn("[历史警告]", text)
        self.assertIn("20261227_bad.json", text)
        self.assertIn("机械检查通过", text)

    def test_non_py_file_exits_2(self):
        path = self.root / "demo.txt"
        path.write_text("x = 1", encoding="utf-8")
        code, text = self.run_main(["--file", str(path), *self.common])
        self.assertEqual(code, 2)
        self.assertIn("只接受 .py", text)

    def test_missing_file_exits_2(self):
        code, text = self.run_main(["--file", str(self.root / "none.py"), *self.common])
        self.assertEqual(code, 2)
        self.assertIn("找不到文件", text)

    def test_empty_file_exits_2(self):
        path = self.root / "empty.py"
        path.write_text("  \n", encoding="utf-8")
        code, text = self.run_main(["--file", str(path), *self.common])
        self.assertEqual(code, 2)
        self.assertIn("输入为空", text)

    def test_timeout_exits_3(self):
        path = self.root / "slow.py"
        path.write_text("# MOCK_SLOW\nx = 1\n", encoding="utf-8")
        code, text = self.run_main(["--file", str(path), "--timeout", "0.1", *self.common])
        self.assertEqual(code, 3)
        self.assertIn("请求超时", text)

    def test_service_down_exits_3(self):
        with patch(
            "urllib.request.urlopen",
            side_effect=urllib.error.URLError(ConnectionRefusedError()),
        ):
            code, text = self.run_main(
                [
                    "--file",
                    str(EXAMPLES / "01_missing_colon.py"),
                    *self.common,
                ]
            )
        self.assertEqual(code, 3)
        self.assertIn("服务不可用", text)
        self.assertIn("无法连接本地模型服务", text)

    def test_bad_format_exits_4_and_reports_parse_failure(self):
        path = self.root / "bad_format.py"
        path.write_text("# MOCK_BAD_FORMAT\nx = 1\n", encoding="utf-8")
        code, text = self.run_main(["--file", str(path), *self.common])
        self.assertEqual(code, 4)
        self.assertIn("解析失败", text)
        self.assertIn("原始回答", text)
        self.assertEqual(len(list((self.data / "model_errors").glob("*.json"))), 1)
        self.assertEqual(len(list((self.data / "history").glob("*.json"))), 0)

    def test_out_of_order_format_exits_4(self):
        path = self.root / "reorder.py"
        path.write_text("# MOCK_REORDER\nx = 1\n", encoding="utf-8")
        code, text = self.run_main(["--file", str(path), *self.common])
        self.assertEqual(code, 4)
        self.assertIn("顺序", text)

    def test_interactive_end_and_quit(self):
        answers = [
            "def calc_total(price, count)",
            "    return price * count",
            "END",
            ":quit",
        ]
        with patch("builtins.input", side_effect=answers):
            code, text = self.run_main(self.common)
        self.assertEqual(code, 0)
        self.assertIn("粘贴模式", text)
        self.assertIn("【修改建议】", text)
        self.assertIn("再见", text)
        self.assertEqual(len(list((self.data / "history").glob("*.json"))), 1)

    def test_interactive_empty_input_is_explained(self):
        with patch("builtins.input", side_effect=["END", ":quit"]):
            code, text = self.run_main(self.common)
        self.assertEqual(code, 0)
        self.assertIn("输入为空", text)
        self.assertEqual(list((self.data / "history").glob("*.json")), [])

    def test_interactive_help_and_history(self):
        with patch("builtins.input", side_effect=[":help", ":history", ":quit"]):
            code, text = self.run_main(self.common)
        self.assertEqual(code, 0)
        self.assertIn("粘贴模式", text)
        self.assertIn("贴入一行或多行代码", text)
        self.assertIn("还没有成功分析记录", text)

    def test_interactive_eof_without_code_exits_cleanly(self):
        with patch("builtins.input", side_effect=EOFError):
            code, text = self.run_main(self.common)
        self.assertEqual(code, 0)
        self.assertIn("输入结束，退出", text)

    def test_history_limit_validation(self):
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as ctx:
                main.main(["--history", "0", *self.common])
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("必须是正整数", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
