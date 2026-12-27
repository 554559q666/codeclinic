import unittest

from static_checker import (
    check_block_colons,
    check_brackets,
    format_check_report,
    mask_literals_and_comments,
    run_static_checks,
)


class BracketTests(unittest.TestCase):
    def test_nested_brackets_are_balanced(self):
        result = check_brackets("data = {'a': [1, (2 + 3)]}")
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["issues"], [])

    def test_unclosed_opener_reports_line_and_column(self):
        result = check_brackets("x = 1\ny = f(g(2)")
        self.assertEqual(result["status"], "error")
        self.assertEqual(len(result["issues"]), 1)
        self.assertIn("第 2 行第 6 列", result["issues"][0]["message"])
        self.assertIn("未闭合", result["issues"][0]["message"])

    def test_extra_closer_is_reported(self):
        result = check_brackets("x = 1\ny = 2)")
        self.assertEqual(result["status"], "error")
        self.assertIn("多余", result["issues"][0]["message"])
        self.assertIn("第 2 行第 6 列", result["issues"][0]["message"])

    def test_mismatched_types_are_reported(self):
        result = check_brackets("x = items[0)")
        self.assertEqual(result["status"], "error")
        self.assertIn("类型不匹配", result["issues"][0]["message"])

    def test_strings_and_comments_are_masked(self):
        code = 'a = "(]"\nb = \'[)}\'  # ) ] }\nc = """{[( ]}"""\nd = (1 + 2)'
        self.assertEqual(check_brackets(code)["status"], "pass")

    def test_escaped_quote_does_not_end_string_early(self):
        code = 's = "a \\" ( [ {"\nx = (1)'
        self.assertEqual(check_brackets(code)["status"], "pass")

    def test_fstring_brackets_are_treated_as_string_content(self):
        # 这是本实现明确采用的简化规则，不代表完整 f-string 语法分析。
        code = 's = f"提醒（{name}）：(括号) [列表]"'
        self.assertEqual(check_brackets(code)["status"], "pass")

    def test_masking_preserves_length_and_newlines(self):
        code = 'x = "abc"\n# comment\ny = 1'
        masked = mask_literals_and_comments(code)
        self.assertEqual(len(masked), len(code))
        self.assertEqual(masked.count("\n"), code.count("\n"))
        self.assertNotIn("abc", masked)
        self.assertNotIn("comment", masked)


class ColonTests(unittest.TestCase):
    def test_common_headers_pass(self):
        code = (
            "class A:\n"
            "    def f(self, x):\n"
            "        if x > 0:\n"
            "            return x\n"
            "        elif x == 0:\n"
            "            return 0\n"
            "        else:\n"
            "            return -x\n"
        )
        result = check_block_colons(code)
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["header_count"], 5)

    def test_loop_and_exception_headers_pass(self):
        code = (
            "try:\n"
            "    while True:\n"
            "        for x in [1, 2]:\n"
            "            with open('x') as f:\n"
            "                break\n"
            "except OSError:\n"
            "    pass\n"
            "finally:\n"
            "    pass\n"
        )
        self.assertEqual(check_block_colons(code)["status"], "pass")

    def test_missing_def_colon(self):
        result = check_block_colons("def add(a, b)\n    return a + b\n")
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["issues"][0]["line"], 1)
        self.assertIn("'def'", result["issues"][0]["message"])

    def test_missing_else_colon(self):
        result = check_block_colons("if x:\n    pass\nelse\n    pass\n")
        self.assertEqual(result["status"], "error")
        self.assertIn("'else'", result["issues"][0]["message"])

    def test_single_line_suite_with_colon_passes(self):
        self.assertEqual(check_block_colons("if ready: run()")["status"], "pass")

    def test_multiline_header_with_colon_passes(self):
        code = "def area(\n    width,\n    height,\n):\n    return width * height\n"
        result = check_block_colons(code)
        self.assertEqual(result["status"], "pass")
        self.assertEqual(result["header_count"], 1)

    def test_multiline_header_without_colon_reports_start_line(self):
        code = "value = 1\ndef area(\n    width,\n    height,\n)\n    return 0\n"
        result = check_block_colons(code)
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["issues"][0]["line"], 2)

    def test_backslash_continuation_is_joined(self):
        code = "if first and \\\n    second:\n    pass\n"
        self.assertEqual(check_block_colons(code)["status"], "pass")

    def test_slice_colon_does_not_count_as_block_colon(self):
        result = check_block_colons("if items[1:2]\n    pass\n")
        self.assertEqual(result["status"], "error")

    def test_dict_colon_inside_brackets_does_not_count(self):
        result = check_block_colons("if mapping == {'a': 1}\n    pass\n")
        self.assertEqual(result["status"], "error")

    def test_walrus_colon_is_not_block_colon(self):
        result = check_block_colons("if (n := 3)\n    pass\n")
        self.assertEqual(result["status"], "error")

    def test_comment_colon_does_not_count(self):
        result = check_block_colons("if ready  # ignore: me\n    pass\n")
        self.assertEqual(result["status"], "error")

    def test_string_colon_does_not_count(self):
        result = check_block_colons('if "ready:"\n    pass\n')
        self.assertEqual(result["status"], "error")

    def test_keyword_prefix_in_identifier_is_not_a_header(self):
        code = "if_flag = True\nclass_name = 'A'\nfor_item = 1\n"
        result = check_block_colons(code)
        self.assertEqual(result["header_count"], 0)
        self.assertEqual(result["status"], "pass")


class AggregateTests(unittest.TestCase):
    def test_run_static_checks_structure_and_report(self):
        result = run_static_checks("def f()\n    return (1\n")
        self.assertTrue(result["has_issue"])
        self.assertEqual(result["issue_count"], 2)
        report = format_check_report(result)
        self.assertIn("机械检查发现 2 处问题", report)
        self.assertIn("[异常] 括号配对", report)
        self.assertIn("[异常] 语句块冒号", report)

    def test_clean_code_reports_pass(self):
        result = run_static_checks("def add(a, b):\n    return a + b\n")
        self.assertFalse(result["has_issue"])
        self.assertEqual(result["summary"], "机械检查通过，未发现括号或语句块冒号问题。")


if __name__ == "__main__":
    unittest.main()
