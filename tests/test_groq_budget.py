from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from mf_faq.config import Settings
from mf_faq.generate import estimate_chat_tokens, generate_answer
from mf_faq.models import RetrievedChunk
from mf_faq.rate_limit import GroqBudgetLimiter, reset_groq_budget


@pytest.fixture(autouse=True)
def _reset_budget():
    reset_groq_budget()
    yield
    reset_groq_budget()


def _chunk() -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id="c1",
        text="The expense ratio is 0.75% for the Direct Growth plan.",
        scheme_id="hdfc-mid-cap-fund-direct-growth",
        scheme_name="HDFC Mid Cap Fund – Direct Growth",
        fact_type="expense_ratio",
        source_url="https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth",
        source_title="Groww",
        last_updated="2026-01-01",
        fetched_at="2026-01-01T00:00:00Z",
        distance=0.1,
    )


def test_rpm_blocks_after_limit():
    limiter = GroqBudgetLimiter(rpm=2, rpd=100, tpm=10_000, tpd=100_000)
    assert limiter.try_acquire(10).allowed
    limiter.commit(10)
    assert limiter.try_acquire(10).allowed
    limiter.commit(10)
    blocked = limiter.try_acquire(10)
    assert not blocked.allowed
    assert blocked.reason == "rpm"


def test_tpm_blocks_when_estimate_exceeds():
    limiter = GroqBudgetLimiter(rpm=30, rpd=1000, tpm=100, tpd=200_000)
    blocked = limiter.try_acquire(150)
    assert not blocked.allowed
    assert blocked.reason == "tpm"


def test_tpd_blocks_after_daily_tokens():
    limiter = GroqBudgetLimiter(rpm=30, rpd=1000, tpm=10_000, tpd=50)
    assert limiter.try_acquire(40).allowed
    limiter.commit(40)
    blocked = limiter.try_acquire(20)
    assert not blocked.allowed
    assert blocked.reason == "tpd"


def test_rpd_blocks_after_daily_requests():
    limiter = GroqBudgetLimiter(rpm=30, rpd=2, tpm=10_000, tpd=200_000)
    assert limiter.try_acquire(5).allowed
    limiter.commit(5)
    assert limiter.try_acquire(5).allowed
    limiter.commit(5)
    blocked = limiter.try_acquire(5)
    assert not blocked.allowed
    assert blocked.reason == "rpd"


def test_release_clears_reservation():
    limiter = GroqBudgetLimiter(rpm=1, rpd=10, tpm=100, tpd=1000)
    assert limiter.try_acquire(50).allowed
    limiter.release()
    assert limiter.try_acquire(50).allowed
    limiter.commit(40)
    snap = limiter.snapshot()
    assert snap["rpm_used"] == 1
    assert snap["tpm_used"] == 40


def test_estimate_chat_tokens_positive():
    n = estimate_chat_tokens("expense ratio?", [_chunk()], strict=False)
    assert n > 100


def test_generate_falls_back_when_budget_exhausted():
    settings = Settings(
        groq_api_key="test-key",
        groq_model="openai/gpt-oss-120b",
        groq_rpm=1,
        groq_rpd=1,
        groq_tpm=8000,
        groq_tpd=200_000,
    )
    # Exhaust the singleton budget with a prior acquire/commit.
    from mf_faq.rate_limit import get_groq_budget

    budget = get_groq_budget(rpm=1, rpd=1, tpm=8000, tpd=200_000)
    assert budget.try_acquire(10).allowed
    budget.commit(10)

    with patch("openai.OpenAI") as mock_openai:
        text = generate_answer("expense ratio?", [_chunk()], settings=settings)
        mock_openai.assert_not_called()

    assert "0.75%" in text


def test_default_model_and_free_tier_limits():
    fields = Settings.model_fields
    assert fields["groq_model"].default == "openai/gpt-oss-120b"
    assert fields["groq_rpm"].default == 30
    assert fields["groq_rpd"].default == 1000
    assert fields["groq_tpm"].default == 8000
    assert fields["groq_tpd"].default == 200_000
    assert fields["rate_limit_requests"].default == 30


def test_generate_uses_extractive_on_rate_limit_error():
    pytest.importorskip("openai")
    from openai import RateLimitError

    settings = Settings(
        groq_api_key="test-key",
        groq_model="openai/gpt-oss-120b",
    )
    mock_client = MagicMock()
    response = MagicMock(status_code=429, headers={})
    err = RateLimitError(
        message="rate limited",
        response=response,
        body=None,
    )
    mock_client.chat.completions.create.side_effect = err
    with patch("openai.OpenAI", return_value=mock_client):
        text = generate_answer("expense ratio?", [_chunk()], settings=settings)
    assert "0.75%" in text


def test_generate_commits_usage_on_success():
    settings = Settings(
        groq_api_key="test-key",
        groq_model="openai/gpt-oss-120b",
        groq_rpm=30,
        groq_rpd=1000,
        groq_tpm=8000,
        groq_tpd=200_000,
    )
    usage = MagicMock(total_tokens=123, prompt_tokens=100, completion_tokens=23)
    choice = MagicMock()
    choice.message.content = "The expense ratio is 0.75%."
    completion = MagicMock(choices=[choice], usage=usage)

    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = completion

    from mf_faq.rate_limit import get_groq_budget

    with patch("openai.OpenAI", return_value=mock_client):
        text = generate_answer("expense ratio?", [_chunk()], settings=settings)

    assert "0.75%" in text
    snap = get_groq_budget().snapshot()
    assert snap["rpm_used"] == 1
    assert snap["tpm_used"] == 123