"""
AI provider interface + Anthropic implementation.

This is the ONLY file that may import the `anthropic` SDK. Every service
that needs an AI call goes through the `AIProvider` interface, never the
SDK directly — this is what lets the model/provider be swapped later
without touching any service logic, per the original architecture
principle: "isolate it behind a provider interface so the model can be
swapped later."

RELIABILITY GUARANTEE: get_default_provider() returns None whenever
DEMO_MODE is on (the default — see .env.example) or no API key is
configured. Callers (see app.services.context_generator) are expected to
treat a None provider, or any exception from generate_json(), as "use the
deterministic template fallback" rather than a hard failure. This is what
keeps a hackathon demo from depending on a live, unpredictable model call.
"""
from abc import ABC, abstractmethod

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class AIProvider(ABC):
    """Abstract interface for any AI text-generation backend."""

    @abstractmethod
    def generate_json(self, system_prompt: str, user_prompt: str, max_tokens: int = 1000) -> str:
        """
        Return raw text output from the model. Callers expect this text to
        be (or to contain, possibly wrapped in markdown fences) a single
        JSON object — parsing/validation happens in app.ai.validators, not
        here. Implementations should let exceptions propagate; callers are
        responsible for catching them and falling back.
        """
        raise NotImplementedError


class AnthropicProvider(AIProvider):
    """Concrete provider calling the Anthropic Messages API."""

    def __init__(self, api_key: str | None = None, model: str | None = None):
        self.api_key = api_key or settings.anthropic_api_key
        self.model = model or settings.anthropic_model
        self._client = None

    def _get_client(self):
        if self._client is None:
            import anthropic  # imported lazily -- the package is only needed if this path is actually used

            if not self.api_key:
                raise RuntimeError(
                    "ANTHROPIC_API_KEY is not configured; cannot construct an AnthropicProvider client."
                )
            self._client = anthropic.Anthropic(api_key=self.api_key)
        return self._client

    def generate_json(self, system_prompt: str, user_prompt: str, max_tokens: int = 1000) -> str:
        client = self._get_client()
        response = client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
        return "".join(
            block.text for block in response.content if getattr(block, "type", None) == "text"
        )


def get_default_provider() -> AIProvider | None:
    """
    Factory used by API routes. Returns None (forcing the deterministic
    fallback) when DEMO_MODE is on or no API key is configured -- this is
    the single place that policy is decided, so services never need to
    read settings themselves.
    """
    if settings.demo_mode:
        logger.info("DEMO_MODE is on; skipping AI provider, using deterministic fallback.")
        return None
    if not settings.anthropic_api_key:
        logger.info("No ANTHROPIC_API_KEY configured; using deterministic fallback.")
        return None
    return AnthropicProvider()
