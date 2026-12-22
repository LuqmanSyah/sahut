from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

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
    gemini_timeout_seconds: float = Field(default=20, gt=0)
    gemini_retry_delay_seconds: float = Field(default=1, ge=0)
    gemini_requests_per_minute: int = Field(default=5, gt=0)
    retrieval_min_score: float = Field(default=0.79, ge=-1, le=1)
    retrieval_top_k: int = Field(default=6, ge=1, le=6)
    history_limit: int = Field(default=6, ge=0, le=6)
    chunk_max_tokens: int = Field(default=400, ge=1, le=400)
    embedding_model: str = "intfloat/multilingual-e5-small"
    embedding_revision: str = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
