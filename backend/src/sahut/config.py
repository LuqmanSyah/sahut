from datetime import time
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BACKEND = Path(__file__).resolve().parents[2]
DOCUMENTS = BACKEND / "data" / "documents"
EVALS = BACKEND / "evals"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND.parent / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=True,
        str_strip_whitespace=True,
    )
    gemini_api_key: SecretStr | None = None
    gemini_model: str | None = None
    gemini_timeout_seconds: float = Field(default=10, gt=0)
    gemini_retry_delay_seconds: float = Field(default=1, ge=0)
    gemini_requests_per_minute: int = Field(default=5, gt=0)
    retrieval_min_score: float = Field(default=0.79, ge=-1, le=1)
    retrieval_top_k: int = Field(default=6, ge=1, le=6)
    history_limit: int = Field(default=6, ge=0, le=6)
    chunk_max_tokens: int = Field(default=400, ge=1, le=400)
    embedding_model: str = "intfloat/multilingual-e5-small"
    embedding_revision: str = "614241f622f53c4eeff9890bdc4f31cfecc418b3"

    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5433
    postgres_user: str = "sahut"
    postgres_password: SecretStr | None = None
    postgres_db: str = "sahut"

    widget_origins: Annotated[list[str], NoDecode] = ["http://localhost:8000"]
    admin_origins: Annotated[list[str], NoDecode] = ["http://localhost:8000"]
    session_hours: int = Field(default=12, gt=0)
    # Umur percakapan sejak pesan terakhirnya sebelum dihapus (NF-18).
    retention_days: int = Field(default=30, gt=0)
    demo_documents: bool = False
    login_max_failures: int = Field(default=5, gt=0)
    login_window_minutes: int = Field(default=15, gt=0)

    message_max_chars: int = Field(default=500, gt=0)
    conversation_messages_per_minute: int = Field(default=6, gt=0)
    ip_messages_per_minute: int = Field(default=15, gt=0)
    ip_messages_per_day: int = Field(default=100, gt=0)
    ip_conversations_per_hour: int = Field(default=5, gt=0)
    # Ringkasan dibuat ulang setelah pelanggan berhenti menulis selama ini (FR-25).
    summary_refresh_seconds: float = Field(default=30, gt=0)
    # Batas NF-03 adalah 25 detik. Sisa satu detik untuk menyimpan pengalihan.
    reply_deadline_seconds: float = Field(default=24, gt=0)

    llm_daily_quota: int = Field(default=100, gt=0)
    llm_daily_share: float = Field(default=0.8, gt=0, le=1)
    llm_answer_share: float = Field(default=0.9, gt=0, le=1)

    # Hari memakai nomor ISO: 1 Senin sampai 7 Minggu.
    business_first_day: int = Field(default=1, ge=1, le=7)
    business_last_day: int = Field(default=6, ge=1, le=7)
    business_open: time = time(9)
    business_close: time = time(17)
    business_timezone: ZoneInfo = ZoneInfo("Asia/Jakarta")

    @field_validator("widget_origins", "admin_origins", mode="before")
    @classmethod
    def split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [
                item.strip().rstrip("/") for item in value.split(",") if item.strip()
            ]
        return value

    @property
    def llm_daily_limit(self) -> int:
        return int(self.llm_daily_quota * self.llm_daily_share)

    @property
    def llm_answer_limit(self) -> int:
        return int(self.llm_daily_limit * self.llm_answer_share)
