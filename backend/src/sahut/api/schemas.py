from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field

from ..hours import BusinessHours
from ..models import DocumentType

type ConversationStatus = Literal[
    "ai_active", "waiting_admin", "admin_active", "resolved"
]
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
    created_at: UtcDatetime


class DocumentList(BaseModel):
    items: list[DocumentOut]
    next_cursor: UUID | None


class SocketAuth(BaseModel):
    type: Literal["auth"]
    token: InputText
