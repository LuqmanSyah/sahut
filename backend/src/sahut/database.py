from datetime import UTC, date, datetime
from typing import Annotated
from uuid import UUID, uuid4

import psycopg
from alembic import command
from alembic.config import Config
from pgvector.sqlalchemy import VECTOR
from psycopg import sql
from sqlalchemy import (
    REAL,
    URL,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    SmallInteger,
    Text,
    UniqueConstraint,
    false,
    func,
    text,
)
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .config import BACKEND, Settings
from .models import AnswerStatus, DocumentType, ErrorKind, Intent, Reason


def database_url(settings: Settings, name: str | None = None) -> URL:
    password = settings.postgres_password
    if not password or not password.get_secret_value().strip():
        raise ValueError("Isi POSTGRES_PASSWORD di .env pada root repo.")
    return URL.create(
        "postgresql+psycopg",
        username=settings.postgres_user,
        password=password.get_secret_value(),
        host=settings.postgres_host,
        port=settings.postgres_port,
        database=name if name is not None else settings.postgres_db,
    )


def create_engine(settings: Settings, name: str | None = None) -> AsyncEngine:
    return create_async_engine(
        database_url(settings, name), pool_pre_ping=True, hide_parameters=True
    )


def snapshot(engine: AsyncEngine) -> AsyncSession:
    """Sesi baca yang semua kuerinya melihat keadaan yang sama."""
    return AsyncSession(engine.execution_options(isolation_level="REPEATABLE READ"))


def migrate(settings: Settings, name: str | None = None) -> None:
    config = Config(BACKEND / "alembic.ini")
    config.attributes["url"] = database_url(settings, name)
    command.upgrade(config, "head")


def ensure_database(settings: Settings, name: str) -> None:
    url = database_url(settings, "postgres")
    params = url.translate_connect_args(username="user", database="dbname")
    with psycopg.connect(autocommit=True, **params) as connection:
        exists = connection.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (name,)
        ).fetchone()
        if not exists:
            connection.execute(
                sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name))
            )


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "pk": "pk_%(table_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
        }
    )
    type_annotation_map = {str: Text, datetime: DateTime(timezone=True), float: REAL}


PrimaryKey = Annotated[UUID, mapped_column(primary_key=True, default=uuid4)]
CreatedAt = Annotated[datetime, mapped_column(server_default=func.now())]
_REASON_CHECK = (
    "reason IN ('human_request', 'complaint', 'order_specific', 'ai_unavailable', "
    "'not_found', 'conflicting_sources', 'unverified_answer')"
)


class Admin(Base):
    __tablename__ = "admins"

    id: Mapped[PrimaryKey]
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]


class AdminSession(Base):
    __tablename__ = "admin_sessions"

    id: Mapped[PrimaryKey]
    admin_id: Mapped[UUID] = mapped_column(ForeignKey("admins.id"))
    token_hash: Mapped[str] = mapped_column(unique=True)
    expires_at: Mapped[datetime]


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("type IN ('faq', 'catalog', 'policy')", name="type"),
    )

    id: Mapped[PrimaryKey]
    type: Mapped[DocumentType] = mapped_column(Text)
    title: Mapped[str]
    is_active: Mapped[bool]
    created_at: Mapped[CreatedAt]


class DocumentVersion(Base):
    __tablename__ = "document_versions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('processing', 'active', 'replaced', 'failed')", name="status"
        ),
        Index(
            "uq_document_versions_active",
            "document_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )

    id: Mapped[PrimaryKey]
    document_id: Mapped[UUID] = mapped_column(ForeignKey("documents.id"))
    version_no: Mapped[int]
    filename: Mapped[str]
    content: Mapped[str]
    status: Mapped[str]
    error_message: Mapped[str | None]
    created_at: Mapped[CreatedAt]


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(document_version_id, knowledge_answer_id) = 1", name="source"
        ),
    )

    id: Mapped[PrimaryKey]
    document_version_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("document_versions.id")
    )
    knowledge_answer_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("knowledge_answers.id", ondelete="CASCADE")
    )
    heading: Mapped[str]
    content: Mapped[str]
    embedding: Mapped[list[float]] = mapped_column(VECTOR(384))
    embedding_model: Mapped[str]
    is_active: Mapped[bool]


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('ai_active', 'waiting_admin', 'admin_active', 'resolved')",
            name="status",
        ),
    )

    id: Mapped[PrimaryKey]
    token_hash: Mapped[str] = mapped_column(unique=True)
    status: Mapped[str]
    created_at: Mapped[CreatedAt]
    last_message_at: Mapped[datetime]


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint(
            "sender IN ('customer', 'ai', 'admin', 'system')", name="sender"
        ),
        UniqueConstraint("conversation_id", "client_message_id"),
        UniqueConstraint("conversation_id", "seq"),
    )

    id: Mapped[PrimaryKey]
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    seq: Mapped[int]
    sender: Mapped[str]
    admin_id: Mapped[UUID | None] = mapped_column(ForeignKey("admins.id"))
    client_message_id: Mapped[UUID | None] = mapped_column(index=True)
    body: Mapped[str]
    # Waktu saat ditulis. now() milik PostgreSQL adalah awal transaksi, sehingga pesan
    # yang menunggu kunci bisa tercatat sebelum percakapannya ditandai selesai.
    created_at: Mapped[CreatedAt] = mapped_column(default=lambda: datetime.now(UTC))


