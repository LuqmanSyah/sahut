from typing import Literal, Protocol, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, model_validator

type DocumentType = Literal["faq", "catalog", "policy"]
type SourceType = Literal["faq", "catalog", "policy", "admin_answer"]
type Intent = Literal[
    "general_question", "complaint", "human_request", "order_specific", "small_talk"
]
type AnswerStatus = Literal["answered", "not_found", "conflicting"]
type Reason = Literal[
    "human_request",
    "complaint",
    "order_specific",
    "ai_unavailable",
    "not_found",
    "conflicting_sources",
    "unverified_answer",
]
type ErrorKind = Literal[
    "timeout",
    "connection",
    "server_error",
    "rate_limited",
    "daily_quota",
    "invalid_output",
    "request_error",
]


class Chunk(BaseModel):
    document_type: SourceType
    document_title: str
    heading: str
    content: str
    embedding_model: str | None = None

    @property
    def label(self) -> str:
        # Pertanyaan di jawaban admin tidak ditampilkan ke pelanggan (PRD 5.5).
        if self.document_type == "admin_answer":
            return self.document_title
        return f"{self.document_title}, {self.heading}"


class RetrievedChunk(Chunk):
    score: float
    id: UUID | None = None


class ChatMessage(BaseModel):
    sender: Literal["customer", "ai", "admin"]
    body: str


class Search(Protocol):
    async def search(
        self, message: str, history: list[ChatMessage], top_k: int
    ) -> list[RetrievedChunk]: ...


class LlmOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: Intent
    answer_status: AnswerStatus
    answer: str | None
    source_ids: list[str]

    @model_validator(mode="after")
    def check_answer(self) -> Self:
        if self.intent != "general_question" or self.answer_status != "answered":
            # Tidak pernah ditampilkan, jadi dibuang tanpa menganggap output rusak.
            self.answer = None
            self.source_ids = []
        elif not self.answer or not self.answer.strip():
            raise ValueError("Jawaban tidak boleh kosong.")
        return self


class Decision(BaseModel):
    outcome: Literal["answered", "small_talk", "handoff"]
    reason: Reason | None = None
    matched_rule: str | None = None
    top_score: float | None = None
    intent: Intent | None = None
    answer_status: AnswerStatus | None = None
    answer: str | None = None
    sources: list[str] = []
    raw_output: str | None = None
    verification_error: str | None = None
    model: str | None = None
    latency_ms: int = 0
    llm_calls: int = 0
    llm_error: ErrorKind | None = None
    retry_error: ErrorKind | None = None
    tokens: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    retrieved: list[RetrievedChunk] = []
    cited: list[RetrievedChunk] = []
