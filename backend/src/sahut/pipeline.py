import re
from time import perf_counter

from .config import Settings
from .llm import LlmClient, LlmError
from .models import ChatMessage, Decision, Search
from .prompt import build_input
from .rules import match_rule
from .verification import verify

GREETING = "Halo! Ada yang bisa saya bantu?"
THANKS = "Sama-sama! Senang bisa membantu."


class Pipeline:
    def __init__(self, settings: Settings, index: Search, llm: LlmClient) -> None:
        self.settings = settings
        self.index = index
        self.llm = llm

    async def ask(self, message: str, history: list[ChatMessage]) -> Decision:
        start = perf_counter()
        decision = Decision(outcome="handoff")
        rule = match_rule(message)
        if rule:
            decision.matched_rule, decision.reason = rule
        else:
            limit = self.settings.history_limit
            recent = (
                [m for m in history if m.sender != "admin"][-limit:] if limit else []
            )
            await self._respond(message, recent, decision)
        decision.latency_ms = round((perf_counter() - start) * 1000)
        return decision

    async def _respond(
        self, message: str, history: list[ChatMessage], decision: Decision
    ) -> None:
        chunks = await self.index.search(
            message, history, self.settings.retrieval_top_k
        )
        decision.retrieved = chunks
        score = chunks[0].score if chunks else None
        decision.top_score = score
        decision.model = self.settings.gemini_model
        try:
            result = await self.llm.generate(build_input(message, history, chunks))
        except LlmError as exc:
            decision.reason = "ai_unavailable"
            decision.llm_calls = exc.calls
            decision.llm_error = exc.kind
            decision.tokens = exc.tokens
            decision.input_tokens = exc.input_tokens
            decision.output_tokens = exc.output_tokens
            decision.raw_output = exc.raw
            return
        output = result.output
        decision.raw_output = result.raw
        decision.llm_calls = result.calls
        decision.retry_error = result.retry_error
        decision.tokens = result.tokens
        decision.input_tokens = result.input_tokens
        decision.output_tokens = result.output_tokens
        decision.intent = output.intent
        decision.answer_status = output.answer_status
        if output.intent in ("complaint", "human_request", "order_specific"):
            decision.reason = output.intent
        elif output.intent == "small_talk":
            decision.outcome = "small_talk"
            decision.answer = (
                THANKS
                if re.search(
                    r"terima\s*kasih|makasih|makasi|thanks?|thx|tengkyu", message, re.I
                )
                else GREETING
            )
        elif score is None or score < self.settings.retrieval_min_score:
            decision.reason = "not_found"
        elif output.answer_status == "not_found":
            decision.reason = "not_found"
        elif output.answer_status == "conflicting":
            decision.reason = "conflicting_sources"
        elif error := verify(output, chunks, message, history):
            decision.verification_error = error
            decision.reason = "unverified_answer"
        else:
            decision.outcome = "answered"
            decision.answer = output.answer
            sources = {f"S{i}": c for i, c in enumerate(chunks, 1)}
            decision.cited = [sources[key] for key in dict.fromkeys(output.source_ids)]
            decision.sources = list(dict.fromkeys(c.label for c in decision.cited))
