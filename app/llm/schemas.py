"""Output contract for lead analysis: the validated model and the provider-side schema."""

from typing import Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field

Intent = Literal[
    "purchase_inquiry",
    "pricing_question",
    "general_question",
    "support_request",
    "spam",
]
Action = Literal["contact_immediately", "nurture", "request_more_info", "discard"]

INTENTS: tuple[str, ...] = get_args(Intent)
ACTIONS: tuple[str, ...] = get_args(Action)

REASON_MAX_LENGTH = 500


class LeadAnalysis(BaseModel):
    # strict: reject "85" or 85.0 for an int instead of silently coercing.
    # str_strip_whitespace: a whitespace-only reason fails min_length.
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    lead_score: int = Field(ge=0, le=100)
    intent: Intent
    reason: str = Field(min_length=1, max_length=REASON_MAX_LENGTH)
    recommended_action: Action


# Provider-side schema: constrains shape only. Range and length rules stay in the
# Pydantic model above, because strict provider modes support few JSON Schema keywords.
RESPONSE_FORMAT: dict[str, Any] = {
    "type": "json_schema",
    "json_schema": {
        "name": "lead_analysis",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "lead_score": {"type": "integer"},
                "intent": {"type": "string", "enum": list(INTENTS)},
                "reason": {"type": "string"},
                "recommended_action": {"type": "string", "enum": list(ACTIONS)},
            },
            "required": list(LeadAnalysis.model_fields),
            "additionalProperties": False,
        },
    },
}