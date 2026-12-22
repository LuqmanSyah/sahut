from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from psycopg.errors import CheckViolation, UniqueViolation
from pydantic import SecretStr
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from sahut.config import Settings
from sahut.database import (
    AiDecision,
    Base,
    Conversation,
    Document,
    DocumentVersion,
    FailedQuestion,
    Handoff,
    KnowledgeAnswer,
    KnowledgeChunk,
    LlmUsageDaily,
    Message,
    MessageSource,
    create_engine,
    database_url,
)


@pytest.mark.parametrize("password", [None, SecretStr(""), SecretStr("  ")])
def test_database_password_required(password: SecretStr | None) -> None:
    settings = Settings.model_construct(postgres_password=password)
    with pytest.raises(ValueError) as error:
        database_url(settings)
    assert str(error.value) == "Isi POSTGRES_PASSWORD di .env pada root repo."


def test_database_url() -> None:
    password = "tiruan%@:/"
    settings = Settings.model_construct(
        postgres_db="toko", postgres_password=SecretStr(password)
    )
    url = database_url(settings)
    assert url.drivername == "postgresql+psycopg"
    assert url.database == "toko"
    assert url.password == password
    assert "tiruan" not in str(url)
    engine = create_engine(settings, "toko_test")
    assert engine.url.database == "toko_test"
    assert engine.sync_engine.hide_parameters


@pytest.fixture
def session(engine: AsyncEngine) -> Iterator[Session]:
    sync_engine = create_sync_engine(
        engine.url, poolclass=NullPool, hide_parameters=True
    )
    with Session(sync_engine) as session:
        yield session


def save[T: Base](session: Session, row: T) -> T:
    session.add(row)
    session.flush()
    return row


def new_conversation(session: Session) -> Conversation:
    return save(
        session,
        Conversation(
            token_hash=uuid4().hex,
            status="ai_active",
            last_message_at=datetime.now(UTC),
        ),
    )


def new_message(conversation_id: UUID, seq: int, client_id: UUID | None) -> Message:
    return Message(
        conversation_id=conversation_id,
        seq=seq,
        sender="customer",
        client_message_id=client_id,
        body="Bagaimana cara menukar ukuran?",
    )


@pytest.fixture
def message(session: Session) -> Message:
    return save(session, new_message(new_conversation(session).id, 1, uuid4()))


def new_reply(message: Message, seq: int = 2) -> Message:
    return Message(
        conversation_id=message.conversation_id,
        seq=seq,
        sender="ai",
        body="Batas penukaran 7 hari.",
    )


def new_handoff(message: Message) -> Handoff:
    return Handoff(
        conversation_id=message.conversation_id,
        trigger_message_id=message.id,
        reason="not_found",
        summary_status="pending",
    )


def new_version(document_id: UUID, number: int) -> DocumentVersion:
    return DocumentVersion(
        document_id=document_id,
        version_no=number,
        filename="penukaran.md",
        content="Batas penukaran 7 hari.",
        status="active",
    )


@pytest.fixture
def version(session: Session) -> DocumentVersion:
    document = save(session, Document(type="policy", title="Penukaran", is_active=True))
    return save(session, new_version(document.id, 1))


def new_answer(question: FailedQuestion) -> KnowledgeAnswer:
    return KnowledgeAnswer(
        failed_question_id=question.id,
        question=question.question,
        draft_answer="Batas penukaran 7 hari.",
        is_active=False,
    )


@pytest.fixture
def draft(session: Session) -> KnowledgeAnswer:
    question = save(
        session, FailedQuestion(question="Bisa tukar ukuran?", status="draft")
    )
    return save(session, new_answer(question))


def new_chunk(
    *,
    version_id: UUID | None = None,
    answer_id: UUID | None = None,
    active: bool = True,
) -> KnowledgeChunk:
    return KnowledgeChunk(
        document_version_id=version_id,
        knowledge_answer_id=answer_id,
        heading="Penukaran ukuran",
        content="Batas penukaran 7 hari.",
        embedding=[0.1] * 384,
        embedding_model="model-tiruan",
        is_active=active,
    )


def test_migration_matches_models(session: Session) -> None:
    context = MigrationContext.configure(session.connection())
    assert compare_metadata(context, Base.metadata) == []


def test_chunk_requires_one_source(
    session: Session, version: DocumentVersion, draft: KnowledgeAnswer
) -> None:
    save(session, new_chunk(version_id=version.id))
    save(session, new_chunk(answer_id=draft.id, active=False))
    for chunk in (
        new_chunk(),
        new_chunk(version_id=version.id, answer_id=draft.id, active=False),
    ):
        with pytest.raises(IntegrityError) as error, session.begin_nested():
            save(session, chunk)
        assert isinstance(error.value.orig, CheckViolation)


def test_chunk_activation_requires_approval(
    session: Session, draft: KnowledgeAnswer
) -> None:
    with pytest.raises(IntegrityError) as error, session.begin_nested():
        save(session, new_chunk(answer_id=draft.id))
    assert isinstance(error.value.orig, CheckViolation)

    chunk = save(session, new_chunk(answer_id=draft.id, active=False))
    with pytest.raises(IntegrityError) as error, session.begin_nested():
        chunk.is_active = True
        session.flush()
    assert isinstance(error.value.orig, CheckViolation)

    draft.approved_at = datetime.now(UTC)
    draft.approved_answer = draft.draft_answer
    session.flush()
    chunk.is_active = True
    session.flush()
    save(session, new_chunk(answer_id=draft.id))
    session.refresh(chunk)
    assert chunk.is_active


