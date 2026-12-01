"""Load the sample claim data used by main.py.

Run after the schema has been migrated:

    alembic upgrade head
    python -m database.seed

Re-running is safe: rows that already exist are left unchanged.
"""

import asyncio
from datetime import date
from decimal import Decimal

from sqlalchemy import select

from database.connections import AsyncSessionLocal, engine
from database.models import Claim, ClaimDocument, Policy


def sample_policies() -> list[Policy]:
    return [
        Policy(
            policy_number="POL-10042",
            status="active",
            coverage_limit=Decimal(500000),
            deductible=Decimal(10000),
            used_amount=Decimal(50000),
            covered_types=["hospitalization"],
            exclusions=[],
        ),
        # Placeholder policy so the historical claim below has a valid parent.
        Policy(
            policy_number="POL-20001",
            status="active",
            coverage_limit=Decimal(500000),
            deductible=Decimal(10000),
            used_amount=Decimal(45000),
            covered_types=["hospitalization"],
            exclusions=[],
        ),
    ]


def sample_claims() -> list[Claim]:
    return [
        Claim(
            claim_id="CLM-2026-1042",
            customer_id="CUST-1001",
            policy_number="POL-10042",
            claim_type="hospitalization",
            claim_amount=Decimal(85000),
            hospital_id="HOSP-77",
            admission_date=date(2026, 11, 20),
            status="submitted",
        ),
        Claim(
            claim_id="CLM-OLD-100",
            customer_id="CUST-2001",
            policy_number="POL-20001",
            claim_type="hospitalization",
            claim_amount=Decimal(45000),
            hospital_id="HOSP-88",
            admission_date=date(2026, 10, 10),
            status="submitted",
        ),
    ]


def sample_documents() -> list[ClaimDocument]:
    def doc(claim_id: str, document_type: str, data: dict) -> ClaimDocument:
        return ClaimDocument(
            claim_id=claim_id,
            document_type=document_type,
            original_filename=f"{document_type}.pdf",
            storage_path=f"claims/{claim_id}/{document_type}.pdf",
            extraction_status="extracted",
            extracted_data=data,
        )

    claim_id = "CLM-2026-1042"
    return [
        doc(claim_id, "hospital_bill", {
            "service_start_date": "2026-11-21",
            "amount": 85000,
        }),
        doc(claim_id, "discharge_summary", {
            "admission_date": "2026-11-20",
        }),
        doc(claim_id, "medical_prescription", {}),
    ]


async def seed() -> None:
    async with AsyncSessionLocal() as session:
        for policy in sample_policies():
            if await session.get(Policy, policy.policy_number) is None:
                session.add(policy)

        for claim in sample_claims():
            if await session.get(Claim, claim.claim_id) is None:
                session.add(claim)

        await session.flush()

        for document in sample_documents():
            existing = await session.execute(
                select(ClaimDocument.id).where(
                    ClaimDocument.claim_id == document.claim_id,
                    ClaimDocument.document_type == document.document_type,
                )
            )
            if existing.first() is None:
                session.add(document)

        await session.commit()


async def main() -> None:
    try:
        await seed()
        print("Seed data loaded.")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
