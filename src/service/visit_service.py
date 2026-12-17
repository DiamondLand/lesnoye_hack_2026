from collections import defaultdict
from datetime import date

from fastapi import HTTPException
from tortoise.expressions import F
from tortoise.transactions import in_transaction

from src.database.travel_models import PhotoORM, TripORM, VisitORM
from src.schema.travel_schema import VisitCreateSchema, VisitSchema, VisitUpdateSchema
from src.service.achievement_service import AchievementService
from src.service.catalog_service import catalog
from src.utils.exception import TripNotFoundException, VisitNotFoundException


async def _serialize_visits(user_id: int, visits: list[VisitORM]) -> list[dict]:
    """Загрузить идентификаторы снимков за один запрос, без содержимого файлов."""
    if not visits:
        return []
    photo_ids = defaultdict(list)
    photos = (
        await PhotoORM.filter(user_id=user_id, visit_id__in=[item.id for item in visits])
        .order_by("id")
        .values("visit_id", "id")
    )
    for photo in photos:
        photo_ids[photo["visit_id"]].append(photo["id"])

    fields = VisitSchema.model_fields.keys() - {"photo_ids"}
    return [
        {
            **{
                field: (
                    catalog.normalize_region_code(getattr(item, field))
                    if field in {"region_code", "place_id"} and getattr(item, field)
                    else getattr(item, field)
                )
                for field in fields
            },
            "photo_ids": photo_ids[item.id],
        }
        for item in visits
    ]


async def _set_photos(visit: VisitORM, ids: list[int]) -> None:
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "Фотографии не должны повторяться")
    photos = PhotoORM.filter(user_id=visit.user_id)
    if ids:
        selected = (
            await photos.filter(id__in=ids)
            .order_by("id")
            .only("id", "visit_id")
            .select_for_update()
        )
        if len(selected) != len(ids):
            raise HTTPException(404, "Фотография не найдена")
        if any(photo.visit_id not in (None, visit.id) for photo in selected):
            raise HTTPException(409, "Фотография уже прикреплена к другому посещению")
    # Снятые с записи фотографии возвращаются в черновики владельца.
    await photos.filter(visit_id=visit.id).update(visit_id=None)
    if ids:
        await photos.filter(id__in=ids).update(visit_id=visit.id)


async def _ensure_unique_place(
    user_id: int,
    values: dict,
    exclude_id: int | None = None,
    *,
    planned: bool = False,
    trip_id: int | None = None,
) -> None:
    """One city/place opens one diary mark; planned stops are unique within a route trip."""
    city_id = values.get("city_id")
    place_id = values.get("place_id")
    query = VisitORM.filter(user_id=user_id, is_deleted=False, planned=planned)
    if planned and trip_id is not None:
        query = query.filter(trip_id=trip_id)
    if exclude_id is not None:
        query = query.exclude(id=exclude_id)
    # A landmark belongs to a city, but it is a separate diary/passport
    # location. Do not reject the first landmark just because its city is
    # already recorded. Cities themselves remain unique across all visits.
    kind = values.get("kind")
    if kind == "city" and city_id:
        existing = await query.filter(city_id=city_id).first()
    elif place_id:
        existing = await query.filter(place_id=place_id).first()
    else:
        existing = None
    if existing:
        if planned:
            label = values.get("name") or existing.name
            raise HTTPException(
                status_code=409,
                detail=f"Место «{label}» уже есть в этом маршруте.",
            )
        place = catalog.places.get(place_id) if place_id else None
        label = place.name if place else existing.name
        scope = "городе" if kind == "city" else "локации"
        raise HTTPException(
            status_code=409,
            detail=f"Вы уже были в {scope} «{label}». Повторная отметка не нужна.",
        )


async def _next_position(user_id: int, trip_id: int, exclude_id: int | None = None) -> int:
    query = VisitORM.filter(user_id=user_id, trip_id=trip_id, is_deleted=False)
    if exclude_id is not None:
        query = query.exclude(id=exclude_id)
    last = await query.order_by("-position").first()
    return last.position + 1 if last else 0


async def _values(user_id: int, schema: VisitUpdateSchema) -> dict:
    data = schema.model_dump(exclude_unset=True, exclude={"location", "photo_ids"})
    if schema.location:
        data.update(catalog.resolve(schema.location).model_dump())
    if schema.trip_id:
        trip = (
            await TripORM.filter(id=schema.trip_id, user_id=user_id, is_deleted=False)
            .select_for_update()
            .first()
        )
        if not trip:
            raise TripNotFoundException
    return data


