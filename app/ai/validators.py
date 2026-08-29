"""
Schema validation + retry wrapper for AI-generated structured output.

Every AI call in the system should go through generate_validated() rather
than trusting raw model output directly. This is what turns "send
everything to an LLM and hope it works" into "application logic + AI",
per the original architecture principle:

    APPLICATION LOGIC + KNOWLEDGE GRAPH + LEARNER STATE + AI
    not: "send everything to an LLM and hope it works."

Generic and schema-agnostic on purpose: this file has no knowledge of
CHALLENGE questions specifically, so it can be reused by any future phase
that needs validated AI output (e.g. a Phase 6 AI-judge signal) without
modification.
"""
import json
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from app.ai.provider import AIProvider
from app.core.logging import get_logger

logger = get_logger(__name__)

T = TypeVar("T", bound=BaseModel)


def generate_validated(
    provider: AIProvider,
    schema: type[T],
    system_prompt: str,
    user_prompt: str,
    *,
    max_retries: int = 1,
) -> T | None:
    """
    Calls the provider, parses and validates the result against `schema`.
    On failure (malformed JSON, schema violation, or any provider
    exception — network errors included), retries once with an
    error-correction prompt appended. Never raises: returns None if every
    attempt fails, so the caller can fall back to a deterministic template.
    """
    attempt_prompt = user_prompt
    for attempt in range(max_retries + 1):
        try:
            raw = provider.generate_json(system_prompt, attempt_prompt)
            cleaned = _strip_code_fences(raw)
            data = json.loads(cleaned)
            return schema.model_validate(data)
        except Exception as exc:
            # Deliberately broad: a provider failure can be a JSON error, a
            # Pydantic ValidationError, a network/API error, or anything
            # else — all of them mean "this attempt didn't produce usable
            # structured output," and all of them should be handled the
            # same way (log, retry once, eventually fall back).
            logger.warning(
                "AI structured output validation failed (attempt %d/%d): %s",
                attempt + 1, max_retries + 1, exc,
            )
            attempt_prompt = (
                f"{user_prompt}\n\nYour previous response was invalid: {exc}\n"
                "Return ONLY a single valid JSON object matching the required "
                "schema, with no markdown code fences and no extra commentary."
            )
    return None


def _strip_code_fences(text: str) -> str:
    """Models frequently wrap JSON in ```json ... ``` even when told not to."""
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines)
    return text.strip()
