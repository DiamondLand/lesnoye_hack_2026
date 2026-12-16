import secrets
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response

from src.core import config
from src.service.analytics_service import AnalyticsService

PeriodFrom = Annotated[date | None, Query(description="Начало периода, включительно")]
PeriodTo = Annotated[date | None, Query(description="Конец периода, включительно")]


def require_export_token(
    x_analytics_token: Annotated[str | None, Header(alias="X-Analytics-Token")] = None,
    token: str | None = Query(default=None, include_in_schema=False),
) -> None:
    expected = config.ANALYTICS_EXPORT_TOKEN
    if not expected:
        raise HTTPException(503, "Экспорт аналитики не настроен")
    provided = x_analytics_token or token
    if not provided or not secrets.compare_digest(provided, expected):
        raise HTTPException(401, "Неверный токен экспорта аналитики")


def _check_period(date_from: date | None, date_to: date | None) -> None:
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "date_from не может быть позже date_to")


router = APIRouter(dependencies=[Depends(require_export_token)])


@router.get(
    "/analytics/export",
    summary="Скачать ZIP с обезличенной аналитикой направлений",
    responses={200: {"content": {"application/zip": {}}}},
)
async def export_analytics(date_from: PeriodFrom = None, date_to: PeriodTo = None):
    _check_period(date_from, date_to)
    content, filename = await AnalyticsService.export(date_from, date_to)
    return Response(
        content=content,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/analytics/summary",
    summary="Сводка аналитики для демо и дашборда",
)
async def analytics_summary(date_from: PeriodFrom = None, date_to: PeriodTo = None):
    _check_period(date_from, date_to)
    return await AnalyticsService.summary(date_from, date_to)
