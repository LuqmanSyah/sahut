from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field

from ..hours import BusinessHours
from ..models import DocumentType, Reason

type ConversationStatus = Literal[
    "ai_active", "waiting_admin", "admin_active", "resolved"
]
type QuestionStatus = Literal["new", "draft", "approved", "ignored"]
UtcDatetime = Annotated[datetime, AfterValidator(lambda value: value.astimezone(UTC))]


def _storable(value: str) -> str:
    # PostgreSQL menolak NUL, dan surrogate tidak bisa ditulis sebagai UTF-8.
    if any(c == "\x00" or "\ud800" <= c <= "\udfff" for c in value):
        raise ValueError("Teks memuat karakter tidak valid.")
    return value


InputText = Annotated[str, AfterValidator(_storable)]


class MessageIn(BaseModel):
    client_message_id: UUID
    body: InputText


class MessageOut(BaseModel):
    id: UUID
    seq: int
    sender: Literal["customer", "ai", "admin", "system"]
    body: str
    sources: list[str] = []
    created_at: UtcDatetime


class SentMessage(BaseModel):
    message: MessageOut


class NewConversation(BaseModel):
    conversation_id: UUID
    token: str
    status: ConversationStatus
    message: MessageOut


class ConversationOut(BaseModel):
    conversation_id: UUID
    status: ConversationStatus
    business_hours: BusinessHours
    messages: list[MessageOut]


class WidgetConfig(BaseModel):
    greeting: str
    notice: str
    example_questions: list[str]
    message_max_chars: int
    business_hours: BusinessHours


class LoginIn(BaseModel):
    email: InputText = Field(max_length=320)
    password: InputText = Field(max_length=1024)


class AdminOut(BaseModel):
    id: UUID
    email: str


class DocumentOut(BaseModel):
    id: UUID
    type: DocumentType
    title: str
    is_active: bool
    filename: str
    version_no: int
    status: Literal["processing", "active", "replaced", "failed"]
    error_message: str | None
    # Versi yang sedang dipakai AI. Bisa lebih lama dari versi terakhir di atas.
    active_version_no: int | None
    created_at: UtcDatetime


class DocumentList(BaseModel):
    items: list[DocumentOut]
    next_cursor: str | None


class HandoffItem(BaseModel):
    id: UUID
    conversation_id: UUID
    status: Literal["waiting_admin", "admin_active", "resolved"]
    reason: Reason
    summary: str | None
    summary_status: Literal["pending", "ready", "fallback"]
    # Pesan terakhir pelanggan, pengganti ringkasan yang gagal dibuat (FR-16).
    customer_message: str
    needs_reply: bool
    waiting_since: UtcDatetime | None
    created_at: UtcDatetime
    resolved_at: UtcDatetime | None


class HandoffList(BaseModel):
    items: list[HandoffItem]
    next_cursor: str | None


class HandoffOut(HandoffItem):
    messages: list[MessageOut]


class ResolveIn(BaseModel):
    last_seq: int = Field(ge=0, description="Urutan pesan terakhir yang sudah dibaca")


class ResolvedHandoff(BaseModel):
    id: UUID
    status: Literal["resolved"]
    resolved_at: UtcDatetime


class QuestionOut(BaseModel):
    id: UUID
    status: QuestionStatus
    # Pesan asli pelanggan. Tidak ikut berubah saat pertanyaannya diperjelas.
    customer_message: str
    handoff_id: UUID | None
    reason: Reason | None
    # Pertanyaan dan jawaban dari admin.
    question: str | None
    draft_answer: str | None
    approved_answer: str | None
    is_active: bool
    created_at: UtcDatetime
    approved_at: UtcDatetime | None


class QuestionList(BaseModel):
    items: list[QuestionOut]
    next_cursor: str | None


class DraftIn(BaseModel):
    question: InputText = Field(max_length=4000)
    answer: InputText = Field(max_length=4000)


class SocketAuth(BaseModel):
    type: Literal["auth"]
    token: InputText
