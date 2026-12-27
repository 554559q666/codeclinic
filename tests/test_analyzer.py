import json
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from analyzer import (
    InputError,
    complete_analysis,
    load_source_file,
    prepare_analysis,
    source_for_console,
    source_for_file,
)
from config import Settings
from llm_client import LLMClient
from response_parser import AnswerFormatError
from tests.mock_ollama import MockOllamaHandler, make_server
from tests.support import local_tempdir


PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = PROJECT_ROOT / "examples"


class SettingsAndServerMixin:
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
        self.settings = Settings(
            host=f"http://127.0.0.1:{self.port}",
            model="mock-qwen2.5:1.5b-instruct",
            timeout=3.0,
            data_dir=self.root / "data",
            history_limit=10,
            max_code_chars=20000,
        )
        self.client = LLMClient(self.settings.host, self.settings.model, self.settings.timeout)

    def tearDown(self):
        self.temp.cleanup()


class FileLoadingTests(unittest.TestCase):
    def setUp(self):
        self.temp = local_tempdir()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_rejects_non_py_suffix(self):
        path = self.root / "note.txt"
        path.write_text("print(1)", encoding="utf-8")
        with self.assertRaises(InputError) as ctx:
            load_source_file(path)
        self.assertIn("只接受 .py", str(ctx.exception))

    def test_reports_missing_file(self):
        with self.assertRaises(InputError) as ctx:
            load_source_file(self.root / "missing.py")
        self.assertIn("找不到文件", str(ctx.exception))

    def test_reports_directory(self):
        path = self.root / "folder.py"
        path.mkdir()
        with self.assertRaises(InputError) as ctx:
            load_source_file(path)
        self.assertIn("不是普通文件", str(ctx.exception))

    def test_reads_utf8_file(self):
        path = self.root / "demo.py"
        path.write_text('print("你好")\n', encoding="utf-8")
        self.assertIn("你好", load_source_file(path))

    def test_respects_pep263_encoding_cookie(self):
        path = self.root / "gbk_demo.py"
        path.write_bytes("# -*- coding: gbk -*-\nname = '中文'\n".encode("gbk"))
        self.assertIn("中文", load_source_file(path))

    def test_invalid_encoding_is_friendly_input_error(self):
        path = self.root / "broken.py"
        path.write_bytes(b"name = '\xff\xfe'\n")
        with self.assertRaises(InputError) as ctx:
            load_source_file(path)
        self.assertIn("读取源文件失败", str(ctx.exception))

    def test_source_labels_are_readable(self):
        console = source_for_console()
        self.assertEqual(console["type"], "console")
        self.assertEqual(console["label"], "控制台粘贴")
        path = self.root / "a.py"
        path.write_text("x = 1", encoding="utf-8")
        source = source_for_file(path)
        self.assertEqual(source["path"], str(path))
        self.assertTrue(source["label"].endswith("a.py"))


class PreparationTests(unittest.TestCase):
    def settings(self, max_chars=50):
        return Settings("http://localhost", "mock", 1.0, Path("data"), 5, max_chars)

    def test_empty_input_does_not_reach_model(self):
        with self.assertRaises(InputError) as ctx:
            prepare_analysis("  \n\t", source_for_console(), self.settings())
        self.assertIn("输入为空", str(ctx.exception))
        self.assertIn("未调用模型", str(ctx.exception))

    def test_too_long_input_is_rejected(self):
        with self.assertRaises(InputError) as ctx:
            prepare_analysis("x = 1\n" * 20, source_for_console(), self.settings(30))
        self.assertIn("超过上限", str(ctx.exception))

    def test_prepared_contains_static_result_and_messages(self):
        prepared = prepare_analysis(
            "def f()\n    pass\n", source_for_console(), self.settings(1000)
        )
        self.assertTrue(prepared.check_result["has_issue"])
        self.assertIn("【修改建议】", prepared.messages[1]["content"])


