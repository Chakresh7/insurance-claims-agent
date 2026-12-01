"""Run the claim assessment pipeline for a stored claim.

Shared by the command-line script (main.py) and the HTTP API (api/app.py).
"""

import json
from dataclasses import dataclass

from agents import Runner
from sqlalchemy import select

from claim_agent.agent import intake_agent, resolution_agent
from database.connections import AsyncSessionLocal
from database.models import Claim
from schemas.claim import ClaimAssessment

MAX_TURNS = 15


class ClaimNotFoundError(LookupError):
    """Raised when a claim ID is not in the database."""


@dataclass(frozen=True)
class AssessmentRun:
    assessment: ClaimAssessment
    requests: int
    input_tokens: int
    output_tokens: int
    # Name of the agent that ended the run with text, if the fallback ran.
    fallback_from: str | None


async def load_claim_payload(claim_id: str) -> dict:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(Claim).where(Claim.claim_id == claim_id)
        )
        claim = result.scalar_one_or_none()

    if claim is None:
        raise ClaimNotFoundError(claim_id)

    return {
        "claim_id": claim.claim_id,
        "customer_id": claim.customer_id,
        "policy_number": claim.policy_number,
        "claim_type": claim.claim_type,
        "claim_amount": float(claim.claim_amount),
        "hospital_id": claim.hospital_id,
        "admission_date": claim.admission_date.isoformat()
        if claim.admission_date
        else None,
    }


async def assess_claim(claim_id: str) -> AssessmentRun:
    claim = await load_claim_payload(claim_id)

    result = await Runner.run(
        starting_agent=intake_agent,
        input=json.dumps(claim, indent=2),
        max_turns=MAX_TURNS,
    )

    usage = result.context_wrapper.usage
    fallback_from = None
    final = result.final_output

    if not isinstance(final, ClaimAssessment):
        # A specialist ended the run with plain text instead of handing off.
        # Resolution is the only agent with the structured output type, so
        # hand it the conversation so far to produce the assessment.
        fallback_from = result.last_agent.name
        history = result.to_input_list()
        history.append({
            "role": "user",
            "content": "Produce the final claim assessment from the findings above.",
        })
        result = await Runner.run(
            starting_agent=resolution_agent,
            input=history,
            max_turns=MAX_TURNS,
        )
        usage.add(result.context_wrapper.usage)
        final = result.final_output

    if not isinstance(final, ClaimAssessment):
        raise TypeError(
            f"Expected a ClaimAssessment, got {type(final).__name__}."
        )

    return AssessmentRun(
        assessment=final,
        requests=usage.requests,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        fallback_from=fallback_from,
    )
