import asyncio
import math
import struct
from datetime import date, datetime
from io import BytesIO

from fastapi import HTTPException, UploadFile
from PIL import Image, ImageOps

from src.database.travel_models import PhotoORM
from src.schema.travel_schema import (
    LocationSchema,
    PhotoImportSchema,
    PointSchema,
    VisitCreateSchema,
)
from src.service.catalog_service import catalog
from src.service.visit_service import VisitService
from src.utils.exception import PhotoNotFoundException

MAX_BYTES = 12 * 1024 * 1024
MAX_PIXELS = 32_000_000
MAX_AVATAR_BYTES = 2 * 1024 * 1024
MAX_AVATAR_PIXELS = 4_000_000
AVATAR_SIZE = 1024
PHOTO_FIELDS = ("id", "visit_id", "latitude", "longitude", "taken_at", "created_at")


def _coordinate(parts, reference: str, directions: str, maximum: int) -> float:
    degrees, minutes, seconds = map(float, parts)
    if isinstance(reference, bytes):
        reference = reference.decode("ascii")
    if reference not in tuple(directions) or not (0 <= minutes < 60 and 0 <= seconds < 60):
        raise ValueError
    value = degrees + minutes / 60 + seconds / 3600
    if not math.isfinite(value) or not 0 <= value <= maximum:
        raise ValueError
    return -value if reference == directions[1] else value


def _metadata(image: Image.Image) -> dict:
    """Дата и геометка независимы. Неполные данные можно дополнить вручную."""
    result = {"taken_at": None, "latitude": None, "longitude": None}
    exif = image.getexif()
    try:
        # DateTimeOriginal находится в отдельном IFD у большинства камер.
        details = exif.get_ifd(0x8769)
        raw = details.get(36867) or exif.get(36867) or details.get(36868) or exif.get(306)
        if raw:
            result["taken_at"] = datetime.strptime(
                str(raw).strip(), "%Y:%m:%d %H:%M:%S"
            ).isoformat()
    except (ValueError, KeyError, TypeError, OSError, struct.error):
        pass
    try:
        gps = exif.get_ifd(0x8825)
        latitude = _coordinate(gps[2], gps[1], "NS", 90)
        longitude = _coordinate(gps[4], gps[3], "EW", 180)
        result.update(latitude=latitude, longitude=longitude)
    except (ValueError, KeyError, TypeError, OSError, ArithmeticError, struct.error):
        pass
    return result


def _prepare_image(
    data: bytes, *, max_pixels: int = MAX_PIXELS, size: int = 2560
) -> dict:
    """Проверить реальный формат и сохранить копию без исходных метаданных."""
    try:
        with Image.open(BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.width * image.height > max_pixels:
                raise HTTPException(
                    413, f"Изображение больше {max_pixels // 1_000_000} мегапикселей"
                )
            image.load()
            metadata = _metadata(image)
            image.thumbnail((size, size))
            preview = ImageOps.exif_transpose(image).convert("RGB")
            preview.info.clear()
            buffer = BytesIO()
            preview.save(buffer, "JPEG", quality=90)
            return {**metadata, "image": buffer.getvalue()}
    except Image.DecompressionBombError as exc:
        raise HTTPException(413, "Слишком большое изображение") from exc
    except (
        ValueError,
        TypeError,
        SyntaxError,
        OSError,
        struct.error,
        IndexError,
        OverflowError,
    ) as exc:
        raise HTTPException(422, "Ожидается изображение JPEG, PNG или WebP") from exc


def prepare_avatar(data: bytes) -> bytes:
    """Подготовить аватар: проверить формат и уменьшить до 1024 px без EXIF."""
    return _prepare_image(data, max_pixels=MAX_AVATAR_PIXELS, size=AVATAR_SIZE)["image"]


def _serialize_photo(data: dict) -> dict:
    suggestion = None
    if data["latitude"] is not None and data["longitude"] is not None:
        suggestion = catalog.suggest(data["latitude"], data["longitude"])
    return {**data, "suggestion": suggestion}


class PhotoService:
    @staticmethod
    async def confirm(user_id: int, photo_id: int, schema: PhotoImportSchema) -> dict:
        """Добавить запись только после подтверждения пользователем."""
        photo = await PhotoORM.filter(user_id=user_id, id=photo_id).only(*PHOTO_FIELDS).first()
        if not photo:
            raise PhotoNotFoundException
        if photo.visit_id:
            raise HTTPException(409, "Снимок уже прикреплён к посещению")

        day = schema.visited_on
        if not day and photo.taken_at:
            day = datetime.fromisoformat(photo.taken_at).date()
        if not day or day > date.today():
            raise HTTPException(422, "Укажите дату посещения")

        location = schema.location
        if not location and photo.latitude is not None and photo.longitude is not None:
            suggestion = catalog.suggest(photo.latitude, photo.longitude)
            place = suggestion.landmark or suggestion.city
            if place:
                location = LocationSchema(place_id=place.place_id)
            elif suggestion.region:
                location = LocationSchema(
                    point=PointSchema(
                        name=suggestion.region.name,
                        latitude=photo.latitude,
                        longitude=photo.longitude,
                    )
                )
        if not location:
            raise HTTPException(422, "Выберите место на карте")

        visit = VisitCreateSchema(
            location=location,
            visited_on=day,
            trip_id=schema.trip_id,
            position=schema.position,
            photo_ids=[photo_id],
        )
        return await VisitService.create(user_id, visit)

    @staticmethod
    async def upload(user_id: int, file: UploadFile) -> dict:
        data = await file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "Можно загрузить файл размером до 12 МБ")
        values = await asyncio.to_thread(_prepare_image, data)
        photo = await PhotoORM.create(user_id=user_id, **values)
        return _serialize_photo({field: getattr(photo, field) for field in PHOTO_FIELDS})

    @staticmethod
    async def list_all(user_id: int, drafts: bool, offset: int, limit: int) -> list[dict]:
        query = PhotoORM.filter(user_id=user_id)
        if drafts:
            query = query.filter(visit_id__isnull=True)
        items = await query.order_by("-id").offset(offset).limit(limit).values(*PHOTO_FIELDS)
        return [_serialize_photo(item) for item in items]

    @staticmethod
    async def content(user_id: int, photo_id: int) -> bytes:
        photo = await PhotoORM.filter(user_id=user_id, id=photo_id).only("image").first()
        if not photo:
            raise PhotoNotFoundException
        return photo.image

    @staticmethod
    async def delete(user_id: int, photo_id: int) -> None:
        if not await PhotoORM.filter(user_id=user_id, id=photo_id).delete():
            raise PhotoNotFoundException
