from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from mf_faq.api.app import create_app
from mf_faq.api.deps import reset_limiter, set_answer_query_override
from mf_faq.config import get_settings
from mf_faq.models import Citation, Response
from mf_faq.thread_store import reset_thread_store_cache


@pytest.fixture()
def api_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "threads-test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path.as_posix()}")
    get_settings.cache_clear()
    reset_thread_store_cache()
    reset_limiter()
    set_answer_query_override(None)
    yield db_path
    set_answer_query_override(None)
    reset_limiter()
    reset_thread_store_cache()
    get_settings.cache_clear()


@pytest.fixture()
def client(api_env: Path):
    app = create_app()
    with TestClient(app) as c:
        yield c


def _stub_answer(text: str, *, prior_scheme_id: str | None = None) -> Response:
    # Capture prior_scheme_id for follow-up tests via attribute on function.
    _stub_answer.last_prior = prior_scheme_id  # type: ignore[attr-defined]
    scheme_url = "https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth"
    if prior_scheme_id == "hdfc-multi-cap-fund-direct-growth" or "multi cap" in text.lower():
        scheme_url = "https://groww.in/mutual-funds/hdfc-multi-cap-fund-direct-growth"
        return Response(
            type="answer",
            text="The minimum SIP amount is ₹100 for this Direct Growth plan.",
            citation=Citation(url=scheme_url, title="HDFC Multi Cap Fund - Direct Growth"),
            footer="Last updated from sources: 2026-11-01",
            intent="factual_lookup",
        )
    if "should i invest" in text.lower():
        return Response(
            type="refusal",
            text="I cannot provide investment advice. I only share documented facts.",
            citation=Citation(url=scheme_url, title="HDFC Mid Cap Fund - Direct Growth"),
            footer="Last updated from sources: 2026-11-01",
            intent="advisory",
        )
    if "exit load" in text.lower():
        return Response(
            type="answer",
            text="Exit load is 1% if redeemed within 1 year from allotment date.",
            citation=Citation(url=scheme_url, title="HDFC Mid Cap Fund - Direct Growth"),
            footer="Last updated from sources: 2026-11-01",
            intent="factual_lookup",
        )
    return Response(
        type="answer",
        text="The expense ratio for this Direct Growth plan is 0.75%.",
        citation=Citation(url=scheme_url, title="HDFC Mid Cap Fund - Direct Growth"),
        footer="Last updated from sources: 2026-11-01",
        intent="factual_lookup",
    )


@pytest.fixture()
def stubbed_client(client: TestClient):
    set_answer_query_override(_stub_answer)
    yield client
    set_answer_query_override(None)


def test_health(client: TestClient):
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] in {"ok", "degraded"}
    assert "version" in body
    assert body["vector_db"] in {"ok", "empty", "unavailable"}
    if body["vector_db"] == "ok":
        assert body["status"] == "ok"
        assert isinstance(body["chunk_count"], int)
        assert body["chunk_count"] > 0
    else:
        assert body["status"] == "degraded"


def test_meta_schemes_and_disclaimer(client: TestClient):
    schemes = client.get("/api/v1/meta/schemes")
    assert schemes.status_code == 200
    data = schemes.json()
    assert len(data["schemes"]) == 5
    assert len(data["example_questions"]) == 3
    urls = {s["url"] for s in data["schemes"]}
    assert urls == {
        "https://groww.in/mutual-funds/hdfc-mid-cap-fund-direct-growth",
        "https://groww.in/mutual-funds/hdfc-small-cap-fund-direct-growth",
        "https://groww.in/mutual-funds/hdfc-large-cap-fund-direct-growth",
        "https://groww.in/mutual-funds/hdfc-silver-etf-fof-direct-growth",
        "https://groww.in/mutual-funds/hdfc-multi-cap-fund-direct-growth",
    }

    disclaimer = client.get("/api/v1/meta/disclaimer")
    assert disclaimer.status_code == 200
    assert disclaimer.json()["disclaimer"] == "Facts-only. No investment advice."


