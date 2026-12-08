"""Cloud accounts and private project storage for TFAI.

Requires DATABASE_URL and JWT_SECRET_KEY in the backend environment.
"""
import os
from datetime import datetime, timedelta, timezone
import json
from typing import Generator, Literal

import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from pwdlib import PasswordHash
from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, UniqueConstraint, create_engine, inspect, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "").strip()
JWT_ALGORITHM = "HS256"
TOKEN_HOURS = 12

if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg://", 1)
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg://", 1)

engine = create_engine(DATABASE_URL, pool_pre_ping=True) if DATABASE_URL else None
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False) if engine else None
password_hash = PasswordHash.recommended()
bearer = HTTPBearer(auto_error=False)
router = APIRouter(prefix="/api", tags=["accounts and projects"])


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "tfai_users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(512))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    projects: Mapped[list["Project"]] = relationship(back_populates="owner", cascade="all, delete-orphan")


class Project(Base):
    __tablename__ = "tfai_projects"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("tfai_users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    content: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    owner: Mapped[User] = relationship(back_populates="projects")


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=4000)
    content: str = Field(default="", max_length=200000)


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=4000)
    content: str | None = Field(default=None, max_length=200000)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: EmailStr
    created_at: datetime


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    description: str
    content: str
    created_at: datetime
    updated_at: datetime


def require_database() -> None:
    if engine is None or SessionLocal is None:
        raise HTTPException(status_code=503, detail="Cloud database is not configured. Set DATABASE_URL.")
    if not JWT_SECRET_KEY:
        raise HTTPException(status_code=503, detail="Account security is not configured. Set JWT_SECRET_KEY.")


