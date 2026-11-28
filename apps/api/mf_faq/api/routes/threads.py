from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from mf_faq.api.deps import (
    AnswerQueryFn,
    enforce_rate_limit,
    get_answer_query,
    optional_idempotency_key,
    require_thread,
    thread_store_dep,
)
from mf_faq.api.schemas import (
    ChatMessageRequest,
    ChatMessageResponse,
    CitationOut,
    MessageOut,
    ThreadCreateRequest,
    ThreadOut,
    ThreadRenameRequest,
    message_to_out,
)
from mf_faq.config import Settings, get_settings
from mf_faq.models import Response
from mf_faq.observability import log_event
from mf_faq.pii import contains_pii
from mf_faq.thread_store import ThreadStore, infer_prior_scheme_id

router = APIRouter(prefix="/threads", tags=["threads"])


@router.get("", response_model=list[ThreadOut])
def list_threads(
    store: Annotated[ThreadStore, Depends(thread_store_dep)],
) -> list[ThreadOut]:
    return [ThreadOut(**t.to_dict()) for t in store.list_threads()]


@router.post("", response_model=ThreadOut, status_code=status.HTTP_201_CREATED)
def create_thread(
    store: Annotated[ThreadStore, Depends(thread_store_dep)],
    payload: ThreadCreateRequest | None = None,
) -> ThreadOut:
    title = payload.title if payload is not None else None
    thread = store.create_thread(title=title)
    return ThreadOut(**thread.to_dict())


@router.patch("/{thread_id}", response_model=ThreadOut)
def rename_thread(
    thread_id: Annotated[str, Depends(require_thread)],
    payload: ThreadRenameRequest,
    store: Annotated[ThreadStore, Depends(thread_store_dep)],
) -> ThreadOut:
    try:
        thread = store.rename_thread(thread_id, payload.title)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    if thread is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Thread not found: {thread_id}",
        )
    return ThreadOut(**thread.to_dict())


@router.delete("/{thread_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_thread(
    thread_id: Annotated[str, Depends(require_thread)],
    store: Annotated[ThreadStore, Depends(thread_store_dep)],
) -> None:
    store.delete_thread(thread_id)


@router.get("/{thread_id}/messages", response_model=list[MessageOut])
def list_messages(
    thread_id: Annotated[str, Depends(require_thread)],
    store: Annotated[ThreadStore, Depends(thread_store_dep)],
) -> list[MessageOut]:
    return [message_to_out(m) for m in store.list_messages(thread_id)]


@router.post(
    "/{thread_id}/messages",
    response_model=ChatMessageResponse,
    dependencies=[Depends(enforce_rate_limit)],
)
def post_message(
    thread_id: Annotated[str, Depends(require_thread)],
    payload: ChatMessageRequest,
    store: Annotated[ThreadStore, Depends(thread_store_dep)],
    settings: Annotated[Settings, Depends(get_settings)],
    answer_fn: Annotated[AnswerQueryFn, Depends(get_answer_query)],
    idempotency_key: Annotated[str | None, Depends(optional_idempotency_key)],
) -> ChatMessageResponse:
    content = payload.content.strip()
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Message content must not be empty.",
            headers={"X-Error-Code": "empty_content"},
        )

    # Block PII before any DB write (architecture §6 / §8).
    if contains_pii(content):
        log_event("chat_pii_blocked", thread_id=thread_id)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Personal identifiers are not accepted. "
                "Do not share PAN, Aadhaar, account numbers, OTPs, email, or phone."
            ),
            headers={"X-Error-Code": "pii_blocked"},
        )

    if idempotency_key:
        prior = store.get_turn_by_idempotency(thread_id, idempotency_key)
        if prior is not None:
            user_msg, assistant_msg = prior
            return _chat_response_from_turn(user_msg, assistant_msg)

    history_limit = max(1, settings.history_window_turns) * 2
    history = store.list_messages(thread_id, limit=history_limit)
    prior_scheme_id = infer_prior_scheme_id(history)

    try:
        response = answer_fn(content, prior_scheme_id=prior_scheme_id)
    except Exception as exc:  # noqa: BLE001 — map infra failures to 503
        log_event("chat_backend_error", thread_id=thread_id, error_type=type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Assistant backend unavailable. Please try again later.",
        ) from exc

    if not isinstance(response, Response):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Assistant returned an unexpected payload.",
        )

    # Defense in depth: never persist PII even if it slipped past earlier gates.
    if contains_pii(response.text):
        log_event("chat_response_pii_blocked", thread_id=thread_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Assistant response failed safety checks.",
        )

    try:
        user_msg, assistant_msg = store.add_turn(
            thread_id,
            user_content=content,
            response=response,
            idempotency_key=idempotency_key,
        )
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Thread not found: {thread_id}",
        ) from exc

    log_event(
        "chat_turn",
        thread_id=thread_id,
        response_type=response.type,
        intent=response.intent,
        has_citation=response.citation is not None,
    )
    return _chat_response_from_turn(user_msg, assistant_msg, response=response)


def _chat_response_from_turn(
    user_msg,
    assistant_msg,
    *,
    response: Response | None = None,
) -> ChatMessageResponse:
    citation = None
    if response and response.citation is not None:
        citation = CitationOut(
            url=response.citation.url, title=response.citation.title
        )
    elif assistant_msg.citation is not None:
        citation = CitationOut(
            url=assistant_msg.citation.url, title=assistant_msg.citation.title
        )

    return ChatMessageResponse(
        type=(response.type if response else assistant_msg.type) or "answer",
        text=response.text if response else assistant_msg.content,
        disclaimer=(
            response.disclaimer
            if response
            else (assistant_msg.disclaimer or "Facts-only. No investment advice.")
        ),
        citation=citation,
        footer=response.footer if response else assistant_msg.footer,
        intent=response.intent if response else assistant_msg.intent,
        user_message_id=user_msg.id,
        assistant_message_id=assistant_msg.id,
    )
