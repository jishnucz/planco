"""Relational persistence (SQLAlchemy 2). SQLite by default; set DATABASE_URL
for PostgreSQL (e.g. postgresql+psycopg://user:pass@host/db)."""
from __future__ import annotations

from typing import Optional

import datetime as dt
import hashlib
import shutil
import uuid
from pathlib import Path

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, LargeBinary, String, Text, create_engine, delete, inspect, select, text, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from app import config


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _uuid() -> str:
    return uuid.uuid4().hex


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    password_hash: Mapped[str] = mapped_column(String(300))
    profile: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)  # phone, role, licence no., office address
    ai_keys: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)  # the person's own AI keys, encrypted (app/userkeys.py)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)


class PasswordReset(Base):
    """A one-hour link to set a new password ("Forgot password?"); only its hash is kept."""
    __tablename__ = "password_resets"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    used: Mapped[int] = mapped_column(Integer, default=0)


class Token(Base):
    __tablename__ = "tokens"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(300))
    model: Mapped[dict] = mapped_column(JSON)  # working copy (canonical building model)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    # server-side undo / redo stacks of revision numbers, so history survives refreshes and restarts
    history: Mapped[dict] = mapped_column(JSON, default=lambda: {"undo": [], "redo": []})
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)
    share_token: Mapped[Optional[str]] = mapped_column(String(48), nullable=True, default=None)  # read-only link for a client


class PlanComment(Base):
    """A comment a client left on a shared plan (name as they typed it). Only the plan's owner sees it."""
    __tablename__ = "plan_comments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    author: Mapped[str] = mapped_column(String(80), default="")
    text: Mapped[str] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(Integer, default=0)  # the plan revision the client was looking at
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Revision(Base):
    """Every saved state of a project's working model."""
    __tablename__ = "revisions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(60), default="")
    model: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Version(Base):
    __tablename__ = "versions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(String(300), default="")
    kind: Mapped[str] = mapped_column(String(30), default="manual")
    model: Mapped[dict] = mapped_column(JSON)
    created_by: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Artifact(Base):
    __tablename__ = "artifacts"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(10))
    filename: Mapped[str] = mapped_column(String(300))
    storage_key: Mapped[str] = mapped_column(String(500))
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)


class SiteIssue(Base):
    """A problem found on site: what, where, who fixes it, and where it stands (with photos)."""
    __tablename__ = "site_issues"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    location: Mapped[str] = mapped_column(String(200), default="")  # e.g. "Ground Floor: Kitchen"
    details: Mapped[str] = mapped_column(Text, default="")
    assigned_to: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(30), default="open")  # open, in_progress, awaiting_inspection, resolved
    photos: Mapped[list] = mapped_column(JSON, default=list)  # [{"key", "sha256", "filename", "media"}]
    history: Mapped[list] = mapped_column(JSON, default=list)  # [{"at", "by", "status", "note"}]
    created_by: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(String(32), index=True)
    user_id: Mapped[str] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(60))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Feedback(Base):
    """A message to the app's owner: "Send feedback" (signed in) or the contact form (anyone). Read with: python -m app.admin feedback."""
    __tablename__ = "feedback"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[str]] = mapped_column(String(32), index=True, nullable=True)  # None: the contact form
    name: Mapped[str] = mapped_column(String(100), default="")  # contact form only (an account has its own)
    email: Mapped[str] = mapped_column(String(320), default="")
    text: Mapped[str] = mapped_column(Text)
    page: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(String(32), index=True)
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)


def make_engine(url: str | None = None):
    url = url or config.DATABASE_URL
    if url.startswith("sqlite:///"):
        Path(url.replace("sqlite:///", "")).parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(conn, _record):  # WAL: reads never wait for a save; a slow save makes others wait, not fail
            cur = conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA busy_timeout=30000")
            cur.close()
        return engine
    if url.startswith(("postgres://", "postgresql://")):  # hosted Postgres (e.g. Neon) gives this form: use the psycopg 3 driver
        url = "postgresql+psycopg://" + url.split("://", 1)[1]
    # Neon's pooled address (-pooler) is PgBouncer in transaction mode: no server-side prepared statements there
    args = {"prepare_threshold": None} if "-pooler." in url else {}
    return create_engine(url, pool_pre_ping=True, connect_args=args)


class StoredFile(Base):
    """A file people uploaded, kept in the database too (KBP_FILES_IN_DB=1): a free host wipes its disk on restart."""
    __tablename__ = "stored_files"
    key: Mapped[str] = mapped_column(String(400), primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_now)


class StoredFileMissing(FileNotFoundError):
    """A stored file the database still lists is not on disk any more."""


class LocalObjectStore:
    """Content-addressed local storage. Swap for an S3-compatible store in production."""

    def __init__(self, root: Path, engine=None):
        self.root = root
        self.engine = engine  # set: uploads are also kept in the database and restored from it when the disk lost them
        root.mkdir(parents=True, exist_ok=True)

    def put_file(self, src: Path, key_prefix: str, keep: bool = False) -> tuple[str, str, int]:
        """keep: an upload (cannot be made again), so it is also kept in the database when that is switched on."""
        data = src.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        key = f"{key_prefix}/{digest[:2]}/{digest}{src.suffix}"
        dest = self.root / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            shutil.copyfile(src, dest)
        if keep and self.engine is not None:
            with self.engine.begin() as conn:
                if conn.execute(select(StoredFile.key).where(StoredFile.key == key)).first() is None:
                    conn.execute(StoredFile.__table__.insert().values(key=key, data=data, created_at=_now()))
        return key, digest, len(data)

    def path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if self.root.resolve() not in p.parents:
            raise ValueError("invalid storage key")
        if not p.is_file():  # e.g. a free host whose disk is wiped on restart: the record outlives the file
            row = None
            if self.engine is not None:
                with self.engine.connect() as conn:
                    row = conn.execute(select(StoredFile.data).where(StoredFile.key == key)).first()
            if row is None:
                raise StoredFileMissing(key)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(row[0])  # back from the database
        return p

    def forget(self, key_prefix: str) -> None:
        """Remove the database copies under a prefix (a deleted plan's files)."""
        if self.engine is not None:
            with self.engine.begin() as conn:
                conn.execute(delete(StoredFile).where(StoredFile.key.startswith(key_prefix)))


class Database:
    def _add_missing_columns(self, engine) -> None:
        """Minimal forward migration for development databases: add new nullable
        columns introduced by newer versions (no data is rewritten)."""
        insp = inspect(engine)
        with engine.begin() as conn:
            for table in Base.metadata.sorted_tables:
                if not insp.has_table(table.name):
                    continue
                existing = {c["name"] for c in insp.get_columns(table.name)}
                for col in table.columns:
                    if col.name not in existing:
                        ddl = col.type.compile(dialect=engine.dialect)
                        conn.execute(text(f'ALTER TABLE {table.name} ADD COLUMN {col.name} {ddl}'))

    def __init__(self, url: str | None = None, storage_dir: Path | None = None):
        self.engine = make_engine(url)
        # tables are created / upgraded over the direct connection when there is one (Neon: not through the pooler)
        schema = make_engine(config.DATABASE_URL_UNPOOLED) if url is None and config.DATABASE_URL_UNPOOLED else self.engine
        Base.metadata.create_all(schema)
        self._add_missing_columns(schema)
        if schema is not self.engine:
            schema.dispose()
        self.Session = sessionmaker(self.engine, expire_on_commit=False)
        self.store = LocalObjectStore(storage_dir or config.STORAGE_DIR, self.engine if config.FILES_IN_DB else None)
