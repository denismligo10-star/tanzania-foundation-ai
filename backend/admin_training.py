"""Admin-only TFAI training data and job queue.

The API persists metadata and text examples in the existing PostgreSQL database.
Large audio/model artifacts must use a private persistent object store; this module
does not pretend to persist uploads on an ephemeral Render filesystem.
"""
import hmac
import json
import os
from datetime import datetime, timezone
from typing import Generator

import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from accounts_projects import Base, SessionLocal, engine, password_hash

router = APIRouter(prefix="/api/admin", tags=["admin training"])
bearer = HTTPBearer(auto_error=False)
LANGUAGES = {"swa", "eng", "hau", "yor", "ibo", "amh", "zul"}
JWT_SECRET = os.getenv("JWT_SECRET_KEY", "").strip()
ADMIN_EMAIL = os.getenv("TFAI_ADMIN_EMAIL", "").strip().lower()
ADMIN_PASSWORD = os.getenv("TFAI_ADMIN_PASSWORD", "")
WORKER_TOKEN = os.getenv("TFAI_TRAINING_WORKER_TOKEN", "")


class AdminUser(Base):
    __tablename__ = "tfai_admin_users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(512))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class TrainingRecord(Base):
    __tablename__ = "tfai_training_records"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    language: Mapped[str] = mapped_column(String(8), index=True)
    task_type: Mapped[str] = mapped_column(String(40), default="conversation")
    prompt: Mapped[str] = mapped_column(Text)
    response: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="draft", index=True)
    reviewer: Mapped[str | None] = mapped_column(String(160), nullable=True)
    native_review_attested: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[int] = mapped_column(ForeignKey("tfai_admin_users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class TrainingJob(Base):
    __tablename__ = "tfai_training_jobs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(String(24), default="queued", index=True)
    dataset_snapshot_json: Mapped[str] = mapped_column(Text)
    base_model_version: Mapped[str] = mapped_column(String(80), default="tfai-v2-base")
    code_ref: Mapped[str] = mapped_column(String(100), default="staging/render-preview-2026-12-08")
    progress: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str] = mapped_column(Text, default="Waiting for a connected Colab worker.")
    artifact_manifest: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("tfai_admin_users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class AdminLogin(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RecordCreate(BaseModel):
    language: str
    task_type: str = Field(default="conversation", min_length=2, max_length=40)
    prompt: str = Field(min_length=1, max_length=12000)
    response: str = Field(min_length=1, max_length=16000)


class RecordReview(BaseModel):
    decision: str = Field(pattern="^(approved|rejected|quarantined)$")
    reviewer: str = Field(default="", max_length=160)
    native_review_attested: bool = False


def db_session() -> Generator[Session, None, None]:
    if engine is None or SessionLocal is None:
        raise HTTPException(status_code=503, detail="DATABASE_URL is not configured.")
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def admin_from_token(credentials: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(db_session)) -> AdminUser:
    if not JWT_SECRET:
        raise HTTPException(status_code=503, detail="JWT_SECRET_KEY is not configured.")
    if credentials is None:
        raise HTTPException(status_code=401, detail="Admin sign-in required.")
    try:
        payload = jwt.decode(credentials.credentials, JWT_SECRET, algorithms=["HS256"])
        if payload.get("role") != "tfai_admin":
            raise ValueError("wrong role")
        admin_id = int(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
        raise HTTPException(status_code=401, detail="Admin session is invalid or expired.")
    admin = db.get(AdminUser, admin_id)
    if admin is None or not admin.active:
        raise HTTPException(status_code=401, detail="Admin account is inactive.")
    return admin


def worker_auth(x_tfai_worker_token: str | None = Header(default=None)) -> None:
    expected = os.getenv("TFAI_TRAINING_WORKER_TOKEN", "")
    if not expected:
        raise HTTPException(status_code=503, detail="Training worker is not configured.")
    if not x_tfai_worker_token or not hmac.compare_digest(x_tfai_worker_token, expected):
        raise HTTPException(status_code=401, detail="Invalid worker credential.")


def record_json(row: TrainingRecord) -> dict:
    return {"id": row.id, "language": row.language, "task_type": row.task_type, "prompt": row.prompt,
            "response": row.response, "status": row.status, "reviewer": row.reviewer,
            "native_review_attested": row.native_review_attested, "created_at": row.created_at.isoformat()}


def job_json(row: TrainingJob) -> dict:
    return {"id": row.id, "status": row.status, "progress": row.progress, "message": row.message,
            "base_model_version": row.base_model_version, "code_ref": row.code_ref,
            "created_at": row.created_at.isoformat(), "updated_at": row.updated_at.isoformat()}


def initialize_admin_training() -> None:
    if engine is None or SessionLocal is None:
        print("TFAI ADMIN TRAINING: DATABASE_URL not configured; admin routes remain unavailable.")
        return
    Base.metadata.create_all(bind=engine)
    if ADMIN_EMAIL and ADMIN_PASSWORD:
        with SessionLocal() as db:
            existing = db.scalar(select(AdminUser).where(AdminUser.email == ADMIN_EMAIL))
            if existing is None:
                db.add(AdminUser(email=ADMIN_EMAIL, password_hash=password_hash.hash(ADMIN_PASSWORD)))
                db.commit()
                print("TFAI ADMIN TRAINING: initial admin account created.")
            else:
                print("TFAI ADMIN TRAINING: configured admin account already exists.")
    else:
        print("TFAI ADMIN TRAINING: set TFAI_ADMIN_EMAIL and TFAI_ADMIN_PASSWORD to provision the first admin.")


@router.post("/auth/login")
def admin_login(data: AdminLogin, db: Session = Depends(db_session)):
    if not JWT_SECRET:
        raise HTTPException(status_code=503, detail="Admin authentication is not configured.")
    admin = db.scalar(select(AdminUser).where(AdminUser.email == str(data.email).lower().strip()))
    if admin is None or not admin.active or not password_hash.verify(data.password, admin.password_hash):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    from datetime import timedelta
    now = datetime.now(timezone.utc)
    token = jwt.encode({"sub": str(admin.id), "role": "tfai_admin", "iat": now,
                        "exp": now + timedelta(hours=8)}, JWT_SECRET, algorithm="HS256")
    return {"access_token": token, "token_type": "bearer", "expires_in": 28800,
            "admin": {"id": admin.id, "email": admin.email}}


@router.get("/auth/me")
def admin_me(admin: AdminUser = Depends(admin_from_token)):
    return {"id": admin.id, "email": admin.email, "role": "admin"}


@router.get("/records")
def list_records(status_filter: str | None = None, admin: AdminUser = Depends(admin_from_token), db: Session = Depends(db_session)):
    query = select(TrainingRecord).order_by(TrainingRecord.created_at.desc()).limit(500)
    if status_filter:
        query = query.where(TrainingRecord.status == status_filter)
    rows = db.scalars(query).all()
    return [record_json(row) for row in rows]


@router.post("/records", status_code=201)
def create_record(data: RecordCreate, admin: AdminUser = Depends(admin_from_token), db: Session = Depends(db_session)):
    language = data.language.strip().lower()
    if language not in LANGUAGES:
        raise HTTPException(status_code=422, detail=f"language must be one of {sorted(LANGUAGES)}")
    row = TrainingRecord(language=language, task_type=data.task_type.strip(), prompt=data.prompt.strip(),
                         response=data.response.strip(), status="pending_review", created_by=admin.id)
    db.add(row)
    db.commit()
    db.refresh(row)
    return record_json(row)


@router.post("/records/{record_id}/review")
def review_record(record_id: int, data: RecordReview, admin: AdminUser = Depends(admin_from_token), db: Session = Depends(db_session)):
    row = db.get(TrainingRecord, record_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Training record not found.")
    if data.decision == "approved" and not data.reviewer.strip():
        raise HTTPException(status_code=422, detail="Approval requires a named human admin reviewer.")
    row.status = data.decision
    row.reviewer = admin.email
    row.native_review_attested = bool(data.native_review_attested)
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    return record_json(row)


@router.get("/overview")
def overview(admin: AdminUser = Depends(admin_from_token), db: Session = Depends(db_session)):
    from sqlalchemy import func
    counts = dict(db.execute(select(TrainingRecord.status, func.count(TrainingRecord.id)).group_by(TrainingRecord.status)).all())
    jobs = db.scalars(select(TrainingJob).order_by(TrainingJob.created_at.desc()).limit(10)).all()
    return {"records_by_status": counts, "recent_jobs": [job_json(job) for job in jobs]}


@router.post("/training-jobs", status_code=202)
def create_training_job(admin: AdminUser = Depends(admin_from_token), db: Session = Depends(db_session)):
    # Explicit human admin review is the active gate. Native-speaker attestation
    # is optional metadata, not a blocker. Pending/rejected/quarantined rows stay out.
    approved = db.scalars(select(TrainingRecord).where(TrainingRecord.status == "approved")).all()
    language_counts = {language: sum(1 for row in approved if row.language == language) for language in LANGUAGES}
    missing_languages = {language: count for language, count in language_counts.items() if count < 2}
    if len(approved) < 32 or missing_languages:
        raise HTTPException(status_code=409, detail={
            "message": "Training blocked: at least 32 strictly approved records and at least 2 records per language are required.",
            "strict_approved_records": len(approved), "required": 32,
            "language_counts": language_counts, "languages_below_minimum": missing_languages,
            "note": "Only records explicitly approved by a named admin account are eligible; pending, rejected and quarantined rows are excluded. Native-speaker attestation is optional."
        })
    snapshot = [{"id": row.id, "language": row.language, "task_type": row.task_type,
                 "prompt": row.prompt, "response": row.response, "approved_by": row.reviewer,
                 "approved_at": row.updated_at.isoformat() if row.updated_at else None} for row in approved]
    job = TrainingJob(dataset_snapshot_json=json.dumps(snapshot, ensure_ascii=False),
                      created_by=admin.id, message="Queued; waiting for an authenticated Colab worker.")
    db.add(job)
    db.commit()
    db.refresh(job)
    return job_json(job)


@router.get("/training-jobs")
def list_jobs(admin: AdminUser = Depends(admin_from_token), db: Session = Depends(db_session)):
    return [job_json(row) for row in db.scalars(select(TrainingJob).order_by(TrainingJob.created_at.desc()).limit(100)).all()]


@router.get("/training-jobs/{job_id}")
def get_job(job_id: int, admin: AdminUser = Depends(admin_from_token), db: Session = Depends(db_session)):
    row = db.get(TrainingJob, job_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Training job not found.")
    return job_json(row)


@router.post("/training-jobs/{job_id}/cancel")
def cancel_job(job_id: int, admin: AdminUser = Depends(admin_from_token), db: Session = Depends(db_session)):
    row = db.get(TrainingJob, job_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Training job not found.")
    if row.status in {"completed", "failed", "cancelled"}:
        raise HTTPException(status_code=409, detail="This job is already finished.")
    row.status = "cancelled"
    row.message = "Cancelled by admin."
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    return job_json(row)


@router.post("/worker/claim", dependencies=[Depends(worker_auth)])
def worker_claim(db: Session = Depends(db_session)):
    row = db.scalar(select(TrainingJob).where(TrainingJob.status == "queued").order_by(TrainingJob.created_at).with_for_update(skip_locked=True))
    if row is None:
        return {"job": None}
    row.status = "running"
    row.message = "Claimed by Colab worker."
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"job": job_json(row), "training_records": json.loads(row.dataset_snapshot_json)}


@router.post("/worker/jobs/{job_id}/status", dependencies=[Depends(worker_auth)])
def worker_update_job(job_id: int, payload: dict, db: Session = Depends(db_session)):
    row = db.get(TrainingJob, job_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Training job not found.")
    # A worker must not resurrect a cancelled or already terminal job.
    # Only the worker that claimed a job in the running state may update it.
    if row.status != "running":
        raise HTTPException(status_code=409, detail=f"Job is not running (current status: {row.status}).")
    status_value = str(payload.get("status", "running"))
    if status_value not in {"running", "completed", "failed"}:
        raise HTTPException(status_code=422, detail="Invalid worker job status.")
    progress = int(payload.get("progress", row.progress))
    if status_value == "completed" and (progress != 100 or not payload.get("artifact_manifest")):
        raise HTTPException(status_code=422, detail="Completion requires 100% progress and an artifact manifest.")
    if not 0 <= progress <= 100:
        raise HTTPException(status_code=422, detail="Progress must be between 0 and 100.")
    row.status = status_value
    row.progress = progress
    row.message = str(payload.get("message", ""))[:2000]
    row.artifact_manifest = json.dumps(payload.get("artifact_manifest"), ensure_ascii=False) if payload.get("artifact_manifest") else row.artifact_manifest
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    return job_json(row)