def test_one_active_version_per_document(
    session: Session, version: DocumentVersion
) -> None:
    other = save(session, Document(type="faq", title="Pertanyaan", is_active=True))
    save(session, new_version(other.id, 1))
    with pytest.raises(IntegrityError) as error, session.begin_nested():
        save(session, new_version(version.document_id, 2))
    assert isinstance(error.value.orig, UniqueViolation)
    version.status = "replaced"
    session.flush()
    save(session, new_version(version.document_id, 2))


def test_one_open_handoff_per_conversation(session: Session, message: Message) -> None:
    first = save(session, new_handoff(message))
    other = save(session, new_message(new_conversation(session).id, 1, uuid4()))
    save(session, new_handoff(other))
    second = save(session, new_message(message.conversation_id, 2, uuid4()))
    with pytest.raises(IntegrityError) as error, session.begin_nested():
        save(session, new_handoff(second))
    assert isinstance(error.value.orig, UniqueViolation)
    first.resolved_at = datetime.now(UTC)
    session.flush()
    save(session, new_handoff(second))


def test_message_keys_are_unique_within_conversation(
    session: Session, message: Message
) -> None:
    client_id = message.client_message_id
    save(session, new_message(new_conversation(session).id, message.seq, client_id))
    for seq, key in [(2, client_id), (message.seq, uuid4())]:
        with pytest.raises(IntegrityError) as error, session.begin_nested():
            save(session, new_message(message.conversation_id, seq, key))
        assert isinstance(error.value.orig, UniqueViolation)
    save(session, new_message(message.conversation_id, 2, None))
    save(session, new_message(message.conversation_id, 3, None))


def test_one_decision_per_customer_message(session: Session, message: Message) -> None:
    save(session, AiDecision(message_id=message.id, outcome="answered", latency_ms=10))
    with pytest.raises(IntegrityError) as error:
        save(
            session, AiDecision(message_id=message.id, outcome="handoff", latency_ms=20)
        )
    assert isinstance(error.value.orig, UniqueViolation)


def test_source_position_is_unique_per_message(
    session: Session, message: Message
) -> None:
    for seq in (2, 3):
        reply = save(session, new_reply(message, seq))
        for position in (1, 2):
            save(
                session,
                MessageSource(
                    message_id=reply.id,
                    position=position,
                    source_label=f"Syarat {position}",
                    score=0.8,
                ),
            )
    with pytest.raises(IntegrityError) as error:
        save(
            session,
            MessageSource(
                message_id=reply.id, position=1, source_label="Batas waktu", score=0.9
            ),
        )
    assert isinstance(error.value.orig, UniqueViolation)


def test_citation_survives_chunk_deactivation_and_deletion(
    session: Session, message: Message, version: DocumentVersion
) -> None:
    chunk = save(session, new_chunk(version_id=version.id))
    reply = save(session, new_reply(message))
    source = save(
        session,
        MessageSource(
            message_id=reply.id,
            position=1,
            chunk_id=chunk.id,
            source_label=chunk.heading,
            score=0.9,
        ),
    )
    version.status = "replaced"
    chunk.is_active = False
    session.flush()
    session.refresh(source)
    assert source.chunk_id == chunk.id
    session.refresh(chunk)
    assert not chunk.is_active

    session.delete(chunk)
    session.flush()
    session.refresh(source)
    assert source.chunk_id is None
    assert source.source_label == "Penukaran ukuran"


@pytest.mark.parametrize(
    ("status", "approved"),
    [("new", False), ("draft", False), ("approved", True), ("draft", True)],
)
def test_delete_conversation(
    session: Session, message: Message, status: str, approved: bool
) -> None:
    save(
        session,
        AiDecision(
            message_id=message.id, outcome="handoff", reason="not_found", latency_ms=10
        ),
    )
    handoff = save(session, new_handoff(message))
    question = save(
        session,
        FailedQuestion(handoff_id=handoff.id, question=message.body, status=status),
    )
    if status != "new":
        answer = new_answer(question)
        if approved:
            answer.approved_at = datetime.now(UTC)
            answer.approved_answer = answer.draft_answer
        save(session, answer)
        chunk = save(session, new_chunk(answer_id=answer.id, active=approved))
    reply = save(session, new_reply(message))
    save(
        session,
        MessageSource(
            message_id=reply.id, position=1, source_label="Penukaran", score=0.8
        ),
    )
    conversation = session.get(Conversation, message.conversation_id)
    assert conversation is not None
    session.delete(conversation)
    session.flush()
    session.expunge_all()

    for table in (Conversation, Message, AiDecision, MessageSource, Handoff):
        assert session.scalar(select(table)) is None
    if approved:
        retained = session.get(FailedQuestion, question.id)
        assert retained is not None and retained.handoff_id is None
        assert session.get(KnowledgeAnswer, answer.id) is not None
        assert session.get(KnowledgeChunk, chunk.id) is not None
    else:
        assert session.scalar(select(FailedQuestion)) is None
        assert session.scalar(select(KnowledgeAnswer)) is None
        assert session.scalar(select(KnowledgeChunk)) is None


def test_delete_trigger_message_removes_handoff(
    session: Session, message: Message
) -> None:
    save(session, new_handoff(message))
    session.delete(message)
    session.flush()
    assert session.scalar(select(Handoff)) is None
    assert session.scalar(select(Conversation)) is not None


def test_daily_quota_starts_available(session: Session) -> None:
    usage = save(
        session,
        LlmUsageDaily(
            usage_date=datetime.now(UTC).date(),
            purpose="answer",
            request_count=0,
            input_tokens=0,
            output_tokens=0,
        ),
    )
    assert usage.quota_exhausted is False
