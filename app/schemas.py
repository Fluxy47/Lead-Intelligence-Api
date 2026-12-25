"""The shape of every request and answer. FastAPI refuses requests that do not fit."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

from app.llm.schemas import Action, Intent

class LeadRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    company: str | None = Field(default=None, min_length=2, max_length=100)
    message: str = Field(min_length=10, max_length=2000)

class LeadAnalysisResponse(BaseModel):
    lead_score: int
    intent: Intent
    reason: str
    recommended_action: Action

class LeadResponse(BaseModel):
    lead_id: str
    name: str
    email: EmailStr
    company: str | None
    message: str
    received_at: datetime
    analysis_status: Literal["succeeded", "failed"]
    analysis: LeadAnalysisResponse | None

class FieldError(BaseModel):
    field: str
    message: str

class ErrorResponse(BaseModel):
    error_code: str
    message: str
    details: list[FieldError] | None = None

class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)

class AnswerSource(BaseModel):
    number: int
    document: str
    section: str
    excerpt: str

class AskResponse(BaseModel):
    answered: bool
    answer: str
    sources: list[AnswerSource]

class DraftCreated(BaseModel):
    draft_id: uuid.UUID
    status: str
    warnings: int

class DraftLead(BaseModel):
    name: str
    email: str
    company: str | None
    message: str
    score: int | None
    reason: str | None

class DraftSource(BaseModel):
    document: str
    section: str
    content: str

class DraftDetails(BaseModel):
    draft_id: uuid.UUID
    status: str
    created_at: datetime
    lead: DraftLead
    subject: str
    body: str
    sources: list[DraftSource]
    warnings: list[str]
    steps: list[dict]
    reviewed_by: str | None
    review_note: str | None

class ApproveRequest(BaseModel):
    model_config = {"str_strip_whitespace": True}

    reviewer: str = Field(min_length=2, max_length=100)
    subject: str | None = Field(default=None, min_length=1, max_length=200)
    body: str | None = Field(default=None, min_length=1, max_length=5000)

class RejectRequest(BaseModel):
    model_config = {"str_strip_whitespace": True}

    reviewer: str = Field(min_length=2, max_length=100)
    note: str = Field(min_length=3, max_length=500)

class DraftReviewed(BaseModel):
    draft_id: uuid.UUID
    status: str
    reviewed_by: str
