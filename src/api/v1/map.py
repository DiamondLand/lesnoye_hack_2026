from datetime import date
from typing import Literal

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse

from src.schema.progress_schema import (
    AchievementSchema,
    CollectionSchema,
    MapSchema,
    StampSchema,
    StatisticsSchema,
)
from src.schema.travel_schema import Latitude, Longitude, PlaceSchema, SuggestionSchema
from src.service.catalog_service import REGION_FILE, catalog
from src.service.progress_service import ProgressService
from src.utils.depends import CurrentUser

router = APIRouter()


@router.get("/regions.geojson", response_class=FileResponse, summary="Границы регионов для карты")
async def regions():
    return FileResponse(
        REGION_FILE,
        media_type="application/geo+json",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@router.get(
    "/places",
    response_model=list[PlaceSchema],
    summary="Найти регион, город или достопримечательность",
)
async def places(
    q: str = Query("", max_length=200),
    kind: Literal["region", "city", "landmark"] | None = None,
    region: str | None = Query(None, max_length=8),
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
):
    return catalog.search(q, kind, region, offset, limit)


@router.get(
    "/places/nearby", response_model=SuggestionSchema, summary="Определить место по координатам"
)
async def nearby(latitude: Latitude, longitude: Longitude):
    return catalog.suggest(latitude, longitude)


@router.get("/map", response_model=MapSchema, summary="Личная карта и хронология на выбранную дату")
async def traveler_map(user: CurrentUser, until: date | None = None):
    progress = await ProgressService.load(user.id, until)
    return progress.map()


@router.get("/stats", response_model=StatisticsSchema, summary="Статистика, округа и уровень")
async def statistics(user: CurrentUser):
    progress = await ProgressService.load(user.id)
    return progress.statistics()


@router.get("/passport", response_model=list[StampSchema], summary="Штампы с датами открытия")
async def passport(user: CurrentUser):
    progress = await ProgressService.load(user.id)
    return progress.passport()


@router.get("/achievements", response_model=list[AchievementSchema], summary="Достижения и цели")
async def achievements(user: CurrentUser):
    progress = await ProgressService.load(user.id)
    return progress.achievements()


@router.get(
    "/collections", response_model=list[CollectionSchema], summary="Прогресс тематических коллекций"
)
async def collections(user: CurrentUser):
    progress = await ProgressService.load(user.id)
    return progress.collections()
