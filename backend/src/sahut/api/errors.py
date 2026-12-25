import logging
import traceback

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from ..answers import InvalidState

logger = logging.getLogger("sahut")


class ApiError(Exception):
    def __init__(
        self, status: int, code: str, message: str, retry_after: int | None = None
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.retry_after = retry_after


def unauthorized(message: str = "Sesi tidak valid.") -> ApiError:
    return ApiError(401, "unauthorized", message)


def error_response(error: ApiError) -> JSONResponse:
    content: dict[str, str | int] = {"code": error.code, "message": error.message}
    headers = {}
    if error.retry_after is not None:
        content["retry_after"] = error.retry_after
        headers["Retry-After"] = str(error.retry_after)
    return JSONResponse({"error": content}, error.status, headers)


def internal_error(exc: Exception) -> JSONResponse:
    """Catat lokasi saja. Teks exception bisa memuat isi pesan pelanggan."""
    log_exception("permintaan gagal", exc)
    return error_response(
        ApiError(500, "internal_error", "Terjadi kesalahan di server.")
    )


def log_exception(event: str, exc: Exception) -> None:
    frames = traceback.extract_tb(exc.__traceback__)
    place = f"{frames[-1].filename}:{frames[-1].lineno}" if frames else "-"
    logger.error("%s error=%s lokasi=%s", event, type(exc).__name__, place)


def add_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(_: Request, exc: ApiError) -> JSONResponse:
        return error_response(exc)

    @app.exception_handler(InvalidState)
    async def invalid_state(_: Request, exc: InvalidState) -> JSONResponse:
        return error_response(ApiError(409, "invalid_state", str(exc)))

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Nilai input tidak dikembalikan karena bisa memuat data pribadi.
        fields = dict.fromkeys(
            error["loc"][-1] for error in exc.errors() if len(error["loc"]) > 1
        )
        names = ", ".join(name for name in fields if isinstance(name, str))
        message = "Isi permintaan tidak sesuai" + (f": {names}." if names else ".")
        return error_response(ApiError(422, "validation_error", message))

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        if exc.status_code == 404:
            error = ApiError(404, "not_found", "Data tidak ditemukan.")
        elif exc.status_code == 405:
            error = ApiError(405, "method_not_allowed", "Metode tidak didukung.")
        else:
            error = ApiError(
                exc.status_code, "validation_error", "Isi permintaan tidak sesuai."
            )
        return error_response(error)
