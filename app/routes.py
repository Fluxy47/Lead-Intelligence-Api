from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.db.session import get_session
from app.schemas import ErrorResponse, LeadRequest, LeadResponse
from app.services import leads as lead_service

router = APIRouter(tags=["leads"])

SessionDep = Annotated[Session, Depends(get_session)]


@router.post(
    "/lead",
    response_model=LeadResponse,
    status_code=201,
    responses={
        400: {"model": ErrorResponse, "description": "Business rule rejected the lead"},
        422: {"model": ErrorResponse, "description": "Request validation failed"},
    },
)
def create_lead(request: Request, lead: LeadRequest, session: SessionDep):
    row = lead_service.create_lead(
        session, lead, request_id=request.state.request_id
    )
    return LeadResponse(
        lead_id=str(row.lead_id),
        name=row.name,
        email=row.email,
        company=row.company,
        message=row.message,
        received_at=row.received_at,
    )