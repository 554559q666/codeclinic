import unittest

from response_parser import (
    AnswerFormatError,
    build_messages,
    format_sections,
    parse_sections,
)
from static_checker import run_static_checks


class PromptTests(unittest.TestCase):
    def test_prompt_contains_numbered_code_and_check_result(self):
        code = "def f()\n    return 1\n"
        messages = build_messages(code, run_static_checks(code), "examples/demo.py")
        self.assertEqual(messages[0]["role"], "system")
        self.assertEqual(messages[1]["role"], "user")
        prompt = messages[1]["content"]
        self.assertIn("examples/demo.py", prompt)
        self.assertIn("01 | def f()", prompt)
        self.assertIn("机械检查发现 1 处问题", prompt)
        self.assertIn("【问题位置】", prompt)
        self.assertIn("【原因】", prompt)
        self.assertIn("【修改建议】", prompt)
        self.assertIn("不要重写整段代码", prompt)
        self.assertIn("每段控制在 180 字以内", prompt)

    def test_prompt_marks_correctness_rule(self):
        messages = build_messages("x = 1", run_static_checks("x = 1"))
        self.assertIn("未发现确定性问题", messages[1]["content"])
        self.assertIn("不要为了凑满三段而硬找错误", messages[1]["content"])


class ParserTests(unittest.TestCase):
    STANDARD = """【问题位置】
第 2 行缺少冒号。
【原因】
def 语句头必须用冒号结束。
【修改建议】
在第 2 行末尾补上 `:`。"""

    def test_standard_sections(self):
        sections = parse_sections(self.STANDARD)
        self.assertEqual(list(sections), ["问题位置", "原因", "修改建议"])
        self.assertEqual(sections["问题位置"], "第 2 行缺少冒号。")
        self.assertIn("冒号", sections["原因"])

    def test_inline_content_after_colon_header(self):
        raw = "问题位置：第 2 行。\n原因：缺少冒号。\n修改建议：补上冒号。"
        sections = parse_sections(raw)
        self.assertEqual(sections["问题位置"], "第 2 行。")
        self.assertEqual(sections["修改建议"], "补上冒号。")

    def test_inline_content_after_bracket_header(self):
        raw = "【问题位置】第 2 行。\n【原因】缺少冒号。\n【修改建议】补上冒号。"
        sections = parse_sections(raw)
        self.assertEqual(sections["原因"], "缺少冒号。")

    def test_markdown_decorations_are_accepted(self):
        raw = (
            "**问题位置**\n第 2 行。\n"
            "## 原因\n缺少冒号。\n"
            "### 【修改建议】\n补上冒号。"
        )
        sections = parse_sections(raw)
        self.assertEqual(sections["问题位置"], "第 2 行。")
        self.assertEqual(sections["修改建议"], "补上冒号。")

    def test_outer_code_fence_is_removed(self):
        raw = "```text\n" + self.STANDARD + "\n```"
        self.assertEqual(parse_sections(raw)["原因"], "def 语句头必须用冒号结束。")

    def test_leading_preamble_is_ignored_if_sections_are_complete(self):
        raw = "下面是分析结果：\n\n" + self.STANDARD
        self.assertTrue(parse_sections(raw)["修改建议"])

    def test_missing_section_raises(self):
        raw = "【问题位置】\n第 2 行。\n【原因】\n缺少冒号。"
        with self.assertRaises(AnswerFormatError) as ctx:
            parse_sections(raw)
        self.assertIn("修改建议", str(ctx.exception))
        self.assertEqual(ctx.exception.raw_response, raw)

    def test_empty_section_raises(self):
        raw = "【问题位置】\n\n【原因】\n缺少冒号。\n【修改建议】\n补上冒号。"
        with self.assertRaises(AnswerFormatError) as ctx:
            parse_sections(raw)
        self.assertIn("没有有效内容", str(ctx.exception))

    def test_duplicate_header_raises(self):
        raw = self.STANDARD.replace("【修改建议】", "【原因】\n重复\n【修改建议】")
        with self.assertRaises(AnswerFormatError) as ctx:
            parse_sections(raw)
        self.assertIn("多次", str(ctx.exception))

    def test_wrong_order_raises(self):
        raw = "【原因】\n原因。\n【问题位置】\n位置。\n【修改建议】\n建议。"
        with self.assertRaises(AnswerFormatError) as ctx:
            parse_sections(raw)
        self.assertIn("顺序", str(ctx.exception))

    def test_empty_raw_raises(self):
        with self.assertRaises(AnswerFormatError) as ctx:
            parse_sections("   \n")
        self.assertIn("为空", str(ctx.exception))

    def test_body_sentence_starting_with_title_without_delimiter_is_not_header(self):
        raw = (
            "【问题位置】\n第 2 行。\n"
            "【原因】\n原因是缺少冒号。\n"
            "【修改建议】\n补上冒号。"
        )
        sections = parse_sections(raw)
        self.assertEqual(sections["原因"], "原因是缺少冒号。")

    def test_format_sections_keeps_order(self):
        text = format_sections(
            {"修改建议": "改法", "原因": "原因内容", "问题位置": "第一行"}
        )
        self.assertLess(text.index("【问题位置】"), text.index("【原因】"))
        self.assertLess(text.index("【原因】"), text.index("【修改建议】"))


if __name__ == "__main__":
    unittest.main()
