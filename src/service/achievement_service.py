from datetime import UTC, datetime

from fastapi import HTTPException
from tortoise.exceptions import IntegrityError

from src.database.auth_models import UserAchievementORM
from src.service.progress_service import ACHIEVEMENTS, ProgressService


class AchievementService:
    @staticmethod
    async def sync(user_id: int) -> list[str]:
        """Сохранить новые полученные достижения и вернуть их ключи."""
        progress = await ProgressService.load(user_id)
        unlocked = [item for item in progress.achievements() if item["unlocked"]]
        rows = await UserAchievementORM.filter(user_id=user_id).values("key")
        existing = {row["key"] for row in rows}
        new_keys = []
        for item in unlocked:
            if item["key"] in existing:
                continue
            try:
                await UserAchievementORM.create(
                    user_id=user_id, key=item["key"], unlocked_at=datetime.now(UTC)
                )
                new_keys.append(item["key"])
            except IntegrityError:
                continue
        return new_keys

    @staticmethod
    async def list_for_user(user_id: int) -> list[dict]:
        await AchievementService.sync(user_id)
        progress = await ProgressService.load(user_id)
        items = progress.achievements()
        rows = await UserAchievementORM.filter(user_id=user_id)
        records = {row.key: row for row in rows}
        result = []
        for item in items:
            record = records.get(item["key"])
            if record:
                item["unlocked"] = True
                item["unlocked_at"] = record.unlocked_at
                item["seen"] = record.seen_at is not None
            else:
                item["unlocked"] = False
                item["unlocked_at"] = None
                item["seen"] = False
            result.append(item)
        return result

    @staticmethod
    async def mark_seen(user_id: int, keys: list[str] | None = None) -> None:
        await AchievementService.sync(user_id)
        known = {item["key"] for item in ACHIEVEMENTS}
        query = UserAchievementORM.filter(user_id=user_id, seen_at__isnull=True)
        if keys is not None:
            unknown = sorted(set(keys) - known)
            if unknown:
                raise HTTPException(422, f"Неизвестные достижения: {', '.join(unknown)}")
            query = query.filter(key__in=set(keys))
        await query.update(seen_at=datetime.now(UTC))

    @staticmethod
    async def summary(user_id: int) -> dict:
        items = await AchievementService.list_for_user(user_id)
        return {
            "unlocked": sum(1 for item in items if item["unlocked"]),
            "total": len(items),
            "unseen": sum(
                1 for item in items if item["unlocked"] and not item["seen"]
            ),
        }
