import json
import unittest
from pathlib import Path

from tests.support import local_tempdir
from storage import (
    list_history,
    make_record_id,
    save_analysis,
    save_model_error,
)


def sample_record(record_id, minute, summary="机械检查通过｜未发现错误"):
    return {
        "schema_version": 1,
        "record_id": record_id,
        "analyzed_at": f"2026-12-27T20:{minute:02d}:00+08:00",
        "source": {"type": "console", "label": "控制台粘贴"},
        "code": "x = 1\n",
        "static_check": {"has_issue": False, "checks": []},
        "model": {
            "name": "mock",
            "host": "http://127.0.0.1",
            "elapsed_ms": 12,
            "answer_raw": "原始回答",
            "sections": {
                "问题位置": "未发现确定性问题。",
                "原因": "代码结构完整。",
                "修改建议": "无需修改。",
            },
        },
        "problem_summary": summary,
    }


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = local_tempdir()
        self.root = Path(self.temp.name)
        self.history = self.root / "history"

    def tearDown(self):
        self.temp.cleanup()

    def test_record_id_contains_microseconds(self):
        self.assertRegex(make_record_id(), r"^\d{8}_\d{6}_\d{6}$")

    def test_save_uses_utf8_without_ascii_escaping(self):
        path = save_analysis(sample_record("20261227_200100_000000", 1), self.history)
        text = path.read_text(encoding="utf-8")
        self.assertIn("未发现确定性问题", text)
        self.assertNotIn("\\u672a", text)
        self.assertTrue(path.name.endswith(".json"))

    def test_roundtrip_preserves_sections_and_code(self):
        record = sample_record("20261227_200100_000000", 1)
        path = save_analysis(record, self.history)
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["code"], "x = 1\n")
        self.assertEqual(data["model"]["sections"]["修改建议"], "无需修改。")
        self.assertEqual(list_history(self.history).entries[0].sections["原因"], "代码结构完整。")

    def test_duplicate_record_id_gets_unique_file(self):
        record = sample_record("fixed_id", 1)
        first = save_analysis(record, self.history)
        second = save_analysis(record, self.history)
        self.assertNotEqual(first, second)
        self.assertEqual(second.name, "fixed_id_1.json")

    def test_directory_is_created_automatically(self):
        path = save_analysis(sample_record("new_dir", 1), self.history)
        self.assertTrue(path.exists())
        self.assertTrue(self.history.is_dir())

    def test_no_temp_file_is_left(self):
        save_analysis(sample_record("x", 1), self.history)
        self.assertEqual(list(self.history.glob("*.tmp")), [])

    def test_missing_directory_returns_empty(self):
        listing = list_history(self.history)
        self.assertEqual(listing.entries, [])
        self.assertEqual(listing.skipped, [])

    def test_valid_records_are_sorted_newest_first(self):
        save_analysis(sample_record("a", 1, "旧记录"), self.history)
        save_analysis(sample_record("b", 3, "新记录"), self.history)
        save_analysis(sample_record("c", 2, "中间记录"), self.history)
        listing = list_history(self.history)
        self.assertEqual([e.summary for e in listing.entries], ["新记录", "中间记录", "旧记录"])

    def test_limit_is_applied(self):
        for minute in range(1, 6):
            save_analysis(sample_record(f"r{minute}", minute), self.history)
        listing = list_history(self.history, limit=2)
        self.assertEqual(len(listing.entries), 2)
        self.assertEqual(listing.entries[0].record_id, "r5")

    def test_corrupt_json_is_skipped_with_name(self):
        save_analysis(sample_record("good", 1), self.history)
        (self.history / "broken.json").write_text("{not valid json", encoding="utf-8")
        listing = list_history(self.history)
        self.assertEqual(len(listing.entries), 1)
        self.assertEqual(listing.skipped, ["broken.json"])

    def test_non_object_json_is_skipped(self):
        (self.history).mkdir(parents=True)
        (self.history / "list.json").write_text("[1, 2, 3]", encoding="utf-8")
        listing = list_history(self.history)
        self.assertEqual(listing.entries, [])
        self.assertEqual(listing.skipped, ["list.json"])

    def test_missing_sections_are_skipped(self):
        record = sample_record("bad", 1)
        del record["model"]["sections"]["原因"]
        (self.history).mkdir(parents=True)
        (self.history / "bad.json").write_text(
            json.dumps(record, ensure_ascii=False), encoding="utf-8"
        )
        listing = list_history(self.history)
        self.assertEqual(listing.entries, [])
        self.assertEqual(listing.skipped, ["bad.json"])

    def test_utf8_bom_is_accepted(self):
        save_analysis(sample_record("bom", 1), self.history)
        path = next(self.history.glob("*.json"))
        path.write_text(path.read_text(encoding="utf-8"), encoding="utf-8-sig")
        self.assertEqual(len(list_history(self.history).entries), 1)

    def test_model_error_payload_is_saved_separately(self):
        path = save_model_error(
            {"answer_raw": "缺字段", "error": "解析失败"}, self.root / "errors"
        )
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["error"], "解析失败")
        self.assertTrue(path.exists())


if __name__ == "__main__":
    unittest.main()
