from itertools import pairwise

from fastapi import HTTPException
from tortoise.transactions import in_transaction

from src.database.travel_models import PhotoORM, TripORM, VisitORM
from src.schema.travel_schema import TripCreateSchema, TripSchema, TripUpdateSchema
from src.service.visit_service import VisitService
from src.utils.exception import TripNotFoundException


class TripService:
    @staticmethod
    async def transport(user_id: int, trip_id: int, source: int, target: int, mode: str):
        async with in_transaction():
            trip = await TripService.get(user_id, trip_id, lock=True)
            route = await TripService.route(user_id, trip_id)
            ids = [visit["id"] for visit in route["visits"]]
            if (source, target) not in pairwise(ids):
                raise HTTPException(422, "Выберите две соседние остановки маршрута")
            # Keep choices attached to a directed pair when stops are reordered.
            active = set(ids)
            modes = {
                key: value for key, value in trip.transport_modes.items()
                if all(int(part) in active for part in key.split(":"))
            }
            modes[f"{source}:{target}"] = mode
            trip.transport_modes = modes
            await trip.save()

    @staticmethod
    async def create(user_id: int, schema: TripCreateSchema) -> TripORM:
        return await TripORM.create(user_id=user_id, **schema.model_dump())

    @staticmethod
    async def list_all(user_id: int, offset: int, limit: int) -> list[TripORM]:
        return (
            await TripORM.filter(user_id=user_id, is_deleted=False)
            .order_by("-id")
            .offset(offset)
            .limit(limit)
        )

    @staticmethod
    async def get(user_id: int, trip_id: int, *, lock: bool = False) -> TripORM:
        query = TripORM.filter(user_id=user_id, id=trip_id, is_deleted=False)
        if lock:
            query = query.select_for_update()
        trip = await query.first()
        if not trip:
            raise TripNotFoundException
        return trip

    @staticmethod
    async def route(user_id: int, trip_id: int) -> dict:
        trip = await TripService.get(user_id, trip_id)
        visits = await VisitService.list_all(
            user_id, trip_id=trip_id, include_planned=True
        )
        visits.sort(key=lambda item: (item["position"], item["visited_on"], item["id"]))
        return {**TripSchema.model_validate(trip).model_dump(), "visits": visits}

    @staticmethod
    async def reorder(user_id: int, trip_id: int, visit_ids: list[int]) -> None:
        if len(set(visit_ids)) != len(visit_ids):
            raise HTTPException(422, "Места не должны повторяться")
        async with in_transaction():
            await TripService.get(user_id, trip_id, lock=True)
            existing = set(
                await VisitORM.filter(
                    user_id=user_id, trip_id=trip_id, is_deleted=False
                ).values_list("id", flat=True)
            )
            if set(visit_ids) != existing:
                raise HTTPException(422, "Укажите все места поездки в новом порядке")
            for index, visit_id in enumerate(visit_ids):
                await VisitORM.filter(
                    id=visit_id, user_id=user_id, trip_id=trip_id, is_deleted=False
                ).update(position=index)

    @staticmethod
    async def update(user_id: int, trip_id: int, schema: TripUpdateSchema) -> TripORM:
        async with in_transaction():
            trip = await TripService.get(user_id, trip_id, lock=True)
            for field, value in schema.model_dump(exclude_unset=True).items():
                setattr(trip, field, value)
            await trip.save()
            return trip

    @staticmethod
    async def delete(user_id: int, trip_id: int) -> None:
        """Удаление поездки сохраняет дневник, но убирает запланированные точки маршрута."""
        async with in_transaction():
            trip = await TripService.get(user_id, trip_id, lock=True)
            await VisitORM.filter(
                user_id=user_id, trip_id=trip_id, planned=False
            ).update(trip_id=None)
            planned_ids = await VisitORM.filter(
                user_id=user_id, trip_id=trip_id, planned=True, is_deleted=False
            ).values_list("id", flat=True)
            if planned_ids:
                await PhotoORM.filter(user_id=user_id, visit_id__in=planned_ids).update(
                    visit_id=None
                )
                await VisitORM.filter(id__in=planned_ids).update(is_deleted=True)
            trip.is_deleted = True
            await trip.save()
