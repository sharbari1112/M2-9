from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from mf_faq.api.schemas import MetaDisclaimerResponse, MetaSchemesResponse, SchemeOut
from mf_faq.config import Settings, get_settings
from mf_faq.schemes import SCHEMES

router = APIRouter(prefix="/meta", tags=["meta"])

EXAMPLE_QUESTIONS: tuple[str, ...] = (
    "What is the expense ratio of HDFC Large Cap Fund Direct Growth?",
    "What is the exit load for HDFC Mid Cap Fund?",
    "What is the minimum SIP amount for HDFC Multi Cap Fund?",
)


@router.get("/schemes", response_model=MetaSchemesResponse)
def list_schemes() -> MetaSchemesResponse:
    return MetaSchemesResponse(
        schemes=[
            SchemeOut(
                scheme_id=s.scheme_id,
                scheme_name=s.scheme_name,
                url=s.url,
            )
            for s in SCHEMES
        ],
        example_questions=list(EXAMPLE_QUESTIONS),
    )


@router.get("/disclaimer", response_model=MetaDisclaimerResponse)
def get_disclaimer(
    settings: Annotated[Settings, Depends(get_settings)],
) -> MetaDisclaimerResponse:
    return MetaDisclaimerResponse(disclaimer=settings.disclaimer)
