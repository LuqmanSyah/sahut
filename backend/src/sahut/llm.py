import asyncio
import re
from collections import deque
from dataclasses import dataclass
from time import monotonic
from typing import Protocol, cast

from google import genai
from google.genai import _interactions_errors as api
from google.genai import errors, types
from google.genai.interactions import Interaction
from pydantic import BaseModel, ValidationError

from .config import Settings
from .models import ErrorKind, LlmOutput
from .prompt import SYSTEM_INSTRUCTION


@dataclass(frozen=True)
class Task[T: BaseModel]:
    """Instruksi sistem beserta bentuk output yang diminta."""

    instruction: str
    output: type[T]


ANSWER = Task(SYSTEM_INSTRUCTION, LlmOutput)


@dataclass
class LlmResult[T: BaseModel = LlmOutput]:
    output: T
    raw: str
    calls: int
    tokens: int = 0
    retry_error: ErrorKind | None = None
    input_tokens: int = 0
    output_tokens: int = 0


class LlmError(Exception):
    def __init__(
        self,
        kind: ErrorKind,
        calls: int,
        tokens: int = 0,
        raw: str | None = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
    ) -> None:
        super().__init__(kind)
        self.kind = kind
        self.calls = calls
        self.tokens = tokens
        self.raw = raw
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens


class LlmClient[T: BaseModel = LlmOutput](Protocol):
    async def generate(self, data: str) -> LlmResult[T]: ...


class DailyLimitReached(Exception):
    pass


class Limiter(Protocol):
    async def wait(self) -> None: ...


class RateLimiter:
    def __init__(self, rpm: int) -> None:
        self.requests: deque[float] = deque(maxlen=rpm)

    async def wait(self) -> None:
        if len(self.requests) == self.requests.maxlen:
            delay = self.requests[0] + 60 - monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
        self.requests.append(monotonic())


def _http_error(code: int | None, body: object) -> ErrorKind:
    if code == 429:
        if re.search(r"per[\s_/-]*day|daily|requests/day|\brpd\b", str(body), re.I):
            return "daily_quota"
        return "rate_limited"
    if code is not None and 500 <= code < 600:
        return "server_error"
    return "request_error"


class GeminiClient[T: BaseModel]:
    def __init__(
        self, settings: Settings, task: Task[T], limiter: Limiter | None = None
    ) -> None:
        key = settings.gemini_api_key
        if not key or not key.get_secret_value().strip() or not settings.gemini_model:
            raise ValueError(
                "Isi GEMINI_API_KEY dan GEMINI_MODEL di .env pada root repo."
            )
        self.task = task
        self.model = settings.gemini_model
        self.timeout = settings.gemini_timeout_seconds
        self.delay = settings.gemini_retry_delay_seconds
        self.limiter = limiter
        self.client = genai.Client(
            api_key=key.get_secret_value(),
            http_options=types.HttpOptions(
                retry_options=types.HttpRetryOptions(attempts=1)
            ),
        )

    async def close(self) -> None:
        await self.client.aio.aclose()
        self.client.close()

    async def generate(self, data: str) -> LlmResult[T]:
        tokens = input_tokens = output_tokens = 0
        kind: ErrorKind
        retry_error: ErrorKind | None = None
        for calls in (1, 2):
            if self.limiter is not None:
                try:
                    await self.limiter.wait()
                except DailyLimitReached as exc:
                    raise LlmError(
                        "daily_quota",
                        calls - 1,
                        tokens,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                    ) from exc
            raw = None
            try:
                response = cast(
                    Interaction,
                    await self.client.aio.interactions.create(
                        model=self.model,
                        input=data,
                        system_instruction=self.task.instruction,
                        response_format={
                            "type": "text",
                            "mime_type": "application/json",
                            "schema": self.task.output.model_json_schema(),
                        },
                        store=False,
                        stream=False,
                        timeout=self.timeout,
                        automatic_continuation=False,
                    ),
                )
                if usage := response.usage:
                    prompt = usage.total_input_tokens or 0
                    total = usage.total_tokens
                    if total is not None and usage.total_input_tokens is not None:
                        generated = max(0, total - prompt)
                    else:
                        generated = (usage.total_output_tokens or 0) + (
                            usage.total_thought_tokens or 0
                        )
                    tokens += total if total is not None else prompt + generated
                    input_tokens += prompt
                    output_tokens += generated
                raw = response.output_text
                if raw:  # PostgreSQL menolak karakter NUL.
                    raw = raw.replace("\x00", "").replace("\\u0000", "")
                if response.status == "completed" and raw:
                    return LlmResult(
                        self.task.output.model_validate_json(raw),
                        raw,
                        calls,
                        tokens,
                        retry_error,
                        input_tokens,
                        output_tokens,
                    )
                kind = "invalid_output"
            except (ValidationError, api.APIResponseValidationError):
                kind = "invalid_output"
            except (TimeoutError, api.APITimeoutError):
                kind = "timeout"
            except (OSError, api.APIConnectionError):
                kind = "connection"
            except api.APIError as exc:
                kind = _http_error(exc.status_code, exc.body)
            except errors.APIError as exc:
                kind = _http_error(exc.code, exc.details)
            if calls == 2 or kind in ("request_error", "daily_quota"):
                raise LlmError(kind, calls, tokens, raw, input_tokens, output_tokens)
            retry_error = kind
            await asyncio.sleep(self.delay)
        raise AssertionError("Jumlah percobaan tidak valid.")
