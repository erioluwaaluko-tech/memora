"""
Unit tests for app.ai.validators.generate_validated().

Uses hand-built fake providers (implementing the AIProvider interface)
rather than any real network call — this module has no credentials
available and none are needed: the whole point of generate_validated() is
that it works identically regardless of what's behind the interface.
"""
from pydantic import BaseModel

from app.ai.provider import AIProvider
from app.ai.validators import generate_validated


class _Schema(BaseModel):
    value: str
    count: int


class _ScriptedProvider(AIProvider):
    """Returns each string in `responses` in order, one per call."""

    def __init__(self, responses: list[str]):
        self.responses = list(responses)
        self.calls: list[tuple[str, str]] = []

    def generate_json(self, system_prompt: str, user_prompt: str, max_tokens: int = 1000) -> str:
        self.calls.append((system_prompt, user_prompt))
        return self.responses.pop(0)


class _RaisingProvider(AIProvider):
    def generate_json(self, system_prompt: str, user_prompt: str, max_tokens: int = 1000) -> str:
        raise ConnectionError("simulated network failure")


def test_valid_json_on_first_attempt_succeeds():
    provider = _ScriptedProvider(['{"value": "hello", "count": 3}'])
    result = generate_validated(provider, _Schema, "sys", "user")
    assert result == _Schema(value="hello", count=3)
    assert len(provider.calls) == 1


def test_strips_markdown_code_fences():
    provider = _ScriptedProvider(['```json\n{"value": "x", "count": 1}\n```'])
    result = generate_validated(provider, _Schema, "sys", "user")
    assert result == _Schema(value="x", count=1)


def test_malformed_json_retries_once_then_succeeds():
    provider = _ScriptedProvider(["not json at all", '{"value": "recovered", "count": 2}'])
    result = generate_validated(provider, _Schema, "sys", "user")
    assert result == _Schema(value="recovered", count=2)
    assert len(provider.calls) == 2
    # The retry prompt should reference the failure, per the retry contract.
    assert "invalid" in provider.calls[1][1].lower()


def test_schema_violation_retries_once_then_succeeds():
    provider = _ScriptedProvider(['{"value": "x"}', '{"value": "x", "count": 5}'])  # missing "count" first
    result = generate_validated(provider, _Schema, "sys", "user")
    assert result == _Schema(value="x", count=5)


def test_all_attempts_fail_returns_none_not_raises():
    provider = _ScriptedProvider(["garbage", "still garbage"])
    result = generate_validated(provider, _Schema, "sys", "user", max_retries=1)
    assert result is None


def test_provider_exception_is_caught_and_returns_none():
    result = generate_validated(_RaisingProvider(), _Schema, "sys", "user", max_retries=0)
    assert result is None


def test_max_retries_zero_only_tries_once():
    provider = _ScriptedProvider(["garbage"])
    result = generate_validated(provider, _Schema, "sys", "user", max_retries=0)
    assert result is None
    assert len(provider.calls) == 1
