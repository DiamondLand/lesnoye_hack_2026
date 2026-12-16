from collections import Counter
from datetime import date

from src.database.travel_models import VisitORM
from src.schema.progress_schema import MarkerSchema
from src.service.catalog_service import COLLECTIONS, catalog

LEVELS = (
    (0, "Новичок"),
    (1, "Путешественник"),
    (5, "Исследователь"),
    (15, "Первооткрыватель"),
    (40, "Эксперт"),
    (len(catalog.codes), "Легенда путешествий"),
)


def _percent(visited: int, total: int) -> float:
    return round(100 * visited / total, 2)


class ProgressService:
    """Пересчитываем прогресс по актуальным записям дневника."""

    def __init__(self, visits: list[dict]):
        self.visits = visits
        self.opened: dict[str, date] = {}
        self.regions = set()
        self.cities = set()
        self.landmarks = set()
        self.custom = set()
        self.activity = Counter()
        for visit in visits:
            day = visit["visited_on"]
            self.activity[day.year] += 1
            self.regions.add(visit["region_code"])
            if visit["city_id"]:
                self.cities.add(visit["city_id"])
            # Первое посещение места открывает также его регион и город.
            for key in ("region_code", "city_id", "place_id"):
                if visit[key]:
                    self.opened.setdefault(visit[key], day)
            identity = visit["place_id"] or (visit["latitude"], visit["longitude"])
            if visit["kind"] == "landmark":
                self.landmarks.add(identity)
            if visit["kind"] == "custom":
                self.custom.add(identity)

    @classmethod
    async def load(cls, user_id: int, until: date | None = None):
        visits = VisitORM.filter(user_id=user_id, is_deleted=False)
        if until:
            visits = visits.filter(visited_on__lte=until)
        rows = await visits.order_by("visited_on", "position", "id").values(
            *MarkerSchema.model_fields
        )
        return cls(rows)

    def map(self) -> dict:
        regions = [
            {
                "region_code": code,
                "name": catalog.places[code].name,
                "district": district,
                "visited": code in self.regions,
                "first_visit": self.opened.get(code),
                "color": "#188569" if code in self.regions else "#D7DBE0",
            }
            for code, district in catalog.districts.items()
        ]
        return {"regions": regions, "timeline": self.visits}

    def statistics(self) -> dict:
        total = len(catalog.codes)
        count = len(self.regions)
        all_districts = Counter(catalog.districts.values())
        visited = Counter(catalog.districts[code] for code in self.regions)
        new_regions = Counter(self.opened[code].year for code in self.regions)
        return {
            "visits": len(self.visits),
            "cities": len(self.cities),
            "regions": count,
            "total_regions": total,
            "country_percent": _percent(count, total),
            "landmarks": len(self.landmarks),
            "custom_places": len(self.custom),
            "districts": [
                {
                    "name": name,
                    "visited": visited[name],
                    "total": size,
                    "percent": _percent(visited[name], size),
                }
                for name, size in sorted(all_districts.items())
            ],
            "years": [
                {"year": year, "visits": amount, "new_regions": new_regions[year]}
                for year, amount in sorted(self.activity.items())
            ],
            "level": next(name for threshold, name in reversed(LEVELS) if threshold <= count),
            "next_level_regions": next(
                (threshold for threshold, _ in LEVELS if threshold > count), None
            ),
        }

    def achievements(self) -> list[dict]:
        districts = {catalog.districts[code] for code in self.regions}
        completed = sum(set(ids).issubset(self.opened) for ids in catalog.collections.values())
        rules = [
            ("first", "Первый шаг", "Добавить первое посещение", len(self.visits), 1),
            ("cities", "Городской ритм", "Посетить 5 городов", len(self.cities), 5),
            ("regions", "Широкий кругозор", "Открыть 10 регионов", len(self.regions), 10),
            ("landmarks", "Искатель", "Отметить 3 достопримечательности", len(self.landmarks), 3),
            (
                "districts",
                "От края до края",
                "Побывать во всех федеральных округах",
                len(districts),
                len(set(catalog.districts.values())),
            ),
            ("collection", "Коллекционер", "Завершить одну коллекцию", completed, 1),
            ("country", "Вся карта", "Открыть все регионы", len(self.regions), len(catalog.codes)),
        ]
        return [
            {
                "key": key,
                "name": name,
                "description": description,
                "current": current,
                "target": target,
                "unlocked": current >= target,
            }
            for key, name, description, current, target in rules
        ]

    def passport(self) -> list[dict]:
        return [
            {"place": catalog.places[place_id], "opened_on": day}
            for place_id, day in self.opened.items()
        ]

    def collections(self) -> list[dict]:
        result = []
        for key, ids in catalog.collections.items():
            visited = [place_id for place_id in ids if place_id in self.opened]
            result.append(
                {
                    "key": key,
                    "name": COLLECTIONS[key],
                    "total": len(ids),
                    "visited": len(visited),
                    "completed": len(visited) == len(ids),
                    "items": [catalog.places[place_id] for place_id in ids],
                    "visited_ids": visited,
                }
            )
        return result
