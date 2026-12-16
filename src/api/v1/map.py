from datetime import date
from hashlib import sha256
from typing import Literal

from fastapi import APIRouter, Header, Query, Response
from fastapi.responses import FileResponse

from src.schema.progress_schema import (
    AchievementSchema,
    AchievementSeenSchema,
    AchievementSummarySchema,
    CollectionSchema,
    ComparisonSchema,
    MapSchema,
    StampSchema,
    StatisticsSchema,
)
from src.schema.travel_schema import Latitude, Longitude, PlaceSchema, SuggestionSchema
from src.service.achievement_service import AchievementService
from src.service.catalog_service import REGION_FILE, REGION_MAP_FILE, catalog
from src.service.comparison_service import ComparisonService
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
    "/regions.map.json",
    response_class=FileResponse,
    summary="Упрощённые спроецированные контуры регионов для карты",
)
async def region_map():
    return FileResponse(
        REGION_MAP_FILE,
        media_type="application/json",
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
    return await AchievementService.list_for_user(user.id)


@router.get(
    "/achievements/summary",
    response_model=AchievementSummarySchema,
    summary="Краткая сводка по достижениям",
)
async def achievements_summary(user: CurrentUser):
    return await AchievementService.summary(user.id)


@router.post(
    "/achievements/seen",
    status_code=204,
    summary="Отметить достижения просмотренными",
)
async def achievements_seen(schema: AchievementSeenSchema, user: CurrentUser):
    await AchievementService.mark_seen(user.id, schema.keys)


@router.get(
    "/collections", response_model=list[CollectionSchema], summary="Прогресс тематических коллекций"
)
async def collections(user: CurrentUser):
    progress = await ProgressService.load(user.id)
    return progress.collections()


@router.get(
    "/map/compare", response_model=ComparisonSchema, summary="Сравнение карт путешественников"
)
async def compare_maps(
    user: CurrentUser,
    friend_id: int = Query(..., gt=0),
    if_none_match: str | None = Header(None),
):
    # Проверяем доступ при каждом запросе, даже когда у браузера уже есть карта.
    comparison = await ComparisonService.compare(user, friend_id)
    body = ComparisonSchema.model_validate(comparison).model_dump_json().encode()
    etag = f'W/"{sha256(body).hexdigest()}"'
    headers = {"Cache-Control": "private, no-cache", "Vary": "Authorization", "ETag": etag}
    if if_none_match == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=body, media_type="application/json", headers=headers)
