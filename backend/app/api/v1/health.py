from fastapi import APIRouter

from app.core.config import settings
from app.db.mongo import ping

router = APIRouter(tags=["health"])


@router.get("/health")
async def health():
    return {"status": "ok", "app": settings.APP_NAME}


@router.get("/ready")
async def ready():
    await ping()
    return {"status": "ready"}
