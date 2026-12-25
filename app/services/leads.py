"""Business rules for a new lead, and saving it."""

import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.db.models import Lead
from app.exceptions import DisposableEmailError, LowEffortMessageError
from app.schemas import LeadRequest

logger = logging.getLogger("lead_api")

DISPOSABLE_DOMAINS = {
    "mailinator.com",
    "tempmail.com",
    "guerrillamail.com",
    "10minutemail.com",
    "throwawaymail.com",
}


def is_disposable_email(email: str) -> bool:
    """Check the domain against a list of throwaway email providers."""
    domain = email.split("@")[-1].lower()
    return domain in DISPOSABLE_DOMAINS


def is_low_effort_message(message: str) -> bool:
    """Check for messages made of one repeated character."""
    # Drop all whitespace, then check how many distinct characters remain.
    # 0 distinct = whitespace only, 1 distinct = one repeated character.
    compact = "".join(message.split())
    return len(set(compact)) <= 1


def create_lead(session: Session, data: LeadRequest, request_id: str) -> Lead:
    """Apply business rules, then persist the lead in one transaction."""
    if is_disposable_email(data.email):
        logger.warning("Rejected lead: disposable email domain %s", data.email.split("@")[-1])
        raise DisposableEmailError()

    if is_low_effort_message(data.message):
        logger.warning("Rejected lead: low-effort message")
        raise LowEffortMessageError()

    lead = Lead(
        lead_id=uuid.uuid4(),
        request_id=request_id,
        received_at=datetime.now(timezone.utc),
        name=data.name,
        email=data.email,
        company=data.company,
        message=data.message,
    )
    session.add(lead)
    session.commit()
    logger.info("Lead created: %s", lead.lead_id)
    return lead