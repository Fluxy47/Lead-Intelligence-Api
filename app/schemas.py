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
