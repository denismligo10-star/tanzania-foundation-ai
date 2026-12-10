import json
import tempfile
import unittest
from pathlib import Path

from training.audit_v2_and_corpus import audit_jsonl


class CorpusAuditTests(unittest.TestCase):
    def audit_rows(self, rows):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.jsonl"
            path.write_text(
                "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
                encoding="utf-8",
            )
            return audit_jsonl(path)

    def test_counts_records_empty_and_malformed_lines(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.jsonl"
            path.write_text(
                '{"text":"Habari dunia"}\n'
                '{"text":""}\n'
                '{broken json}\n',
                encoding="utf-8",
            )
            result = audit_jsonl(path)
        self.assertEqual(result["records"], 2)
        self.assertEqual(result["empty_text"], 1)
        self.assertEqual(result["malformed_json"], 1)

    def test_detects_exact_duplicates_case_insensitively(self):
        result = self.audit_rows([
            {"id": "a", "text": "Habari Tanzania"},
            {"id": "b", "text": "habari tanzania"},
        ])
        self.assertEqual(result["duplicate_text_records_after_first"], 1)

    def test_reads_review_status_and_task(self):
        result = self.audit_rows([
            {"id": "a", "review_status": "approved", "task": "conversation",
             "messages": [{"role": "user", "content": "Habari"},
                          {"role": "assistant", "content": "Nzuri"}]},
            {"id": "b", "review_status": "pending_native_review",
             "task": "question_answering", "text": "Jibu"},
        ])
        self.assertEqual(result["review_status_counts"]["approved"], 1)
        self.assertEqual(result["review_status_counts"]["pending_native_review"], 1)
        self.assertEqual(result["task_counts"]["conversation"], 1)

    def test_flags_scraped_navigation_without_auto_rejecting(self):
        result = self.audit_rows([
            {"text": "PAY ATTENTION Click See First. Habari Tanzania."}
        ])
        self.assertEqual(result["content_flags_record_counts"]["navigation_or_ads"], 1)
        self.assertEqual(result["records"], 1)


if __name__ == "__main__":
    unittest.main()
