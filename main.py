import asyncio

from dotenv import load_dotenv

from claim_agent.pipeline import ClaimNotFoundError, assess_claim
from database.connections import engine

load_dotenv()

CLAIM_ID = "CLM-2026-1042"


async def main() -> None:
    print("Starting Insurance Claims Processing...")
    print("=" * 50)

    try:
        run = await assess_claim(CLAIM_ID)
    except ClaimNotFoundError:
        raise SystemExit(
            f"Claim {CLAIM_ID} not found. Run `python -m database.seed` first."
        )
    finally:
        await engine.dispose()

    print("\n========== FINAL CLAIM ASSESSMENT ==========\n")
    print(run.assessment.model_dump_json(indent=2))

    print("\n========== EXECUTION DETAILS ==========\n")
    if run.fallback_from:
        print(f"Run stopped early at '{run.fallback_from}'; resolved by fallback.")
    print("Total Requests:", run.requests)
    print("Input Tokens:", run.input_tokens)
    print("Output Tokens:", run.output_tokens)


if __name__ == "__main__":
    asyncio.run(main())
