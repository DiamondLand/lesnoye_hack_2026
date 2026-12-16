from fastapi import APIRouter

from src.schema.auth_schema import SettingsSchema, SettingsUpdateSchema, UserSchema
from src.schema.travel_schema import TripSchema
from src.service.achievement_service import AchievementService
from src.service.photo_service import PhotoService
from src.service.profile_service import ProfileService
from src.service.progress_service import ProgressService
from src.service.trip_service import TripService
from src.service.visit_service import VisitService
from src.utils.depends import CurrentUser

router = APIRouter()


@router.get("/profile/summary", summary="Сводка личного кабинета")
async def profile_summary(user: CurrentUser) -> dict:
    progress = await ProgressService.load(user.id)
    achievements = await AchievementService.summary(user.id)
    collections = progress.collections()
    return {
        "user": UserSchema.model_validate(user).model_dump(mode="json"),
        "stats": progress.statistics(),
        "achievements": achievements,
        "collections": {
            "completed": sum(1 for item in collections if item["completed"]),
            "total": len(collections),
        },
    }


@router.get("/settings", response_model=SettingsSchema, summary="Настройки пользователя")
async def get_settings(user: CurrentUser):
    return await ProfileService.settings(user)


@router.patch("/settings", response_model=SettingsSchema, summary="Изменить настройки")
async def update_settings(schema: SettingsUpdateSchema, user: CurrentUser):
    return await ProfileService.update_settings(user, schema)


@router.get("/profile/export", summary="Выгрузить данные профиля")
async def export_profile(user: CurrentUser) -> dict:
    return {
        "user": UserSchema.model_validate(user).model_dump(mode="json"),
        "settings": SettingsSchema.model_validate(
            await ProfileService.settings(user)
        ).model_dump(mode="json"),
        "visits": await VisitService.list_all(user.id),
        "trips": [
            TripSchema.model_validate(trip).model_dump(mode="json")
            for trip in await TripService.list_all(user.id, 0, 500)
        ],
        "photos": await PhotoService.list_all(user.id, False, 0, 100),
    }
