from fastapi import APIRouter, Query, status

from src.schema.travel_schema import (
    RouteLegSchema,
    RouteSchema,
    TripCreateSchema,
    TripReorderSchema,
    TripSchema,
    TripTransportSchema,
    TripUpdateSchema,
    VisitCreateSchema,
    VisitSchema,
    VisitUpdateSchema,
)
from src.service.routing_service import RoutingService
from src.service.trip_service import TripService
from src.service.visit_service import VisitService
from src.utils.depends import CurrentUser

router = APIRouter()


@router.post(
    "/visits",
    response_model=VisitSchema,
    status_code=status.HTTP_201_CREATED,
    summary="Отметить посещение на карте",
)
async def create_visit(schema: VisitCreateSchema, user: CurrentUser):
    return await VisitService.create(user.id, schema)


@router.get(
    "/visits", response_model=list[VisitSchema], summary="История посещений от ранних к поздним"
)
async def list_visits(
    user: CurrentUser,
    trip_id: int | None = Query(None, ge=1),
    region: str | None = Query(None, max_length=8),
    year: int | None = Query(None, ge=1, le=9999),
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    include_planned: bool = Query(False, description="Добавить запланированные места маршрутов"),
):
    return await VisitService.list_all(
        user.id,
        trip_id=trip_id,
        region=region,
        year=year,
        offset=offset,
        limit=limit,
        include_planned=include_planned,
    )


@router.get("/visits/{visit_id}", response_model=VisitSchema, summary="Открыть запись дневника")
async def get_visit(visit_id: int, user: CurrentUser):
    return await VisitService.get(user.id, visit_id)


@router.patch(
    "/visits/{visit_id}", response_model=VisitSchema, summary="Изменить запись и состав фотографий"
)
async def update_visit(visit_id: int, schema: VisitUpdateSchema, user: CurrentUser):
    return await VisitService.update(user.id, visit_id, schema)


@router.delete(
    "/visits/{visit_id}", status_code=204, summary="Удалить отметку из дневника и с карты"
)
async def delete_visit(visit_id: int, user: CurrentUser):
    await VisitService.delete(user.id, visit_id)


@router.post(
    "/trips",
    response_model=TripSchema,
    status_code=status.HTTP_201_CREATED,
    summary="Создать поездку",
)
async def create_trip(schema: TripCreateSchema, user: CurrentUser):
    return await TripService.create(user.id, schema)


@router.get("/trips", response_model=list[TripSchema], summary="Мои поездки")
async def list_trips(
    user: CurrentUser, offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500)
):
    return await TripService.list_all(user.id, offset, limit)


@router.get(
    "/trips/{trip_id}", response_model=RouteSchema, summary="Получить маршрут по порядку мест"
)
async def get_trip(trip_id: int, user: CurrentUser):
    return await TripService.route(user.id, trip_id)


@router.get("/trips/{trip_id}/leg", response_model=RouteLegSchema)
async def trip_leg(
    trip_id: int, user: CurrentUser,
    from_visit_id: int = Query(..., ge=1), to_visit_id: int = Query(..., ge=1),
):
    return await RoutingService.leg(user.id, trip_id, from_visit_id, to_visit_id)


@router.put("/trips/{trip_id}/transport", status_code=204)
async def trip_transport(trip_id: int, schema: TripTransportSchema, user: CurrentUser):
    await TripService.transport(
        user.id, trip_id, schema.from_visit_id, schema.to_visit_id, schema.mode
    )


@router.patch("/trips/{trip_id}", response_model=TripSchema, summary="Изменить поездку")
async def update_trip(trip_id: int, schema: TripUpdateSchema, user: CurrentUser):
    return await TripService.update(user.id, trip_id, schema)


@router.put(
    "/trips/{trip_id}/order",
    status_code=204,
    summary="Изменить порядок мест в поездке",
)
async def reorder_trip(trip_id: int, schema: TripReorderSchema, user: CurrentUser):
    await TripService.reorder(user.id, trip_id, schema.visit_ids)


@router.delete("/trips/{trip_id}", status_code=204, summary="Удалить поездку, сохранив записи")
async def delete_trip(trip_id: int, user: CurrentUser):
    await TripService.delete(user.id, trip_id)
