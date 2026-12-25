from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.db.session import get_session
from app.db.models import LeadAnalysisRecord
from app.llm.analyzer import CompletionClient
from app.llm.provider import get_llm_client
from app.schemas import ErrorResponse, LeadAnalysisResponse, LeadRequest, LeadResponse
from app.services import analysis as analysis_service
from app.services import leads as lead_service

router = APIRouter(tags=["leads"])

SessionDep = Annotated[Session, Depends(get_session)]
LLMDep = Annotated[CompletionClient, Depends(get_llm_client)]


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