class VisitService:
    @staticmethod
    async def create(user_id: int, schema: VisitCreateSchema) -> dict:
        planned = bool(schema.planned)
        async with in_transaction():
            values = await _values(user_id, schema)
            values["planned"] = planned
            if planned and not values.get("visited_on"):
                values["visited_on"] = date.today()
            await _ensure_unique_place(
                user_id, values, planned=planned, trip_id=schema.trip_id
            )
            if schema.trip_id and "position" not in schema.model_fields_set:
                values["position"] = await _next_position(user_id, schema.trip_id)
            elif schema.trip_id and "position" in schema.model_fields_set:
                await VisitORM.filter(
                    user_id=user_id, trip_id=schema.trip_id, is_deleted=False,
                    position__gte=values["position"],
                ).update(position=F("position") + 1)
            visit = await VisitORM.create(user_id=user_id, **values)
            if schema.photo_ids:
                await _set_photos(visit, schema.photo_ids)
            result = (await _serialize_visits(user_id, [visit]))[0]
        if not planned:
            await AchievementService.sync(user_id)
        return result

    @staticmethod
    async def list_all(
        user_id: int,
        *,
        trip_id: int | None = None,
        region: str | None = None,
        year: int | None = None,
        offset: int = 0,
        limit: int | None = None,
        include_planned: bool = False,
    ) -> list[dict]:
        """Порядок записей совпадает с порядком воспроизведения маршрута."""
        visits = VisitORM.filter(user_id=user_id, is_deleted=False)
        if not include_planned:
            visits = visits.filter(planned=False)
        if trip_id:
            visits = visits.filter(trip_id=trip_id)
        if region:
            visits = visits.filter(region_code=region)
        if year:
            visits = visits.filter(
                visited_on__gte=date(year, 1, 1), visited_on__lte=date(year, 12, 31)
            )
        if limit is not None:
            visits = visits.offset(offset).limit(limit)
        return await _serialize_visits(user_id, await visits)

    @staticmethod
    async def get(user_id: int, visit_id: int) -> dict:
        visit = await VisitORM.get_or_none(user_id=user_id, id=visit_id, is_deleted=False)
        if not visit:
            raise VisitNotFoundException
        return (await _serialize_visits(user_id, [visit]))[0]

    @staticmethod
    async def update(user_id: int, visit_id: int, schema: VisitUpdateSchema) -> dict:
        async with in_transaction():
            values = await _values(user_id, schema)
            visit = (
                await VisitORM.filter(user_id=user_id, id=visit_id, is_deleted=False)
                .select_for_update()
                .first()
            )
            if not visit:
                raise VisitNotFoundException
            location_changed = any(
                field in values and getattr(visit, field) != values[field]
                for field in ("place_id", "city_id", "kind", "name", "latitude", "longitude", "region_code")
            )
            if visit.planned and "trip_id" in values and values["trip_id"] is None:
                raise HTTPException(422, "Место маршрута должно оставаться в поездке")
            if location_changed:
                await _ensure_unique_place(
                    user_id,
                    values,
                    exclude_id=visit.id,
                    planned=visit.planned,
                    trip_id=values.get("trip_id", visit.trip_id),
                )
            if (
                schema.trip_id
                and schema.trip_id != visit.trip_id
                and "position" not in schema.model_fields_set
            ):
                values["position"] = await _next_position(
                    user_id, schema.trip_id, exclude_id=visit.id
                )
            for key, value in values.items():
                setattr(visit, key, value)
            if schema.photo_ids is not None:
                await _set_photos(visit, schema.photo_ids)
            await visit.save()
            result = (await _serialize_visits(user_id, [visit]))[0]
        if not visit.planned and location_changed:
            await AchievementService.sync(user_id)
        return result

    @staticmethod
    async def delete(user_id: int, visit_id: int) -> None:
        async with in_transaction():
            visit = (
                await VisitORM.filter(user_id=user_id, id=visit_id, is_deleted=False)
                .select_for_update()
                .first()
            )
            if not visit:
                raise VisitNotFoundException
            await _set_photos(visit, [])
            visit.is_deleted = True
            await visit.save()
        await AchievementService.sync(user_id)
