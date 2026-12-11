"""Optional private audio and model-candidate APIs for the Admin Training Center.

All binary data is stored in private S3-compatible object storage. No local disk or
public bucket is used. Deployment is deliberately disabled unless an operator
explicitly enables a non-production candidate loader.
"""
import hashlib
import hmac
import json
import os
import uuid
from datetime import datetime, timezone
from typing import Generator

import boto3
from botocore.config import Config
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from accounts_projects import Base
from admin_training import (
    AdminUser, TrainingRecord, admin_from_token, db_session, worker_auth,
)

router = APIRouter(prefix="/api/admin", tags=["admin training extensions"])


def initialize_admin_training_extensions() -> None:
    """Create extension tables using the shared SQLAlchemy metadata."""
    from accounts_projects import engine
    if engine is not None:
        Base.metadata.create_all(bind=engine)
AUDIO_MAX_BYTES = int(os.getenv("TFAI_AUDIO_MAX_BYTES", str(25 * 1024 * 1024)))
AUDIO_TYPES = {"audio/wav", "audio/x-wav", "audio/mpeg", "audio/mp4", "audio/ogg", "audio/webm", "audio/flac"}
LANGUAGES = {"swa", "eng", "hau", "yor", "ibo", "amh", "zul"}


class AudioAsset(Base):
    __tablename__ = "tfai_audio_assets"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    object_key: Mapped[str] = mapped_column(String(512), unique=True, index=True)
    original_name: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    language: Mapped[str] = mapped_column(String(8), index=True)
    status: Mapped[str] = mapped_column(String(24), default="uploaded", index=True)
    transcript: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("tfai_admin_users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class ModelCandidate(Base):
    __tablename__ = "tfai_model_candidates"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    object_key: Mapped[str] = mapped_column(String(512))
    sha256: Mapped[str] = mapped_column(String(64))
    manifest_json: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="rejected", index=True)
    created_by_job: Mapped[int] = mapped_column(Integer, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class AudioTranscript(BaseModel):
    transcript: str = Field(min_length=1, max_length=16000)
    reviewer_hint: str = Field(default="", max_length=500)


class CandidateCreate(BaseModel):
    version: str = Field(min_length=3, max_length=100, pattern=r"^[A-Za-z0-9._-]+$")
    object_key: str = Field(min_length=5, max_length=512)
    sha256: str = Field(pattern=r"^[a-fA-F0-9]{64}$")
    job_id: int
    manifest: dict


def _s3():
    bucket = os.getenv("TFAI_PRIVATE_BUCKET", "").strip()
    endpoint = os.getenv("TFAI_S3_ENDPOINT", "").strip()
    key = os.getenv("TFAI_S3_ACCESS_KEY_ID", "").strip()
    secret = os.getenv("TFAI_S3_SECRET_ACCESS_KEY", "").strip()
    if not all((bucket, endpoint, key, secret)):
        raise HTTPException(status_code=503, detail="Private object storage is not configured.")
    client = boto3.client(
        "s3", endpoint_url=endpoint, aws_access_key_id=key,
        aws_secret_access_key=secret, region_name=os.getenv("TFAI_S3_REGION", "auto"),
        config=Config(signature_version="s3v4"),
    )
    return client, bucket


def _audio_json(row: AudioAsset):
    return {"id": row.id, "language": row.language, "original_name": row.original_name,
            "content_type": row.content_type, "size_bytes": row.size_bytes,
            "sha256": row.sha256, "status": row.status, "transcript": row.transcript,
            "created_at": row.created_at.isoformat()}


@router.post("/audio", status_code=201)
async def upload_audio(
    language: str,
    file: UploadFile = File(...),
    admin: AdminUser = Depends(admin_from_token),
    db: Session = Depends(db_session),
):
    language = language.strip().lower()
    if language not in LANGUAGES:
        raise HTTPException(status_code=422, detail="Unsupported language.")
    content_type = (file.content_type or "").lower()
    if content_type not in AUDIO_TYPES:
        raise HTTPException(status_code=415, detail="Unsupported audio type.")
    data = await file.read(AUDIO_MAX_BYTES + 1)
    if not data or len(data) > AUDIO_MAX_BYTES:
        raise HTTPException(status_code=413, detail=f"Audio must be between 1 byte and {AUDIO_MAX_BYTES} bytes.")
    digest = hashlib.sha256(data).hexdigest()
    object_key = f"tfai/audio/{uuid.uuid4().hex}"
    client, bucket = _s3()
    try:
        client.put_object(Bucket=bucket, Key=object_key, Body=data, ContentType=content_type,
                          Metadata={"sha256": digest, "language": language})
    except Exception:
        raise HTTPException(status_code=502, detail="Private audio storage upload failed.")
    row = AudioAsset(object_key=object_key, original_name=(file.filename or "audio")[:255],
                     content_type=content_type, size_bytes=len(data), sha256=digest,
                     language=language, status="uploaded", created_by=admin.id)
    db.add(row)
    db.commit()
    db.refresh(row)
    return _audio_json(row)


@router.get("/audio")
def list_audio(admin: AdminUser = Depends(admin_from_token), db: Session = Depends(db_session)):
    rows = db.scalars(select(AudioAsset).order_by(AudioAsset.created_at.desc()).limit(100)).all()
    return [_audio_json(row) for row in rows]


@router.post("/worker/audio/claim", dependencies=[Depends(worker_auth)])
def claim_audio(db: Session = Depends(db_session)):
    row = db.scalar(select(AudioAsset).where(AudioAsset.status == "uploaded")
                    .order_by(AudioAsset.created_at).with_for_update(skip_locked=True))
    if row is None:
        return {"audio": None}
    client, bucket = _s3()
    try:
        url = client.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": row.object_key}, ExpiresIn=900)
    except Exception:
        raise HTTPException(status_code=502, detail="Could not create private audio download URL.")
    row.status = "transcribing"
    db.commit()
    return {"audio": _audio_json(row), "download_url": url}


@router.post("/worker/audio/{audio_id}/transcript", dependencies=[Depends(worker_auth)])
def save_audio_transcript(audio_id: int, data: AudioTranscript, db: Session = Depends(db_session)):
    row = db.get(AudioAsset, audio_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Audio asset not found.")
    if row.status != "transcribing":
        raise HTTPException(status_code=409, detail="Audio is not in the transcribing state.")
    row.transcript = data.transcript.strip()
    row.status = "pending_review"
    record = TrainingRecord(language=row.language, task_type="conversation",
                            prompt="[Audio transcription] " + (data.reviewer_hint.strip() or "Review the transcribed audio."),
                            response=row.transcript, status="pending_review",
                            native_review_attested=False, created_by=row.created_by)
    db.add(record)
    db.commit()
    return {"audio": _audio_json(row), "training_record_id": record.id,
            "message": "Transcript saved as pending review; it is not eligible for SFT until approved."}


def _evaluation_passes(manifest: dict) -> tuple[bool, list[str]]:
    failures = []
    required = ("base_model_version", "candidate_model_version", "evaluation_dataset_id",
                "metrics", "languages", "artifact_sha256")
    for key in required:
        if key not in manifest:
            failures.append(f"missing:{key}")
    metrics = manifest.get("metrics") if isinstance(manifest.get("metrics"), dict) else {}
    # Conservative gates: require all metrics to be supplied and no regression
    # against the declared baseline. Values are losses/errors where lower is better.
    for metric in ("eval_loss", "language_coverage"):
        if metric not in metrics:
            failures.append(f"missing_metric:{metric}")
    if metrics.get("eval_loss") is not None and float(metrics["eval_loss"]) <= 0:
        failures.append("invalid_eval_loss")
    if metrics.get("base_eval_loss") is None or metrics.get("eval_loss") is None:
        failures.append("missing_base_candidate_comparison")
    elif float(metrics["eval_loss"]) >= float(metrics["base_eval_loss"]):
        failures.append("candidate_did_not_improve_eval_loss")
    if int(metrics.get("language_coverage", 0)) < 7:
        failures.append("incomplete_language_metric_coverage")
    languages = set(manifest.get("languages") or [])
    if not LANGUAGES.issubset(languages):
        failures.append("incomplete_language_coverage")
    if manifest.get("artifact_sha256") and manifest.get("artifact_sha256") != manifest.get("candidate_sha256", manifest.get("artifact_sha256")):
        failures.append("artifact_hash_mismatch")
    return not failures, failures


@router.post("/worker/candidates/upload-url", dependencies=[Depends(worker_auth)])
def candidate_upload_url(payload: dict):
    version = str(payload.get("version", "")).strip()
    digest = str(payload.get("sha256", "")).lower()
    if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
        raise HTTPException(status_code=422, detail="A valid SHA-256 digest is required.")
    if not version or len(version) > 100 or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-" for ch in version):
        raise HTTPException(status_code=422, detail="Invalid candidate version.")
    client, bucket = _s3()
    key = f"tfai/candidates/{version}/{uuid.uuid4().hex}.pt"
    try:
        url = client.generate_presigned_url("put_object", Params={"Bucket": bucket, "Key": key, "ContentType": "application/octet-stream", "Metadata": {"sha256": digest}}, ExpiresIn=900)
    except Exception:
        raise HTTPException(status_code=502, detail="Could not create private candidate upload URL.")
    return {"object_key": key, "upload_url": url, "expires_in": 900}


@router.post("/worker/candidates", status_code=201, dependencies=[Depends(worker_auth)])
def register_candidate(data: CandidateCreate, db: Session = Depends(db_session)):
    job = db.get(__import__("admin_training").TrainingJob, data.job_id)
    if job is None or job.status != "running":
        raise HTTPException(status_code=409, detail="Candidate must be submitted by an active training job.")
    if db.scalar(select(ModelCandidate).where(ModelCandidate.version == data.version)):
        raise HTTPException(status_code=409, detail="Candidate version already exists.")
    if data.manifest.get("artifact_sha256") != data.sha256:
        raise HTTPException(status_code=422, detail="Artifact SHA-256 does not match evaluation manifest.")
    client, bucket = _s3()
    try:
        stored = client.head_object(Bucket=bucket, Key=data.object_key)
    except Exception:
        raise HTTPException(status_code=404, detail="Candidate artifact is not present in private storage.")
    if int(stored.get("ContentLength", 0)) <= 0:
        raise HTTPException(status_code=422, detail="Candidate artifact is empty.")
    # Verify the actual private object bytes; S3 user metadata alone is not a checksum.
    digest = hashlib.sha256()
    try:
        body = client.get_object(Bucket=bucket, Key=data.object_key)["Body"]
        for chunk in iter(lambda: body.read(1024 * 1024), b""):
            digest.update(chunk)
        body.close()
    except Exception:
        raise HTTPException(status_code=502, detail="Could not verify candidate artifact bytes.")
    if digest.hexdigest() != data.sha256:
        raise HTTPException(status_code=422, detail="Candidate artifact SHA-256 verification failed.")
    passed, failures = _evaluation_passes(data.manifest)
    row = ModelCandidate(version=data.version, object_key=data.object_key, sha256=data.sha256,
                         manifest_json=json.dumps(data.manifest, ensure_ascii=False),
                         status="passed" if passed else "rejected", created_by_job=data.job_id)
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "version": row.version, "status": row.status, "gate_failures": failures}


@router.get("/candidates")
def list_candidates(admin: AdminUser = Depends(admin_from_token), db: Session = Depends(db_session)):
    rows = db.scalars(select(ModelCandidate).order_by(ModelCandidate.created_at.desc()).limit(100)).all()
    return [{"id": r.id, "version": r.version, "sha256": r.sha256, "status": r.status,
             "manifest": json.loads(r.manifest_json), "created_at": r.created_at.isoformat()} for r in rows]


_STAGING_BASE_MODEL = None
_STAGING_ACTIVE_CANDIDATE_ID = None


def _runtime_module():
    # main owns the active model and generation lock; this import occurs only on
    # an authenticated staging action, avoiding a startup circular import.
    import main
    return main


@router.post("/candidates/{candidate_id}/stage")
def stage_candidate(candidate_id: int, admin: AdminUser = Depends(admin_from_token), db: Session = Depends(db_session)):
    global _STAGING_BASE_MODEL, _STAGING_ACTIVE_CANDIDATE_ID
    if os.getenv("TFAI_ENABLE_STAGING_CANDIDATE_LOADER", "").lower() != "true":
        raise HTTPException(status_code=503, detail="Staging candidate loader is disabled; enable it on the staging service only.")
    row = db.get(ModelCandidate, candidate_id)
    if row is None or row.status != "passed":
        raise HTTPException(status_code=409, detail="Only evaluation-passing candidates can be activated.")
    if _STAGING_ACTIVE_CANDIDATE_ID is not None:
        raise HTTPException(status_code=409, detail="Rollback the currently active candidate before staging another.")
    runtime = _runtime_module()
    if runtime.model is None or not runtime.model_config:
        raise HTTPException(status_code=503, detail="Staging base model is not ready.")
    client, bucket = _s3()
    import tempfile
    from pathlib import Path
    try:
        with tempfile.TemporaryDirectory(prefix="tfai-candidate-") as temp:
            artifact = Path(temp) / "candidate.pt"
            client.download_file(bucket, row.object_key, str(artifact))
            digest = hashlib.sha256(artifact.read_bytes()).hexdigest()
            if not hmac.compare_digest(digest, row.sha256):
                raise HTTPException(status_code=422, detail="Candidate SHA-256 verification failed at activation.")
            candidate = runtime.TanzaniaFoundationAI(runtime.model_config)
            state = __import__("torch").load(artifact, map_location=runtime.DEVICE, weights_only=True)
            candidate.load_state_dict(state, strict=True)
            del state
            candidate.to(runtime.DEVICE)
            candidate.eval()
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(status_code=422, detail=f"Candidate could not be loaded strictly: {type(error).__name__}.")
    with runtime.generation_lock:
        if _STAGING_ACTIVE_CANDIDATE_ID is not None:
            raise HTTPException(status_code=409, detail="Another candidate was activated concurrently.")
        _STAGING_BASE_MODEL = runtime.model
        runtime.model = candidate
        _STAGING_ACTIVE_CANDIDATE_ID = row.id
        row.status = "active_staging"
        db.commit()
    return {"id": row.id, "version": row.version, "status": row.status,
            "message": "Candidate is active in this Staging process. Restarting the service restores the base checkpoint."}


@router.post("/candidates/{candidate_id}/rollback")
def rollback_candidate(candidate_id: int, admin: AdminUser = Depends(admin_from_token), db: Session = Depends(db_session)):
    global _STAGING_BASE_MODEL, _STAGING_ACTIVE_CANDIDATE_ID
    if os.getenv("TFAI_ENABLE_STAGING_CANDIDATE_LOADER", "").lower() != "true":
        raise HTTPException(status_code=503, detail="Staging candidate loader is disabled.")
    row = db.get(ModelCandidate, candidate_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Candidate not found.")
    if _STAGING_ACTIVE_CANDIDATE_ID != row.id or _STAGING_BASE_MODEL is None:
        raise HTTPException(status_code=409, detail="This candidate is not the active in-memory Staging model.")
    runtime = _runtime_module()
    with runtime.generation_lock:
        runtime.model = _STAGING_BASE_MODEL
        _STAGING_BASE_MODEL = None
        _STAGING_ACTIVE_CANDIDATE_ID = None
        row.status = "rolled_back"
        db.commit()
    return {"id": row.id, "version": row.version, "status": row.status,
            "message": "Staging runtime restored its original base model."}
