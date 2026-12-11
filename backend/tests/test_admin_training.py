"""Regression tests for the isolated admin training API.

Uses a temporary SQLite database; no Render database or production service is touched.
"""
import json
import os
import tempfile
import unittest

_DB_FILE = tempfile.NamedTemporaryFile(prefix="tfai-admin-tests-", suffix=".sqlite3", delete=False)
_DB_FILE.close()
os.environ["DATABASE_URL"] = "sqlite:///" + _DB_FILE.name
os.environ["JWT_SECRET_KEY"] = "test-only-secret-that-is-not-used-outside-this-process"
os.environ["TFAI_ADMIN_EMAIL"] = "admin@tfai-test.org"
os.environ["TFAI_ADMIN_PASSWORD"] = "test-password-not-for-production"
os.environ["TFAI_TRAINING_WORKER_TOKEN"] = "test-worker-token"

from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import delete
from accounts_projects import Base
import admin_training as admin_api


class AdminTrainingApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=admin_api.engine)

    def setUp(self):
        self.db = admin_api.SessionLocal()
        for model in (admin_api.TrainingJob, admin_api.TrainingRecord, admin_api.AdminUser):
            self.db.execute(delete(model))
        self.db.commit()
        self.admin = admin_api.AdminUser(
            email="admin@tfai-test.org",
            password_hash=admin_api.password_hash.hash("correct-test-password"),
            active=True,
        )
        self.db.add(self.admin)
        self.db.commit()
        self.db.refresh(self.admin)

    def tearDown(self):
        self.db.close()

    def _approved_record(self, index, language=None):
        languages = sorted(admin_api.LANGUAGES)
        language = language or languages[index % len(languages)]
        record = admin_api.TrainingRecord(
            language=language, task_type="conversation",
            prompt=f"{language} prompt {index}", response=f"{language} answer {index}",
            status="approved", reviewer="Admin reviewer",
            native_review_attested=False, created_by=self.admin.id,
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return record

    def test_login_and_invalid_password(self):
        result = admin_api.admin_login(
            admin_api.AdminLogin(email="admin@tfai-test.org", password="correct-test-password"), self.db
        )
        self.assertEqual(result["expires_in"], 28800)
        credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=result["access_token"])
        self.assertEqual(admin_api.admin_from_token(credentials=credentials, db=self.db).email, "admin@tfai-test.org")
        with self.assertRaises(HTTPException) as error:
            admin_api.admin_login(admin_api.AdminLogin(email="admin@tfai-test.org", password="wrong"), self.db)
        self.assertEqual(error.exception.status_code, 401)

    def test_invalid_token_is_rejected(self):
        credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials="not-a-jwt")
        with self.assertRaises(HTTPException) as error:
            admin_api.admin_from_token(credentials=credentials, db=self.db)
        self.assertEqual(error.exception.status_code, 401)

    def test_new_records_are_pending_and_language_is_validated(self):
        result = admin_api.create_record(
            admin_api.RecordCreate(language="SWA", prompt="Habari?", response="Nzuri."),
            admin=self.admin, db=self.db,
        )
        self.assertEqual(result["status"], "pending_review")
        with self.assertRaises(HTTPException) as error:
            admin_api.create_record(
                admin_api.RecordCreate(language="fra", prompt="Bonjour", response="Salut"),
                admin=self.admin, db=self.db,
            )
        self.assertEqual(error.exception.status_code, 422)

    def test_admin_review_can_approve_without_native_attestation(self):
        record = self._approved_record(1)
        record.status = "pending_review"
        self.db.commit()
        request = admin_api.RecordReview(decision="approved", reviewer="Admin reviewer", native_review_attested=False)
        result = admin_api.review_record(record.id, request, admin=self.admin, db=self.db)
        self.assertEqual(result["status"], "approved")
        self.assertFalse(result["native_review_attested"])

    def test_training_requires_at_least_32_strict_approvals(self):
        for i in range(31):
            self._approved_record(i)
        with self.assertRaises(HTTPException) as error:
            admin_api.create_training_job(admin=self.admin, db=self.db)
        self.assertEqual(error.exception.status_code, 409)
        self.assertEqual(error.exception.detail["strict_approved_records"], 31)

    def test_snapshot_excludes_unverified_records(self):
        for i in range(32):
            self._approved_record(i)
        self.db.add(admin_api.TrainingRecord(
            language="swa", task_type="conversation", prompt="unverified",
            response="must not train", status="pending_review",
            native_review_attested=False, created_by=self.admin.id,
        ))
        self.db.commit()
        result = admin_api.create_training_job(admin=self.admin, db=self.db)
        self.assertEqual(result["status"], "queued")
        snapshot = json.loads(self.db.get(admin_api.TrainingJob, result["id"]).dataset_snapshot_json)
        self.assertEqual(len(snapshot), 32)
        self.assertNotIn("unverified", [row["prompt"] for row in snapshot])
        self.assertEqual({language: sum(row["language"] == language for row in snapshot)
                          for language in admin_api.LANGUAGES}.__len__(), 7)

    def test_worker_auth_and_cancelled_job_cannot_be_resurrected(self):
        admin_api.worker_auth(x_tfai_worker_token="test-worker-token")
        with self.assertRaises(HTTPException) as error:
            admin_api.worker_auth(x_tfai_worker_token="wrong-token")
        self.assertEqual(error.exception.status_code, 401)
        for i in range(32):
            self._approved_record(i)
        result = admin_api.create_training_job(admin=self.admin, db=self.db)
        claimed = admin_api.worker_claim(db=self.db)
        self.assertEqual(claimed["job"]["id"], result["id"])
        job = self.db.get(admin_api.TrainingJob, result["id"])
        job.status = "cancelled"
        self.db.commit()
        with self.assertRaises(HTTPException) as error:
            admin_api.worker_update_job(result["id"], {"status": "running", "progress": 10}, db=self.db)
        self.assertEqual(error.exception.status_code, 409)


if __name__ == "__main__":
    unittest.main()
