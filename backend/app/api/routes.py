from fastapi import APIRouter

router = APIRouter()


@router.get("/health", tags=["system"])
async def health() -> dict[str, str]:
    """Process liveness only; dependency readiness is not asserted here."""
    return {"status": "ok"}

