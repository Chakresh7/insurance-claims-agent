
from typing import Literal

from pydantic import BaseModel, Field


class ClaimAssessment(BaseModel):
    claim_id: str

    status: Literal[
        "ready_for_human_review",
        "pending_documents",
        "requires_investigation"
    ]

    risk_level: Literal[
        "low",
        "medium",
        "high",
        "unknown"
    ]

    summary: str

    document_findings: list[str] = Field(
        default_factory=list
    )

    policy_findings: list[str] = Field(
        default_factory=list
    )

    fraud_findings: list[str] = Field(
        default_factory=list
    )

    estimated_eligible_amount: float | None = None

    recommended_next_action: str

    human_approval_required: bool = True
