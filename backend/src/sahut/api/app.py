import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from secrets import token_hex
from time import perf_counter
from typing import Any

from argon2 import PasswordHasher
from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from ..budget import BudgetedLlm, DailyBudget
from ..config import Settings
from ..database import create_engine, migrate
from ..embedding import Embedder
from ..knowledge import PgIndex, TextEncoder
from ..llm import ANSWER, GeminiClient, LlmClient
from ..pipeline import Pipeline
from ..summary import SUMMARY, SummaryOutput
from . import admin, widget, ws
from .chat import resume_replies
from .deps import Services, ServicesDep
from .errors import add_error_handlers, internal_error
from .retention import delete_all_expired, delete_regularly
from .summaries import resume_summaries

logger = logging.getLogger("sahut")


def create_app(
    settings: Settings | None = None,
    *,
    llm: LlmClient | None = None,
    summarizer: LlmClient[SummaryOutput] | None = None,
    encoder: TextEncoder | None = None,
) -> FastAPI:
    if (llm is None) != (summarizer is None):
        # Tanpa ini, test yang lupa salah satunya akan memanggil Gemini.
        raise ValueError("Ganti llm dan summarizer bersamaan.")
    config = settings or Settings()
    logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s")
    logger.setLevel(logging.INFO)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_engine(config)
        clients: list[GeminiClient[Any]] = []
        model, summary_model = llm, summarizer
        if model is None or summary_model is None:
            budget = DailyBudget(engine, config)
            summary_budget = DailyBudget(engine, config, "summary")
            answers = GeminiClient(config, ANSWER, budget)
            summaries = GeminiClient(config, SUMMARY, summary_budget)
            clients = [answers, summaries]
            model = BudgetedLlm(answers, budget)
            summary_model = BudgetedLlm(summaries, summary_budget)
        await asyncio.to_thread(migrate, config)
        embedder = encoder or await asyncio.to_thread(Embedder, config)
        index = PgIndex(engine, embedder, config.embedding_model)
        services = Services(
            settings=config,
            engine=engine,
            encoder=embedder,
            pipeline=Pipeline(config, index, model),
            summarizer=summary_model,
            dummy_hash=await asyncio.to_thread(PasswordHasher().hash, token_hex()),
        )
        app.state.services = services
        if config.demo_documents:
            await admin.add_demo_documents(services)
        await admin.resume_documents(services)
        # Dihapus lebih dulu, agar isi percakapan lama tidak dikirim lagi ke Gemini.
        await delete_all_expired(services)
        await resume_replies(services)
        await resume_summaries(services)
        services.spawn(delete_regularly(services))
        try:
            yield
        finally:
            # Pekerjaan yang terputus dilanjutkan saat server menyala lagi.
            tasks = list(services.tasks)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            for client in clients:
                await client.close()
            await engine.dispose()

    app = FastAPI(title="Sahut API", version="1", lifespan=lifespan)
    add_error_handlers(app)

    @app.middleware("http")
    async def log_requests(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        start = perf_counter()
        try:
            response = await call_next(request)
        except Exception as exc:
            response = internal_error(exc)
        # Tanpa IP, query, isi pesan, dan token (NF-19).
        path = getattr(request.scope.get("route"), "path", "-")
        if path == "/healthz" and response.status_code == 200:
            return response  # Docker memeriksanya setiap 5 detik.
        logger.info(
            "permintaan id=%s %s %s %d %dms",
            token_hex(4),
            request.method,
            path,
            response.status_code,
            round((perf_counter() - start) * 1000),
        )
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.widget_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
        expose_headers=["Retry-After"],
    )

    @app.get("/healthz", include_in_schema=False)
    async def healthz(services: ServicesDep) -> JSONResponse:
        try:
            async with services.engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except Exception:
            return JSONResponse({"status": "unavailable"}, 503)
        return JSONResponse({"status": "ok"})

    api = APIRouter(prefix="/api/v1")
    api.include_router(widget.router)
    api.include_router(admin.router)
    app.include_router(api)
    app.include_router(ws.router)
    return app
