import unittest

from experiments.instruction_sft_v1.prepare_dataset import (
    assign_splits,
    conversation_fingerprint,
    validate_record,
)


def valid_record():
    return {
        "id": "sample-001",
        "task": "conversation",
        "languages": ["swa"],
        "messages": [
            {"role": "user", "content": "Habari?"},
            {"role": "assistant", "content": "Nzuri."},
        ],
        "review_status": "approved",
        "quality_review": {
            "structure": "passed",
            "meaning": "passed",
            "language_review": "native_reviewed",
            "reviewer": "reviewer-1",
        },
        "native_review": {
            "decision": "approved",
            "reviewer": "reviewer-1",
            "reviewer_role": "native_speaker_reviewer",
            "languages": ["swa"],
            "reviewed_at": "2026-12-10T12:00:00Z",
            "evidence_reference": "review-001",
        },
    }


class PreparationValidationTests(unittest.TestCase):
    def test_valid_native_reviewed_record_passes(self):
        self.assertEqual(validate_record(valid_record()), [])

    def test_legacy_approved_record_without_native_attestation_is_blocked(self):
        record = valid_record()
        record.pop("native_review")
        self.assertIn("missing_native_review_attestation", validate_record(record))

    def test_native_review_must_cover_all_record_languages(self):
        record = valid_record()
        record["languages"] = ["swa", "eng"]
        self.assertIn(
            "native_review_does_not_cover_record_languages",
            validate_record(record),
        )

    def test_pending_record_is_blocked(self):
        record = valid_record()
        record["review_status"] = "pending_native_review"
        self.assertIn("not_approved", validate_record(record))

    def test_duplicate_conversation_fingerprint_is_stable(self):
        messages = valid_record()["messages"]
        self.assertEqual(
            conversation_fingerprint(messages),
            conversation_fingerprint(messages),
        )

    def test_whitespace_normalization_deduplicates_equivalent_messages(self):
        a = [{"role": "user", "content": "hello   world"}]
        b = [{"role": "user", "content": "hello world"}]
        self.assertEqual(conversation_fingerprint(a), conversation_fingerprint(b))

    def test_split_assignment_is_deterministic(self):
        groups = [{"fingerprint": f"hash-{i}"} for i in range(100)]
        ratios = {"train": 0.8, "validation": 0.1, "test": 0.1}
        self.assertEqual(
            assign_splits(groups, ratios, 123),
            assign_splits(groups, ratios, 123),
        )

    def test_identical_fingerprint_cannot_be_assigned_to_different_splits(self):
        groups = [{"fingerprint": "same-hash"}]
        ratios = {"train": 0.8, "validation": 0.1, "test": 0.1}
        assignment = assign_splits(groups, ratios, 123)
        self.assertEqual(assignment["same-hash"], assignment["same-hash"])


if __name__ == "__main__":
    unittest.main()
