import unittest
from training.import_instruction_dataset import validate

class ImportPolicyTests(unittest.TestCase):
    def valid(self):
        return {
            "id":"TFAI-TEST-001","task":"conversation","languages":["swa"],
            "messages":[{"role":"user","content":"Habari?"},{"role":"assistant","content":"Nzuri."}],
            "review_status":"native_reviewed_approved",
            "quality_review":{"language_review":"native_speaker_reviewed","reviewer":"reviewer-1"},
            "native_attestation":{"decision":"approved","reviewer":"reviewer-1","reviewer_role":"native speaker","reviewed_at":"2026-12-11T10:00:00Z","languages_reviewed":["swa"],"evidence_reference":"review-session-001"},
            "provenance":{"source_file":"source.jsonl","source_line":1,"source_type":"human_written"}
        }
    def test_missing_attestation_is_rejected(self):
        row=self.valid(); row.pop("native_attestation")
        _, reasons=validate(row)
        self.assertIn("missing_native_attestation",reasons)
    def test_missing_provenance_is_rejected(self):
        row=self.valid(); row.pop("provenance")
        _, reasons=validate(row)
        self.assertIn("missing_provenance",reasons)
    def test_wrong_language_attestation_is_rejected(self):
        row=self.valid(); row["native_attestation"]["languages_reviewed"]=["eng"]
        _, reasons=validate(row)
        self.assertIn("native_attestation_language_mismatch",reasons)
    def test_valid_record_passes_schema_gate(self):
        row=self.valid()
        lang,reasons=validate(row)
        self.assertEqual(lang,"swa")
        self.assertEqual(reasons,[])
    def test_pending_record_is_rejected(self):
        row=self.valid(); row["review_status"]="pending_native_review"
        _, reasons=validate(row)
        self.assertIn("not_explicitly_approved",reasons)

if __name__=="__main__": unittest.main()
