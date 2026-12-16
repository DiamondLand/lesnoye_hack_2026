from fastapi import HTTPException

from src.database.auth_models import UserORM, UserSettingsORM
from src.database.travel_models import VisitORM
from src.service.catalog_service import catalog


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
        # Для обновления карты нужны только уникальные города и регионы обоих участников.
        rows = await (
            VisitORM.filter(user_id__in=[user.id, friend.id], is_deleted=False, planned=False)
            .order_by("user_id")
            .distinct()
            .values_list("user_id", "city_id", "region_code")
        )
        cities_by_user = {user.id: set(), friend.id: set()}
        regions_by_user = {user.id: set(), friend.id: set()}
        for owner_id, city_id, region_code in rows:
            if city_id:
                cities_by_user[owner_id].add(city_id)
            regions_by_user[owner_id].add(catalog.normalize_region_code(region_code))

        def cities(ids):
            return [catalog.places[key] for key in sorted(ids)]

        def side(person):
            ids = cities_by_user[person.id]
            return {
                "user_id": person.id,
                "display_name": person.display_name,
                "city_count": len(ids),
                "cities": cities(ids),
                "visited_region_codes": sorted(regions_by_user[person.id]),
            }

        mine, theirs = cities_by_user[user.id], cities_by_user[friend.id]
        difference = len(mine) - len(theirs)
        return {
            "me": side(user),
            "friend": side(friend),
            "common_cities": cities(mine & theirs),
            "only_me": cities(mine - theirs),
            "only_friend": cities(theirs - mine),
            "winner": "me" if difference > 0 else "friend" if difference < 0 else "tie",
            "difference": abs(difference),
        }
