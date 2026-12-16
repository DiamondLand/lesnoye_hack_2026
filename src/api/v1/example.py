from fastapi import APIRouter

from src.service.ping_service import PingService

router = APIRouter()


@router.get("/ping", summary="Проверить доступность API")
async def ping() -> dict[str, str]:
    return await PingService.ping()
