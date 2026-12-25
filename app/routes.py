"""The endpoints for leads and for the assistant."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.db.session import get_session
from app.db.models import LeadAnalysisRecord
from app.knowledge.provider import get_embedder
from app.knowledge.search import Embedder
from app.llm.analyzer import CompletionClient
from app.llm.provider import get_llm_client
from app.schemas import (
    AnswerSource,
    AskRequest,
    AskResponse,
    ErrorResponse,
    LeadAnalysisResponse,
    LeadRequest,
    LeadResponse,
)
from app.services import analysis as analysis_service
from app.services import assistant as assistant_service
from app.services import leads as lead_service

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_session)]
LLMDep = Annotated[CompletionClient, Depends(get_llm_client)]
EmbedderDep = Annotated[Embedder, Depends(get_embedder)]


def _to_analysis(record: LeadAnalysisRecord | None) -> LeadAnalysisResponse | None:
    """Expose the analysis only when it succeeded."""
    if record is None or record.status != "succeeded":
        return None
    return LeadAnalysisResponse(
        lead_score=record.lead_score,
        intent=record.intent,
        reason=record.reason,
        recommended_action=record.recommended_action,
    )


@router.post(
    "/lead",
    tags=["leads"],
    response_model=LeadResponse,
    status_code=201,
    responses={
        400: {"model": ErrorResponse, "description": "Business rule rejected the lead"},
        422: {"model": ErrorResponse, "description": "Request validation failed"},
    },
)
def create_lead(request: Request, lead: LeadRequest, session: SessionDep, llm: LLMDep):
    """Save the lead first, then score it. A failed score never loses the lead."""
    row = lead_service.create_lead(
        session, lead, request_id=request.state.request_id
    )
    analysis = _to_analysis(analysis_service.analyze_and_store(session, llm, row))
    return LeadResponse(
        lead_id=str(row.lead_id),
        name=row.name,
        email=row.email,
        company=row.company,
        message=row.message,
        received_at=row.received_at,
        analysis_status="succeeded" if analysis else "failed",
        analysis=analysis,
    )


@router.post(
    "/ask",
    response_model=AskResponse,
    tags=["assistant"],
    responses={503: {"model": ErrorResponse, "description": "Search or LLM is unavailable"}},
)
def ask(request: Request, body: AskRequest, session: SessionDep, llm: LLMDep, embedder: EmbedderDep):
    """Answer a question from the company documents, with sources."""
    result = assistant_service.ask(
        session, embedder, llm, body.question, request_id=request.state.request_id
    )
    return AskResponse(
        answered=result.answered,
        answer=result.answer,
        sources=[
            AnswerSource(
                number=number,
                document=passage.path,
                section=passage.heading,
                excerpt=passage.content[:300],
            )
            for number, passage in result.sources
        ],
    )
