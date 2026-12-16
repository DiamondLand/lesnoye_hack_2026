from fastapi import HTTPException

from src.database.auth_models import UserORM, UserSettingsORM
from src.service.catalog_service import catalog
from src.service.progress_service import ProgressService


class ComparisonService:
    @staticmethod
    async def compare(user: UserORM, friend_id: int) -> dict:
        if user.id == friend_id:
            raise HTTPException(422, "Выберите другого путешественника")
        friend = await UserORM.filter(id=friend_id, is_deleted=False).first()
        if not friend or await UserSettingsORM.filter(
            user_id=friend_id, private_profile=True
        ).exists():
            raise HTTPException(404, "Карта путешественника недоступна")
        mine = await ProgressService.load(user.id)
        theirs = await ProgressService.load(friend.id)
        return ComparisonService.build(user, friend, mine, theirs)

    @staticmethod
    def build(user, friend, mine, theirs) -> dict:
        def cities(ids):
            return [catalog.places[key] for key in sorted(ids)]

        def side(person, progress):
            return {
                "user_id": person.id,
                "display_name": person.display_name,
                "city_count": len(progress.cities),
                "cities": cities(progress.cities),
                "visited_region_codes": sorted(progress.regions),
            }

        difference = len(mine.cities) - len(theirs.cities)
        return {
            "me": side(user, mine),
            "friend": side(friend, theirs),
            "common_cities": cities(mine.cities & theirs.cities),
            "only_me": cities(mine.cities - theirs.cities),
            "only_friend": cities(theirs.cities - mine.cities),
            "winner": "me" if difference > 0 else "friend" if difference < 0 else "tie",
            "difference": abs(difference),
        }