class AiDecision(Base):
    __tablename__ = "ai_decisions"
    __table_args__ = (
        CheckConstraint(
            "intent IN ('general_question', 'complaint', 'human_request', "
            "'order_specific', 'small_talk')",
            name="intent",
        ),
        CheckConstraint(
            "answer_status IN ('answered', 'not_found', 'conflicting')",
            name="answer_status",
        ),
        CheckConstraint(
            "outcome IN ('answered', 'small_talk', 'handoff')", name="outcome"
        ),
        CheckConstraint(_REASON_CHECK, name="reason"),
        CheckConstraint(
            "llm_error IN ('timeout', 'connection', 'server_error', 'rate_limited', "
            "'daily_quota', 'invalid_output', 'request_error')",
            name="llm_error",
        ),
    )

    id: Mapped[PrimaryKey]
    # Keputusan mengacu ke pesan pelanggan yang memicu balasan.
    message_id: Mapped[UUID] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), unique=True
    )
    matched_rule: Mapped[str | None]
    top_score: Mapped[float | None]
    intent: Mapped[Intent | None] = mapped_column(Text)
    answer_status: Mapped[AnswerStatus | None] = mapped_column(Text)
    outcome: Mapped[str]
    reason: Mapped[Reason | None] = mapped_column(Text)
    model: Mapped[str | None]
    latency_ms: Mapped[int]
    raw_output: Mapped[str | None]
    verification_error: Mapped[str | None]
    llm_error: Mapped[ErrorKind | None] = mapped_column(Text)


class MessageSource(Base):
    __tablename__ = "message_sources"

    message_id: Mapped[UUID] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True
    )
    position: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    chunk_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("knowledge_chunks.id", ondelete="SET NULL")
    )
    source_label: Mapped[str]
    score: Mapped[float]


class Handoff(Base):
    __tablename__ = "handoffs"
    __table_args__ = (
        CheckConstraint(_REASON_CHECK, name="reason"),
        CheckConstraint(
            "summary_status IN ('pending', 'ready', 'fallback')", name="summary_status"
        ),
        Index(
            "uq_handoffs_open",
            "conversation_id",
            unique=True,
            postgresql_where=text("resolved_at IS NULL"),
        ),
    )

    id: Mapped[PrimaryKey]
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    trigger_message_id: Mapped[UUID] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE")
    )
    reason: Mapped[Reason] = mapped_column(Text)
    summary: Mapped[str | None]
    summary_status: Mapped[str]
    created_at: Mapped[CreatedAt] = mapped_column(index=True)
    first_reply_at: Mapped[datetime | None]
    resolved_at: Mapped[datetime | None]


class FailedQuestion(Base):
    __tablename__ = "failed_questions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('new', 'draft', 'approved', 'ignored')", name="status"
        ),
    )

    id: Mapped[PrimaryKey]
    handoff_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("handoffs.id", ondelete="SET NULL"), unique=True
    )
    question: Mapped[str]
    status: Mapped[str]
    created_at: Mapped[CreatedAt]


class KnowledgeAnswer(Base):
    __tablename__ = "knowledge_answers"

    id: Mapped[PrimaryKey]
    failed_question_id: Mapped[UUID] = mapped_column(
        ForeignKey("failed_questions.id", ondelete="CASCADE"), unique=True
    )
    question: Mapped[str]
    draft_answer: Mapped[str | None]
    approved_answer: Mapped[str | None]
    is_active: Mapped[bool]
    approved_by: Mapped[UUID | None] = mapped_column(ForeignKey("admins.id"))
    approved_at: Mapped[datetime | None]


class LlmUsageDaily(Base):
    __tablename__ = "llm_usage_daily"
    __table_args__ = (
        CheckConstraint("purpose IN ('answer', 'summary')", name="purpose"),
    )

    usage_date: Mapped[date] = mapped_column(primary_key=True)
    purpose: Mapped[str] = mapped_column(primary_key=True)
    request_count: Mapped[int]
    input_tokens: Mapped[int]
    output_tokens: Mapped[int]
    quota_exhausted: Mapped[bool] = mapped_column(server_default=false())
