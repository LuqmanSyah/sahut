"""Skema awal Sahut."""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import VECTOR

revision = "0001"
down_revision = None

_REASON_CHECK = (
    "reason IN ('human_request', 'complaint', 'order_specific', 'ai_unavailable', "
    "'not_found', 'conflicting_sources', 'unverified_answer')"
)


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "admins",
        sa.Column("id", sa.UUID, primary_key=True),
        sa.Column("email", sa.Text, nullable=False, unique=True),
        sa.Column("password_hash", sa.Text, nullable=False),
    )
    op.create_table(
        "admin_sessions",
        sa.Column("id", sa.UUID, primary_key=True),
        sa.Column("admin_id", sa.UUID, sa.ForeignKey("admins.id"), nullable=False),
        sa.Column("token_hash", sa.Text, nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "documents",
        sa.Column("id", sa.UUID, primary_key=True),
        sa.Column("type", sa.Text, nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("type IN ('faq', 'catalog', 'policy')", name="type"),
    )
    op.create_table(
        "document_versions",
        sa.Column("id", sa.UUID, primary_key=True),
        sa.Column(
            "document_id", sa.UUID, sa.ForeignKey("documents.id"), nullable=False
        ),
        sa.Column("version_no", sa.Integer, nullable=False),
        sa.Column("filename", sa.Text, nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("error_message", sa.Text),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('processing', 'active', 'replaced', 'failed')", name="status"
        ),
    )
    op.create_index(
        "uq_document_versions_active",
        "document_versions",
        ["document_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_table(
        "conversations",
        sa.Column("id", sa.UUID, primary_key=True),
        sa.Column("token_hash", sa.Text, nullable=False, unique=True),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('ai_active', 'waiting_admin', 'admin_active', 'resolved')",
            name="status",
        ),
    )
    op.create_table(
        "messages",
        sa.Column("id", sa.UUID, primary_key=True),
        sa.Column(
            "conversation_id",
            sa.UUID,
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("seq", sa.Integer, nullable=False),
        sa.Column("sender", sa.Text, nullable=False),
        sa.Column("admin_id", sa.UUID, sa.ForeignKey("admins.id")),
        sa.Column("client_message_id", sa.UUID),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "sender IN ('customer', 'ai', 'admin', 'system')", name="sender"
        ),
        sa.UniqueConstraint("conversation_id", "client_message_id"),
        sa.UniqueConstraint("conversation_id", "seq"),
    )
    op.create_index("ix_messages_client_message_id", "messages", ["client_message_id"])
    op.create_table(
        "ai_decisions",
        sa.Column("id", sa.UUID, primary_key=True),
        sa.Column(
            "message_id",
            sa.UUID,
            sa.ForeignKey("messages.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("matched_rule", sa.Text),
        sa.Column("top_score", sa.REAL),
        sa.Column("intent", sa.Text),
        sa.Column("answer_status", sa.Text),
        sa.Column("outcome", sa.Text, nullable=False),
        sa.Column("reason", sa.Text),
        sa.Column("model", sa.Text),
        sa.Column("latency_ms", sa.Integer, nullable=False),
        sa.Column("raw_output", sa.Text),
        sa.Column("verification_error", sa.Text),
        sa.Column("llm_error", sa.Text),
        sa.CheckConstraint(
            "intent IN ('general_question', 'complaint', 'human_request', "
            "'order_specific', 'small_talk')",
            name="intent",
        ),
        sa.CheckConstraint(
            "answer_status IN ('answered', 'not_found', 'conflicting')",
            name="answer_status",
        ),
        sa.CheckConstraint(
            "outcome IN ('answered', 'small_talk', 'handoff')", name="outcome"
        ),
        sa.CheckConstraint(_REASON_CHECK, name="reason"),
        sa.CheckConstraint(
            "llm_error IN ('timeout', 'connection', 'server_error', 'rate_limited', "
            "'daily_quota', 'invalid_output', 'request_error')",
            name="llm_error",
        ),
    )
    op.create_table(
        "handoffs",
        sa.Column("id", sa.UUID, primary_key=True),
        sa.Column(
            "conversation_id",
            sa.UUID,
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "trigger_message_id",
            sa.UUID,
            sa.ForeignKey("messages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("summary", sa.Text),
        sa.Column("summary_status", sa.Text, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("first_reply_at", sa.DateTime(timezone=True)),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(_REASON_CHECK, name="reason"),
        sa.CheckConstraint(
            "summary_status IN ('pending', 'ready', 'fallback')", name="summary_status"
        ),
    )
    op.create_index(
        "uq_handoffs_open",
        "handoffs",
        ["conversation_id"],
        unique=True,
        postgresql_where=sa.text("resolved_at IS NULL"),
    )
    op.create_index("ix_handoffs_created_at", "handoffs", ["created_at"])
    op.create_table(
        "failed_questions",
        sa.Column("id", sa.UUID, primary_key=True),
        sa.Column(
            "handoff_id",
            sa.UUID,
            sa.ForeignKey("handoffs.id", ondelete="SET NULL"),
            unique=True,
        ),
        sa.Column("question", sa.Text, nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('new', 'draft', 'approved', 'ignored')", name="status"
        ),
    )
    op.create_table(
        "knowledge_answers",
        sa.Column("id", sa.UUID, primary_key=True),
        sa.Column(
            "failed_question_id",
            sa.UUID,
            sa.ForeignKey("failed_questions.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("question", sa.Text, nullable=False),
        sa.Column("draft_answer", sa.Text),
        sa.Column("approved_answer", sa.Text),
        sa.Column("is_active", sa.Boolean, nullable=False),
        sa.Column("approved_by", sa.UUID, sa.ForeignKey("admins.id")),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "knowledge_chunks",
        sa.Column("id", sa.UUID, primary_key=True),
        sa.Column(
            "document_version_id", sa.UUID, sa.ForeignKey("document_versions.id")
        ),
        sa.Column(
            "knowledge_answer_id",
            sa.UUID,
            sa.ForeignKey("knowledge_answers.id", ondelete="CASCADE"),
        ),
        sa.Column("heading", sa.Text, nullable=False),
        sa.Column("content", sa.Text, nullable=False),
        sa.Column("embedding", VECTOR(384), nullable=False),
        sa.Column("embedding_model", sa.Text, nullable=False),
        sa.Column("is_active", sa.Boolean, nullable=False),
        sa.CheckConstraint(
            "num_nonnulls(document_version_id, knowledge_answer_id) = 1", name="source"
        ),
    )
    op.create_table(
        "message_sources",
        sa.Column(
            "message_id",
            sa.UUID,
            sa.ForeignKey("messages.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("position", sa.SmallInteger, primary_key=True),
        sa.Column(
            "chunk_id",
            sa.UUID,
            sa.ForeignKey("knowledge_chunks.id", ondelete="SET NULL"),
        ),
        sa.Column("source_label", sa.Text, nullable=False),
        sa.Column("score", sa.REAL, nullable=False),
    )
    op.create_table(
        "llm_usage_daily",
        sa.Column("usage_date", sa.Date, primary_key=True),
        sa.Column("purpose", sa.Text, primary_key=True),
        sa.Column("request_count", sa.Integer, nullable=False),
        sa.Column("input_tokens", sa.Integer, nullable=False),
        sa.Column("output_tokens", sa.Integer, nullable=False),
        sa.Column(
            "quota_exhausted", sa.Boolean, server_default=sa.false(), nullable=False
        ),
        sa.CheckConstraint("purpose IN ('answer', 'summary')", name="purpose"),
    )

    op.execute("""
        CREATE FUNCTION check_chunk_approval() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.is_active AND NEW.knowledge_answer_id IS NOT NULL AND EXISTS (
                SELECT 1 FROM knowledge_answers
                WHERE id = NEW.knowledge_answer_id AND approved_at IS NULL
            ) THEN
                RAISE EXCEPTION 'Jawaban admin belum disetujui.' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER check_chunk_approval
        BEFORE INSERT OR UPDATE ON knowledge_chunks
        FOR EACH ROW EXECUTE FUNCTION check_chunk_approval()
    """)
    op.execute("""
        CREATE FUNCTION delete_unapproved_questions() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            DELETE FROM failed_questions AS q
            WHERE q.handoff_id = OLD.id AND NOT EXISTS (
                SELECT 1 FROM knowledge_answers
                WHERE failed_question_id = q.id AND approved_at IS NOT NULL
            );
            RETURN OLD;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER delete_unapproved_questions
        BEFORE DELETE ON handoffs
        FOR EACH ROW EXECUTE FUNCTION delete_unapproved_questions()
    """)


def downgrade() -> None:
    op.drop_table("llm_usage_daily")
    op.drop_table("message_sources")
    op.drop_table("knowledge_chunks")
    op.execute("DROP FUNCTION check_chunk_approval()")
    op.drop_table("knowledge_answers")
    op.drop_table("failed_questions")
    op.drop_table("handoffs")
    op.execute("DROP FUNCTION delete_unapproved_questions()")
    op.drop_table("ai_decisions")
    op.drop_table("messages")
    op.drop_table("conversations")
    op.drop_table("document_versions")
    op.drop_table("documents")
    op.drop_table("admin_sessions")
    op.drop_table("admins")
