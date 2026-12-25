"""Endpoints for the agent and for the person who reviews its drafts."""

import secrets
import uuid
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header
from fastapi.responses import FileResponse

from app import config
from app.agent.runner import ToolClient
from app.exceptions import ReviewAccessError
from app.llm.provider import get_agent_client
from app.routes import EmbedderDep, SessionDep
from app.schemas import (
    ApproveRequest,
    DraftCreated,
    DraftDetails,
    DraftReviewed,
    ErrorResponse,
    RejectRequest,
)
from app.services import outreach

router = APIRouter(tags=["outreach"])
PAGE = Path(__file__).parent / "static" / "review.html"

AgentDep = Annotated[ToolClient, Depends(get_agent_client)]


def require_reviewer(x_review_token: Annotated[str, Header()] = "") -> None:
    """Allow only people who know the review token."""
    expected = config.REVIEW_TOKEN
    if not expected or not secrets.compare_digest(x_review_token.encode(), expected.encode()):
        raise ReviewAccessError()


ERRORS = {code: {"model": ErrorResponse} for code in (404, 409, 503)}
REVIEW_ERRORS = {code: {"model": ErrorResponse} for code in (401, 404, 409)}


@router.post("/leads/{lead_id}/draft", status_code=201, responses=ERRORS)
def create_draft(
    lead_id: uuid.UUID, session: SessionDep, embedder: EmbedderDep, client: AgentDep
) -> DraftCreated:
    """Let the agent prepare an email. The answer contains no customer data."""
    draft = outreach.create_draft(session, embedder, client, lead_id)
    return DraftCreated(
        draft_id=draft.draft_id, status=draft.status, warnings=len(draft.warnings or [])
    )


@router.get("/drafts", dependencies=[Depends(require_reviewer)], responses=REVIEW_ERRORS)
def list_drafts(
    session: SessionDep, status: Literal["pending", "approved", "rejected"] = "pending"
) -> list[DraftDetails]:
    """List drafts for review."""
    return [
        DraftDetails(
            draft_id=draft.draft_id,
            status=draft.status,
            created_at=draft.created_at,
            lead={
                "name": lead.name,
                "email": lead.email,
                "company": lead.company,
                "message": lead.message,
                "score": analysis.lead_score if analysis else None,
                "reason": analysis.reason if analysis else None,
            },
            subject=draft.final_subject or draft.subject,
            body=draft.final_body or draft.body,
            sources=draft.sources or [],
            warnings=draft.warnings or [],
            steps=draft.steps,
            reviewed_by=draft.reviewed_by,
            review_note=draft.review_note,
        )
        for draft, lead, analysis in outreach.list_drafts(session, status)
    ]


@router.post(
    "/drafts/{draft_id}/approve",
    dependencies=[Depends(require_reviewer)],
    responses=REVIEW_ERRORS,
)
def approve(draft_id: uuid.UUID, body: ApproveRequest, session: SessionDep) -> DraftReviewed:
    """Approve a draft, with changes if needed."""
    draft = outreach.review(
        session, draft_id, decision="approved", reviewer=body.reviewer,
        subject=body.subject, body=body.body,
    )
    return DraftReviewed(draft_id=draft.draft_id, status=draft.status, reviewed_by=draft.reviewed_by)


@router.post(
    "/drafts/{draft_id}/reject",
    dependencies=[Depends(require_reviewer)],
    responses=REVIEW_ERRORS,
)
def reject(draft_id: uuid.UUID, body: RejectRequest, session: SessionDep) -> DraftReviewed:
    """Reject a draft and say why."""
    draft = outreach.review(
        session, draft_id, decision="rejected", reviewer=body.reviewer, note=body.note
    )
    return DraftReviewed(draft_id=draft.draft_id, status=draft.status, reviewed_by=draft.reviewed_by)


@router.get("/review", include_in_schema=False)
def review_page() -> FileResponse:
    """Serve the review page. It holds no data until the token is entered."""
    return FileResponse(PAGE, media_type="text/html")