def get_db() -> Generator[Session, None, None]:
    require_database()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def make_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": str(user.id), "iat": now, "exp": now + timedelta(hours=TOKEN_HOURS)},
        JWT_SECRET_KEY,
        algorithm=JWT_ALGORITHM,
    )


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in is required.")
    try:
        payload = jwt.decode(credentials.credentials, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
        user_id = int(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired. Please sign in again.")
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account not found.")
    return user


@router.post("/auth/register")
def register(data: RegisterRequest, db: Session = Depends(get_db)):
    email = str(data.email).lower().strip()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user = User(email=email, password_hash=password_hash.hash(data.password))
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"access_token": make_token(user), "token_type": "bearer", "user": UserOut.model_validate(user)}


@router.post("/auth/login")
def login(data: LoginRequest, db: Session = Depends(get_db)):
    email = str(data.email).lower().strip()
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not password_hash.verify(data.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Email or password is incorrect.")
    return {"access_token": make_token(user), "token_type": "bearer", "user": UserOut.model_validate(user)}


@router.get("/auth/me", response_model=UserOut)
def me(user: User = Depends(current_user)):
    return user


@router.get("/projects", response_model=list[ProjectOut])
def list_projects(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return list(db.scalars(select(Project).where(Project.owner_id == user.id).order_by(Project.updated_at.desc())))


@router.post("/projects", response_model=ProjectOut, status_code=201)
def create_project(data: ProjectCreate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    project = Project(owner_id=user.id, name=data.name.strip(), description=data.description, content=data.content)
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


@router.get("/projects/{project_id}", response_model=ProjectOut)
def get_project(project_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    project = db.scalar(select(Project).where(Project.id == project_id, Project.owner_id == user.id))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    return project


@router.patch("/projects/{project_id}", response_model=ProjectOut)
def update_project(project_id: int, data: ProjectUpdate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    project = db.scalar(select(Project).where(Project.id == project_id, Project.owner_id == user.id))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    for key, value in data.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(project, key, value.strip() if key == "name" else value)
    db.commit()
    db.refresh(project)
    return project


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    project = db.scalar(select(Project).where(Project.id == project_id, Project.owner_id == user.id))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    db.delete(project)
    db.commit()


def initialize_database() -> None:
    if engine is not None:
        Base.metadata.create_all(bind=engine)
        # Additive, backward-compatible migration for databases created before
        # conversation language existed. Existing chats default to Kiswahili.
        columns = {column["name"] for column in inspect(engine).get_columns("tfai_conversations")}
        if "language" not in columns:
            with engine.begin() as connection:
                connection.execute(text(
                    "ALTER TABLE tfai_conversations "
                    "ADD COLUMN language VARCHAR(2) NOT NULL DEFAULT 'sw'"
                ))


# ---------------------------------------------------------
# Private cloud conversation history
# ---------------------------------------------------------
class Conversation(Base):
    __tablename__ = "tfai_conversations"
    __table_args__ = (UniqueConstraint("owner_id", "client_id", name="uq_tfai_conversation_owner_client"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("tfai_users.id", ondelete="CASCADE"), index=True)
    client_id: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(120), default="New chat")
    messages_json: Mapped[str] = mapped_column(Text, default="[]")
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    language: Mapped[str] = mapped_column(String(2), default="sw", nullable=False)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("tfai_projects.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))


class ConversationMessage(BaseModel):
    role: str = Field(pattern="^(user|assistant|system)$")
    content: str = Field(max_length=20000)


class ConversationUpsert(BaseModel):
    client_id: str = Field(min_length=1, max_length=64)
    title: str = Field(default="New chat", min_length=1, max_length=120)
    messages: list[ConversationMessage] = Field(default_factory=list, max_length=500)
    language: Literal["sw", "en"] = "sw"
    pinned: bool = False
    archived: bool = False
    project_id: int | None = None


class ConversationPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    language: Literal["sw", "en"] | None = None
    pinned: bool | None = None
    archived: bool | None = None
    project_id: int | None = None
    messages: list[ConversationMessage] | None = Field(default=None, max_length=500)


def conversation_output(item: Conversation) -> dict:
    try:
        messages = json.loads(item.messages_json or "[]")
    except (TypeError, ValueError):
        messages = []
    return {
        "id": item.client_id,
        "client_id": item.client_id,
        "title": item.title,
        "language": item.language if item.language in ("sw", "en") else "sw",
        "messages": messages,
        "pinned": item.pinned,
        "archived": item.archived,
        "project_id": item.project_id,
        "updated_at": item.updated_at.isoformat() if item.updated_at else None,
    }


def validate_owned_project(db: Session, user: User, project_id: int | None) -> None:
    if project_id is None:
        return
    project = db.scalar(select(Project).where(Project.id == project_id, Project.owner_id == user.id))
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")


@router.get("/conversations")
def list_conversations(user: User = Depends(current_user), db: Session = Depends(get_db)):
    items = db.scalars(
        select(Conversation).where(Conversation.owner_id == user.id)
        .order_by(Conversation.updated_at.desc())
    ).all()
    return [conversation_output(item) for item in items]


@router.post("/conversations")
def upsert_conversation(data: ConversationUpsert, user: User = Depends(current_user), db: Session = Depends(get_db)):
    validate_owned_project(db, user, data.project_id)
    item = db.scalar(select(Conversation).where(
        Conversation.owner_id == user.id, Conversation.client_id == data.client_id
    ))
    messages = [message.model_dump() for message in data.messages]
    if item is None:
        item = Conversation(owner_id=user.id, client_id=data.client_id)
        db.add(item)
    item.title = data.title.strip() or "New chat"
    item.language = data.language
    item.messages_json = json.dumps(messages, ensure_ascii=False)
    item.pinned = data.pinned
    item.archived = data.archived
    item.project_id = data.project_id
    item.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(item)
    return conversation_output(item)


@router.patch("/conversations/{client_id}")
def patch_conversation(client_id: str, data: ConversationPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    item = db.scalar(select(Conversation).where(
        Conversation.owner_id == user.id, Conversation.client_id == client_id
    ))
    if item is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    changes = data.model_dump(exclude_unset=True)
    if "project_id" in changes:
        validate_owned_project(db, user, changes["project_id"])
    for key, value in changes.items():
        if key == "messages" and value is not None:
            value = [message.model_dump() for message in data.messages]
            item.messages_json = json.dumps(value, ensure_ascii=False)
        elif key == "title" and value is not None:
            item.title = value.strip() or "New chat"
        elif key != "messages":
            setattr(item, key, value)
    item.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(item)
    return conversation_output(item)


@router.delete("/conversations/{client_id}", status_code=204)
def delete_conversation(client_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    item = db.scalar(select(Conversation).where(
        Conversation.owner_id == user.id, Conversation.client_id == client_id
    ))
    if item is None:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    db.delete(item)
    db.commit()
