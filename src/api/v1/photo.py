from fastapi import APIRouter, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.routing import APIRoute

from src.schema.travel_schema import PhotoImportSchema, PhotoSchema, VisitSchema
from src.service.photo_service import MAX_BYTES, PhotoService
from src.utils.depends import CurrentUser


class PhotoRoute(APIRoute):
    """Ограничить весь multipart-запрос до разбора и записи временных файлов."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def limited(request: Request):
            if request.method == "POST" and request.headers.get(
                "content-type", ""
            ).lower().startswith("multipart/"):
                size = request.headers.get("content-length")
                if size is None:
                    raise HTTPException(411, "Для загрузки укажите Content-Length")
                # Оставляем место под заголовки части и границы multipart.
                if not size.isdecimal() or int(size) > MAX_BYTES + 65536:
                    raise HTTPException(413, "Слишком большой запрос")
            return await handler(request)

        return limited


router = APIRouter(route_class=PhotoRoute)


@router.post(
    "",
    response_model=PhotoSchema,
    status_code=status.HTTP_201_CREATED,
    summary="Загрузить снимок и предложить место по EXIF",
)
async def upload_photo(file: UploadFile, user: CurrentUser):
    return await PhotoService.upload(user.id, file)


@router.post(
    "/{photo_id}/import",
    response_model=VisitSchema,
    status_code=201,
    summary="Подтвердить посещение по снимку",
)
async def import_photo(photo_id: int, schema: PhotoImportSchema, user: CurrentUser):
    return await PhotoService.confirm(user.id, photo_id, schema)


@router.get("", response_model=list[PhotoSchema], summary="Мои фотографии и черновики")
async def list_photos(
    user: CurrentUser,
    drafts: bool = False,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
):
    return await PhotoService.list_all(user.id, drafts, offset, limit)


@router.get(
    "/{photo_id}",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
    summary="Получить свой снимок",
)
async def get_photo(photo_id: int, user: CurrentUser):
    content = await PhotoService.content(user.id, photo_id)
    return Response(
        content, media_type="image/jpeg", headers={"Cache-Control": "private, no-store"}
    )


@router.delete("/{photo_id}", status_code=204, summary="Удалить фотографию")
async def delete_photo(photo_id: int, user: CurrentUser):
    await PhotoService.delete(user.id, photo_id)
