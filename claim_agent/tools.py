"""Function tools used by the claim agents.

Every tool reads from the database through an async session and returns a
JSON string, so the model always receives structured, parseable output.
"""

import json
from datetime import date
from decimal import Decimal

from agents import function_tool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database.connections import AsyncSessionLocal
from database.models import Claim, ClaimDocument, Policy

REQUIRED_DOCUMENTS = ("hospital_bill", "discharge_summary", "medical_prescription")
EXTRACTED_STATUS = "extracted"
CENT = Decimal("0.01")

DATE_MISMATCH_SCORE = 30
DUPLICATE_SCORE = 50
MEDIUM_RISK_THRESHOLD = 30
HIGH_RISK_THRESHOLD = 70


def _to_json(payload: dict) -> str:
    return json.dumps(payload, default=str)


def _money(value: Decimal) -> float:
    return float(value)


def _parse_date(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


async def _load_documents(
    session: AsyncSession, claim_id: str
) -> dict[str, ClaimDocument]:
    result = await session.execute(
        select(ClaimDocument).where(ClaimDocument.claim_id == claim_id)
    )
    return {doc.document_type: doc for doc in result.scalars()}


def _is_available(doc: ClaimDocument | None) -> bool:
    return doc is not None and doc.extraction_status == EXTRACTED_STATUS


def _date_inconsistencies(documents: dict[str, ClaimDocument]) -> list[str]:
    bill = documents.get("hospital_bill")
    discharge = documents.get("discharge_summary")

    if not (_is_available(bill) and _is_available(discharge)):
        return []

    bill_date = _parse_date((bill.extracted_data or {}).get("service_start_date"))
    admission_date = _parse_date(
        (discharge.extracted_data or {}).get("admission_date")
    )

    if bill_date and admission_date and bill_date != admission_date:
        return ["Hospital bill service date differs from discharge summary admission date."]

    return []


async def _find_duplicates(session: AsyncSession, claim: Claim) -> list[Claim]:
    if claim.hospital_id is None or claim.admission_date is None:
        return []

    result = await session.execute(
        select(Claim).where(
            Claim.customer_id == claim.customer_id,
            Claim.hospital_id == claim.hospital_id,
            Claim.admission_date == claim.admission_date,
            Claim.claim_id != claim.claim_id,
        )
    )
    return list(result.scalars())


def _duplicate_summary(duplicates: list[Claim]) -> list[dict]:
    return [
        {
            "claim_id": c.claim_id,
            "customer_id": c.customer_id,
            "hospital_id": c.hospital_id,
            "admission_date": c.admission_date,
            "claim_amount": _money(c.claim_amount),
            "status": c.status,
        }
        for c in duplicates
    ]


@function_tool
async def fetch_claim_documents(claim_id: str) -> str:
    """
    Retrieve all extracted document information
    associated with an insurance claim.
    """

    async with AsyncSessionLocal() as session:
        documents = await _load_documents(session, claim_id)

    if not documents:
        return _to_json({"error": "Documents not found", "claim_id": claim_id})

    return _to_json({
        "claim_id": claim_id,
        "documents": [
            {
                "document_type": doc.document_type,
                "extraction_status": doc.extraction_status,
                "extracted_data": doc.extracted_data or {},
            }
            for doc in documents.values()
        ],
    })


@function_tool
async def validate_claim_documents(claim_id: str) -> str:
    """
    Validate document completeness and compare
    dates and amounts across submitted documents.
    """

    async with AsyncSessionLocal() as session:
        documents = await _load_documents(session, claim_id)

    if not documents:
        return _to_json({"error": "Documents not found", "claim_id": claim_id})

    missing = [
        name for name in REQUIRED_DOCUMENTS
        if not _is_available(documents.get(name))
    ]
    inconsistencies = _date_inconsistencies(documents)

    return _to_json({
        "claim_id": claim_id,
        "missing_documents": missing,
        "inconsistencies": inconsistencies,
        "documents_complete": not missing,
        "requires_investigation": bool(inconsistencies),
    })


@function_tool
async def lookup_policy(policy_number: str) -> str:
    """
    Retrieve insurance policy status, coverage,
    exclusions, limits and deductible information.
    """

    async with AsyncSessionLocal() as session:
        policy = await session.get(Policy, policy_number)

    if policy is None:
        return _to_json({"error": "Policy not found", "policy_number": policy_number})

    return _to_json({
        "policy_number": policy.policy_number,
        "status": policy.status,
        "covered_types": policy.covered_types,
        "coverage_limit": _money(policy.coverage_limit),
        "deductible": _money(policy.deductible),
        "already_used": _money(policy.used_amount),
        "exclusions": policy.exclusions,
    })


@function_tool
async def calculate_eligible_amount(
    policy_number: str,
    claim_amount: float,
    claim_type: str
) -> str:
    """
    Calculate an estimated eligible amount using
    the available policy limits and deductible.
    """

    if claim_amount < 0:
        return _to_json({"error": "Claim amount cannot be negative"})

    async with AsyncSessionLocal() as session:
        policy = await session.get(Policy, policy_number)

    if policy is None:
        return _to_json({"error": "Policy not found", "policy_number": policy_number})

    if policy.status != "active":
        return _to_json({
            "eligible": False,
            "reason": "Policy is not active",
            "estimated_amount": 0,
        })

    if claim_type not in policy.covered_types:
        return _to_json({
            "eligible": False,
            "reason": "Claim type is not covered",
            "estimated_amount": 0,
        })

    if claim_type in policy.exclusions:
        return _to_json({
            "eligible": False,
            "reason": "Claim type is excluded by the policy",
            "estimated_amount": 0,
        })

    amount = Decimal(str(claim_amount))
    available_limit = max(Decimal(0), policy.coverage_limit - policy.used_amount)
    amount_after_deductible = max(Decimal(0), amount - policy.deductible)
    estimated = min(amount_after_deductible, available_limit).quantize(CENT)

    return _to_json({
        "eligible": True,
        "claim_amount": _money(amount),
        "deductible": _money(policy.deductible),
        "available_limit": _money(available_limit),
        "estimated_amount": _money(estimated),
        "note": "Preliminary estimate, subject to policy terms and human review.",
    })


@function_tool
async def check_duplicate_claims(claim_id: str) -> str:
    """
    Search other claims for a matching customer,
    hospital and admission date combination.
    """

    async with AsyncSessionLocal() as session:
        claim = await session.get(Claim, claim_id)
        if claim is None:
            return _to_json({"error": "Claim not found", "claim_id": claim_id})
        duplicates = await _find_duplicates(session, claim)

    return _to_json({
        "claim_id": claim_id,
        "duplicate_matches": _duplicate_summary(duplicates),
        "duplicate_found": bool(duplicates),
    })


@function_tool
async def calculate_risk_indicators(claim_id: str) -> str:
    """
    Calculate deterministic risk indicators using
    document inconsistencies and duplicate claim checks.

    This is a screening score, not a fraud probability.
    """

    async with AsyncSessionLocal() as session:
        claim = await session.get(Claim, claim_id)
        documents = await _load_documents(session, claim_id)
        duplicates = await _find_duplicates(session, claim) if claim else []

    if claim is None or not documents:
        return _to_json({"error": "Claim or document data unavailable"})

    score = 0
    flags: list[str] = []

    if _date_inconsistencies(documents):
        score += DATE_MISMATCH_SCORE
        flags.append("Date inconsistency")

    if duplicates:
        score += DUPLICATE_SCORE
        flags.append("Potential duplicate claim")

    score = min(score, 100)

    if score >= HIGH_RISK_THRESHOLD:
        level = "high"
    elif score >= MEDIUM_RISK_THRESHOLD:
        level = "medium"
    else:
        level = "low"

    return _to_json({
        "claim_id": claim_id,
        "risk_score": score,
        "risk_level": level,
        "risk_flags": flags,
        "interpretation": (
            "Indicators require investigation; "
            "they do not establish fraud."
        ),
    })