class PipelineTests(SettingsAndServerMixin, unittest.TestCase):
    CASES = {
        "01_missing_colon.py": {"has_issue": True, "labels": {"语句块冒号"}, "summary": "机械问题：语句块冒号"},
        "02_unclosed_parenthesis.py": {"has_issue": True, "labels": {"括号配对"}, "summary": "机械问题：括号配对"},
        "03_bracket_type_mismatch.py": {"has_issue": True, "labels": {"括号配对"}, "summary": "机械问题：括号配对"},
        "04_string_comment_brackets.py": {"has_issue": False, "labels": set(), "summary": "机械检查通过"},
        "05_mutable_default.py": {"has_issue": False, "labels": set(), "summary": "机械检查通过"},
        "06_empty_average.py": {"has_issue": False, "labels": set(), "summary": "机械检查通过"},
        "07_indentation_error.py": {"has_issue": False, "labels": set(), "summary": "机械检查通过"},
        "08_correct_basic.py": {"has_issue": False, "labels": set(), "summary": "机械检查通过"},
        "09_nested_loop_break.py": {"has_issue": False, "labels": set(), "summary": "机械检查通过"},
        "10_shadow_builtin.py": {"has_issue": False, "labels": set(), "summary": "机械检查通过"},
    }

    def test_all_ten_examples_end_to_end(self):
        base = datetime(2026, 12, 27, 20, 30, tzinfo=timezone(timedelta(hours=8)))
        for index, (name, expected) in enumerate(self.CASES.items()):
            with self.subTest(name=name):
                code = load_source_file(EXAMPLES / name)
                prepared = prepare_analysis(
                    code, source_for_file(EXAMPLES / name), self.settings
                )
                actual_labels = {
                    check["name"]
                    for check in prepared.check_result["checks"]
                    if check["status"] == "error"
                }
                self.assertEqual(prepared.check_result["has_issue"], expected["has_issue"])
                self.assertEqual(actual_labels, expected["labels"])
                outcome = complete_analysis(
                    prepared,
                    self.client,
                    self.settings,
                    now=base + timedelta(seconds=index),
                )
                self.assertTrue(outcome.path.exists())
                self.assertEqual(list(outcome.sections), ["问题位置", "原因", "修改建议"])
                self.assertTrue(outcome.record["problem_summary"].startswith(expected["summary"]))
                saved = json.loads(outcome.path.read_text(encoding="utf-8"))
                self.assertEqual(saved["code"], code)
                self.assertEqual(saved["model"]["sections"]["修改建议"], outcome.sections["修改建议"])
                self.assertIn("checker_version", saved["static_check"])
                self.assertIn("answer_raw", saved["model"])
                self.assertIn("+08:00", saved["analyzed_at"])

    def test_correct_example_does_not_get_invented_error(self):
        code = load_source_file(EXAMPLES / "08_correct_basic.py")
        prepared = prepare_analysis(code, source_for_file(EXAMPLES / "08_correct_basic.py"), self.settings)
        outcome = complete_analysis(prepared, self.client, self.settings)
        self.assertIn("未发现", outcome.sections["问题位置"])
        self.assertIn("无需修改", outcome.sections["修改建议"])

    def test_string_and_comment_case_is_not_flagged(self):
        code = load_source_file(EXAMPLES / "04_string_comment_brackets.py")
        prepared = prepare_analysis(code, source_for_file(EXAMPLES / "04_string_comment_brackets.py"), self.settings)
        self.assertFalse(prepared.check_result["has_issue"])
        self.assertIn("03 |", prepared.messages[1]["content"])

    def test_format_failure_is_quarantined_not_saved_to_history(self):
        prepared = prepare_analysis(
            "# MOCK_BAD_FORMAT\nx = 1\n", source_for_console(), self.settings
        )
        with self.assertRaises(AnswerFormatError) as ctx:
            complete_analysis(prepared, self.client, self.settings)
        error_path = ctx.exception.error_path
        self.assertIsNotNone(error_path)
        self.assertTrue(error_path.exists())
        payload = json.loads(error_path.read_text(encoding="utf-8"))
        self.assertIn("error", payload)
        self.assertIn("修改建议", payload["model"]["answer_raw"])
        self.assertFalse(self.settings.history_dir.exists() and any(self.settings.history_dir.glob("*.json")))


if __name__ == "__main__":
    unittest.main()