def test_thread_crud_and_delete_removes_messages(stubbed_client: TestClient):
    created = stubbed_client.post("/api/v1/threads", json={"title": "Demo"})
    assert created.status_code == 201
    thread_id = created.json()["id"]

    chat = stubbed_client.post(
        f"/api/v1/threads/{thread_id}/messages",
        json={"content": "What is the exit load for HDFC Mid Cap Fund?"},
    )
    assert chat.status_code == 200
    assert chat.json()["citation"]["url"].endswith("hdfc-mid-cap-fund-direct-growth")
    assert chat.json()["footer"].startswith("Last updated from sources:")

    msgs = stubbed_client.get(f"/api/v1/threads/{thread_id}/messages")
    assert msgs.status_code == 200
    assert len(msgs.json()) == 2

    renamed = stubbed_client.patch(
        f"/api/v1/threads/{thread_id}", json={"title": "Mid Cap facts"}
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Mid Cap facts"

    deleted = stubbed_client.delete(f"/api/v1/threads/{thread_id}")
    assert deleted.status_code == 204

    assert stubbed_client.get(f"/api/v1/threads/{thread_id}/messages").status_code == 404
    listing = stubbed_client.get("/api/v1/threads")
    assert all(t["id"] != thread_id for t in listing.json())


def test_two_threads_isolated(stubbed_client: TestClient):
    t1 = stubbed_client.post("/api/v1/threads", json={"title": "T1"}).json()["id"]
    t2 = stubbed_client.post("/api/v1/threads", json={"title": "T2"}).json()["id"]

    r1 = stubbed_client.post(
        f"/api/v1/threads/{t1}/messages",
        json={"content": "What is the exit load for HDFC Mid Cap Fund?"},
    )
    r2 = stubbed_client.post(
        f"/api/v1/threads/{t2}/messages",
        json={"content": "What is the minimum SIP amount for HDFC Multi Cap Fund?"},
    )
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert "mid-cap" in r1.json()["citation"]["url"]
    assert "multi-cap" in r2.json()["citation"]["url"]

    m1 = stubbed_client.get(f"/api/v1/threads/{t1}/messages").json()
    m2 = stubbed_client.get(f"/api/v1/threads/{t2}/messages").json()
    assert len(m1) == 2
    assert len(m2) == 2
    assert all("Multi Cap" not in m["content"] for m in m1)
    assert all("exit load" not in m["content"].lower() for m in m2)


def test_follow_up_uses_prior_scheme(stubbed_client: TestClient):
    t = stubbed_client.post("/api/v1/threads", json={}).json()["id"]
    stubbed_client.post(
        f"/api/v1/threads/{t}/messages",
        json={"content": "What is the exit load for HDFC Mid Cap Fund?"},
    )
    _stub_answer.last_prior = None  # type: ignore[attr-defined]
    follow = stubbed_client.post(
        f"/api/v1/threads/{t}/messages",
        json={"content": "what about exit load?"},
    )
    assert follow.status_code == 200
    assert _stub_answer.last_prior == "hdfc-mid-cap-fund-direct-growth"  # type: ignore[attr-defined]


def test_refusal_over_http(stubbed_client: TestClient):
    t = stubbed_client.post("/api/v1/threads", json={}).json()["id"]
    res = stubbed_client.post(
        f"/api/v1/threads/{t}/messages",
        json={"content": "Should I invest in HDFC Mid Cap Fund?"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["type"] == "refusal"
    assert body["intent"] == "advisory"


def test_pii_blocked_before_db_write(stubbed_client: TestClient):
    t = stubbed_client.post("/api/v1/threads", json={}).json()["id"]
    pan = "ABCDE1234F"
    res = stubbed_client.post(
        f"/api/v1/threads/{t}/messages",
        json={"content": f"My PAN is {pan}, what is the expense ratio?"},
    )
    assert res.status_code == 400
    assert "Personal identifiers" in res.json()["detail"]

    msgs = stubbed_client.get(f"/api/v1/threads/{t}/messages")
    assert msgs.status_code == 200
    assert msgs.json() == []


def test_empty_content_400(stubbed_client: TestClient):
    t = stubbed_client.post("/api/v1/threads", json={}).json()["id"]
    res = stubbed_client.post(
        f"/api/v1/threads/{t}/messages",
        json={"content": "   "},
    )
    # Pydantic min_length=1 may 422; whitespace-only reaches our 400 after strip.
    assert res.status_code in {400, 422}


def test_unknown_thread_404(stubbed_client: TestClient):
    res = stubbed_client.post(
        "/api/v1/threads/does-not-exist/messages",
        json={"content": "What is the expense ratio of HDFC Mid Cap?"},
    )
    assert res.status_code == 404


def test_idempotency_key_avoids_duplicate_assistant(stubbed_client: TestClient):
    t = stubbed_client.post("/api/v1/threads", json={}).json()["id"]
    headers = {"Idempotency-Key": "demo-key-1"}
    payload = {"content": "What is the exit load for HDFC Mid Cap Fund?"}
    first = stubbed_client.post(
        f"/api/v1/threads/{t}/messages", json=payload, headers=headers
    )
    second = stubbed_client.post(
        f"/api/v1/threads/{t}/messages", json=payload, headers=headers
    )
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["assistant_message_id"] == second.json()["assistant_message_id"]
    assert first.json()["user_message_id"] == second.json()["user_message_id"]

    msgs = stubbed_client.get(f"/api/v1/threads/{t}/messages").json()
    assert len(msgs) == 2
