from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.modules.health.service import liveness_payload, readiness_payload

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict[str, object]:
    return liveness_payload()


@router.get("/ready")
async def ready() -> JSONResponse:
    payload, status_code = await readiness_payload()
    return JSONResponse(content=payload, status_code=status_code)
