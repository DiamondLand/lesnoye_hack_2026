import asyncio
from datetime import UTC, datetime

from fastapi import HTTPException, UploadFile

from src.database.auth_models import AvatarORM, UserORM, UserSettingsORM
from src.schema.auth_schema import SettingsUpdateSchema, UserUpdateSchema
from src.service.catalog_service import catalog
from src.service.photo_service import MAX_AVATAR_BYTES, prepare_avatar


class ProfileService:
    @staticmethod
    async def update(user: UserORM, schema: UserUpdateSchema) -> UserORM:
        values = schema.model_dump(exclude_unset=True)
        region = values.get("home_region_code")
        if region is not None:
            region = catalog.normalize_region_code(region)
            values["home_region_code"] = region
            place = catalog.places.get(region)
            if not place or place.kind != "region":
                raise HTTPException(422, "Регион не найден")
        for field, value in values.items():
            setattr(user, field, value)
        await user.save()
        return user

    @staticmethod
    async def upload_avatar(user: UserORM, file: UploadFile) -> UserORM:
        data = await file.read(MAX_AVATAR_BYTES + 1)
        if len(data) > MAX_AVATAR_BYTES:
            raise HTTPException(413, "Можно загрузить аватар размером до 2 МБ")
        image = await asyncio.to_thread(prepare_avatar, data)
        await AvatarORM.update_or_create(user=user, defaults={"image": image})
        user.avatar_updated_at = datetime.now(UTC)
        await user.save()
        return user

    @staticmethod
    async def avatar_content(user: UserORM) -> bytes:
        avatar = await AvatarORM.filter(user_id=user.id).only("image").first()
        if not avatar:
            raise HTTPException(404, "Аватар не найден")
        return avatar.image

    @staticmethod
    async def delete_avatar(user: UserORM) -> None:
        await AvatarORM.filter(user_id=user.id).delete()
        if user.avatar_updated_at is not None:
            user.avatar_updated_at = None
            await user.save()

    @staticmethod
    async def settings(user: UserORM) -> UserSettingsORM:
        settings, _ = await UserSettingsORM.get_or_create(user=user)
        # Older profiles had notifications on by default, without an opt-in.
        if settings.email_opted_in_at is None:
            settings.email_notifications = False
        return settings

    @staticmethod
    async def update_settings(
        user: UserORM, schema: SettingsUpdateSchema
    ) -> UserSettingsORM:
        settings = await ProfileService.settings(user)
        values = schema.model_dump(exclude_unset=True)
        if "email_notifications" in values:
            values["email_opted_in_at"] = datetime.now(UTC) if schema.email_notifications else None
        for field, value in values.items():
            setattr(settings, field, value)
        if values:
            await settings.save(update_fields=[*values, "updated_at", "version"])
        return settings
