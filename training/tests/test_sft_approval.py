import unittest

from training.approval import is_approved, unique_approved


class NativeReviewGateTests(unittest.TestCase):
    def approved_record(self, **overrides):
        record = {
            "id": "TFAI-TEST-001",
            "review_status": "approved",
            "quality_review": {
                "structure": "passed",
                "meaning": "passed",
                "language_review": "native_speaker_reviewed",
                "reviewer": "qualified-reviewer-001",
            },
            "messages": [
                {"role": "user", "content": "Habari?"},
                {"role": "assistant", "content": "Nzuri."},
            ],
        }
        record.update(overrides)
        return record

    def test_native_reviewed_approved_record_passes(self):
        self.assertTrue(is_approved(self.approved_record()))

    def test_initial_manual_review_is_not_enough(self):
        record = self.approved_record()
        record["quality_review"]["language_review"] = "initial_manual_review"
        self.assertFalse(is_approved(record))

    def test_missing_reviewer_is_not_enough(self):
        record = self.approved_record()
        record["quality_review"]["reviewer"] = ""
        self.assertFalse(is_approved(record))

    def test_pending_record_is_excluded_even_if_native_reviewed(self):
        record = self.approved_record(review_status="pending_native_review")
        self.assertFalse(is_approved(record))

    def test_unique_approved_uses_review_gate(self):
        approved = self.approved_record()
        initial = self.approved_record(id="TFAI-TEST-002")
        initial["quality_review"]["language_review"] = "initial_manual_review"
        pending = self.approved_record(id="TFAI-TEST-003", review_status="pending")
        self.assertEqual(unique_approved([approved, initial, pending]), [approved])


if __name__ == "__main__":
    unittest.main()
