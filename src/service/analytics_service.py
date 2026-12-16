"""Обезличенные агрегаты по существующим записям дневника.

Сервис ничего не хранит и не меняет модель данных: он читает посещения,
поездки и фотографии, считает срезы в памяти и отдаёт CSV-архив.
"""

import csv
import hashlib
import json
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from io import BytesIO, StringIO

from src.core import config
from src.database.auth_models import UserORM
from src.database.travel_models import PhotoORM, VisitORM
from src.service.catalog_service import catalog

SCHEMA_VERSION = "1.0"
UNKNOWN_REGION = "unknown"

DESTINATION_COLUMNS = (
    "region_code",
    "region_name",
    "district",
    "visits",
    "trips",
    "unique_travelers",
    "repeat_travelers",
    "photos",
    "cities",
    "avg_rating",
    "first_visit",
    "last_visit",
    "popularity_score",
)
CITY_COLUMNS = (
    "region_code",
    "region_name",
    "city_id",
    "city_name",
    "visits",
    "trips",
    "unique_travelers",
    "repeat_travelers",
    "photos",
    "avg_rating",
    "first_visit",
    "last_visit",
    "popularity_score",
)
ROUTE_COLUMNS = (
    "home_region_code",
    "home_region_name",
    "destination_region_code",
    "destination_region_name",
    "travelers",
    "visits",
    "trips",
    "photos",
)
SEASONALITY_COLUMNS = (
    "year_month",
    "visits",
    "travelers",
    "trips",
    "photos",
    "regions",
    "cities",
)
SEASONALITY_REGION_COLUMNS = (
    "year_month",
    "region_code",
    "region_name",
    "visits",
    "travelers",
    "trips",
    "photos",
)
SUMMARY_COLUMNS = (
    "period_from",
    "period_to",
    "generated_at",
    "travelers",
    "visits",
    "trips",
    "photos",
    "regions",
    "cities",
    "avg_rating",
    "min_group_size",
)
DICTIONARY_COLUMNS = ("file", "column", "description")

# Веса относительного рейтинга направлений внутри выгрузки.
SCORE_WEIGHTS = (
    ("unique_travelers", 0.40),
    ("visits", 0.25),
    ("photos", 0.15),
    ("trips", 0.10),
    ("avg_rating", 0.10),
)

DATA_DICTIONARY = (
    ("destinations.csv", "region_code", "Код региона"),
    ("destinations.csv", "region_name", "Название региона"),
    ("destinations.csv", "district", "Федеральный округ"),
    ("destinations.csv", "visits", "Количество посещений"),
    ("destinations.csv", "trips", "Уникальные поездки с посещениями"),
    ("destinations.csv", "unique_travelers", "Уникальные путешественники"),
    ("destinations.csv", "repeat_travelers", "Путешественники с 2+ посещениями"),
    ("destinations.csv", "photos", "Фотографии, прикреплённые к посещениям"),
    ("destinations.csv", "cities", "Количество посещённых городов"),
    ("destinations.csv", "avg_rating", "Средняя оценка посещений"),
    ("destinations.csv", "first_visit", "Первое посещение в периоде"),
    ("destinations.csv", "last_visit", "Последнее посещение в периоде"),
    ("destinations.csv", "popularity_score", "Относительный рейтинг 0..1 внутри выгрузки"),
    ("cities.csv", "region_code", "Код региона"),
    ("cities.csv", "region_name", "Название региона"),
    ("cities.csv", "city_id", "Идентификатор города каталога"),
    ("cities.csv", "city_name", "Название города"),
    ("cities.csv", "visits", "Количество посещений"),
    ("cities.csv", "trips", "Уникальные поездки с посещениями"),
    ("cities.csv", "unique_travelers", "Уникальные путешественники"),
    ("cities.csv", "repeat_travelers", "Путешественники с 2+ посещениями"),
    ("cities.csv", "photos", "Фотографии, прикреплённые к посещениям"),
    ("cities.csv", "avg_rating", "Средняя оценка посещений"),
    ("cities.csv", "first_visit", "Первое посещение в периоде"),
    ("cities.csv", "last_visit", "Последнее посещение в периоде"),
    ("cities.csv", "popularity_score", "Относительный рейтинг 0..1 внутри выгрузки"),
    ("routes.csv", "home_region_code", "Домашний регион путешественника"),
    ("routes.csv", "home_region_name", "Название домашнего региона"),
    ("routes.csv", "destination_region_code", "Регион назначения"),
    ("routes.csv", "destination_region_name", "Название региона назначения"),
    ("routes.csv", "travelers", "Уникальные путешественники на маршруте"),
    ("routes.csv", "visits", "Количество посещений на маршруте"),
    ("routes.csv", "trips", "Уникальные поездки на маршруте"),
    ("routes.csv", "photos", "Фотографии на маршруте"),
    ("seasonality.csv", "year_month", "Месяц в формате YYYY-MM"),
    ("seasonality.csv", "visits", "Количество посещений"),
    ("seasonality.csv", "travelers", "Уникальные путешественники"),
    ("seasonality.csv", "trips", "Уникальные поездки"),
    ("seasonality.csv", "photos", "Фотографии"),
    ("seasonality.csv", "regions", "Количество регионов"),
    ("seasonality.csv", "cities", "Количество городов"),
    ("seasonality_regions.csv", "year_month", "Месяц в формате YYYY-MM"),
    ("seasonality_regions.csv", "region_code", "Код региона"),
    ("seasonality_regions.csv", "region_name", "Название региона"),
    ("seasonality_regions.csv", "visits", "Количество посещений"),
    ("seasonality_regions.csv", "travelers", "Уникальные путешественники"),
    ("seasonality_regions.csv", "trips", "Уникальные поездки"),
    ("seasonality_regions.csv", "photos", "Фотографии"),
    ("summary.csv", "period_from", "Начало периода"),
    ("summary.csv", "period_to", "Конец периода"),
    ("summary.csv", "generated_at", "Время формирования выгрузки, UTC"),
    ("summary.csv", "travelers", "Уникальные путешественники за период"),
    ("summary.csv", "visits", "Всего посещений"),
    ("summary.csv", "trips", "Уникальные поездки"),
    ("summary.csv", "photos", "Всего фотографий"),
    ("summary.csv", "regions", "Количество регионов"),
    ("summary.csv", "cities", "Количество городов"),
    ("summary.csv", "avg_rating", "Средняя оценка посещений"),
    ("summary.csv", "min_group_size", "Порог подавления малых групп"),
)


@dataclass
class _Bucket:
    visits: int = 0
    users: set[int] = field(default_factory=set)
    user_visits: Counter[int] = field(default_factory=Counter)
    photos: int = 0
    trips: set[int] = field(default_factory=set)
    regions: set[str] = field(default_factory=set)
    cities: set[str] = field(default_factory=set)
    rating_sum: int = 0
    rating_count: int = 0
    first_visit: date | None = None
    last_visit: date | None = None

    def add(self, visit: dict, photos: int) -> None:
        user_id = visit["user_id"]
        self.visits += 1
        self.users.add(user_id)
        self.user_visits[user_id] += 1
        self.photos += photos
        if visit["trip_id"] is not None:
            self.trips.add(visit["trip_id"])
        self.regions.add(visit["region_code"])
        if visit["city_id"]:
            self.cities.add(visit["city_id"])
        if visit["rating"] is not None:
            self.rating_sum += visit["rating"]
            self.rating_count += 1
        day = visit["visited_on"]
        if self.first_visit is None or day < self.first_visit:
            self.first_visit = day
        if self.last_visit is None or day > self.last_visit:
            self.last_visit = day

    @property
    def unique_travelers(self) -> int:
        return len(self.users)

    @property
    def repeat_travelers(self) -> int:
        return sum(1 for count in self.user_visits.values() if count >= 2)

    @property
    def avg_rating(self) -> float | None:
        if not self.rating_count:
            return None
        return round(self.rating_sum / self.rating_count, 2)

    def base_row(self) -> dict:
        return {
            "visits": self.visits,
            "trips": len(self.trips),
            "unique_travelers": self.unique_travelers,
            "repeat_travelers": self.repeat_travelers,
            "photos": self.photos,
            "avg_rating": self.avg_rating,
            "first_visit": self.first_visit.isoformat() if self.first_visit else "",
            "last_visit": self.last_visit.isoformat() if self.last_visit else "",
        }


def _region_name(code: str) -> str:
    place = catalog.places.get(code)
    return place.name if place else code


def _city_name(city_id: str) -> str:
    place = catalog.places.get(city_id)
    return place.name if place else city_id


def _with_scores(rows: list[dict]) -> list[dict]:
    if not rows:
        return rows
    ranges = {}
    for metric, _ in SCORE_WEIGHTS:
        values = [float(row[metric] or 0) for row in rows]
        ranges[metric] = (min(values), max(values))
    for row in rows:
        score = 0.0
        for metric, weight in SCORE_WEIGHTS:
            low, high = ranges[metric]
            value = float(row[metric] or 0)
            if high > low:
                normalized = (value - low) / (high - low)
            else:
                normalized = 1.0 if high > 0 else 0.0
            score += weight * normalized
        row["popularity_score"] = round(score, 4)
    return rows


def _csv_bytes(columns: tuple[str, ...], rows: list[dict]) -> bytes:
    buffer = StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    # BOM нужен, чтобы Excel корректно открывал кириллицу.
    return ("\ufeff" + buffer.getvalue()).encode("utf-8")


def _period(date_from: date | None, date_to: date | None) -> dict:
    return {
        "from": date_from.isoformat() if date_from else None,
        "to": date_to.isoformat() if date_to else None,
    }


class AnalyticsService:
    """Агрегаты для банка: популярность, маршруты и сезонность."""

    @staticmethod
    async def _dataset(date_from: date | None, date_to: date | None) -> dict:
        query = VisitORM.filter(is_deleted=False, planned=False)
        if date_from:
            query = query.filter(visited_on__gte=date_from)
        if date_to:
            query = query.filter(visited_on__lte=date_to)
        visits = await query.values(
            "id",
            "user_id",
            "region_code",
            "city_id",
            "visited_on",
            "rating",
            "trip_id",
        )

        user_ids = {visit["user_id"] for visit in visits}
        users: dict[int, str | None] = {}
        if user_ids:
            rows = await UserORM.filter(id__in=user_ids, is_deleted=False).values(
                "id", "home_region_code"
            )
            users = {row["id"]: row["home_region_code"] for row in rows}
        visits = [visit for visit in visits if visit["user_id"] in users]

        visit_ids = [visit["id"] for visit in visits]
        photo_counts: Counter[int] = Counter()
        if visit_ids:
            rows = await PhotoORM.filter(visit_id__in=visit_ids).values("visit_id")
            photo_counts.update(row["visit_id"] for row in rows if row["visit_id"] is not None)

        regions: dict[str, _Bucket] = defaultdict(_Bucket)
        cities: dict[tuple[str, str], _Bucket] = defaultdict(_Bucket)
        routes: dict[tuple[str, str], _Bucket] = defaultdict(_Bucket)
        months: dict[str, _Bucket] = defaultdict(_Bucket)
        region_months: dict[tuple[str, str], _Bucket] = defaultdict(_Bucket)
        total = _Bucket()

        for visit in visits:
            user_id = visit["user_id"]
            home = users[user_id] or UNKNOWN_REGION
            region_code = visit["region_code"]
            city_id = visit["city_id"]
            month = visit["visited_on"].strftime("%Y-%m")
            photos = photo_counts.get(visit["id"], 0)

            regions[region_code].add(visit, photos)
            if city_id:
                cities[(region_code, city_id)].add(visit, photos)
            routes[(home, region_code)].add(visit, photos)
            months[month].add(visit, photos)
            region_months[(month, region_code)].add(visit, photos)
            total.add(visit, photos)

        min_group = max(1, int(config.ANALYTICS_MIN_GROUP_SIZE))
        suppressed = {
            "destinations": 0,
            "cities": 0,
            "routes": 0,
            "seasonality": 0,
            "seasonality_regions": 0,
        }

        destinations = []
        for region_code, bucket in regions.items():
            if bucket.unique_travelers < min_group:
                suppressed["destinations"] += 1
                continue
            destinations.append(
                {
                    "region_code": region_code,
                    "region_name": _region_name(region_code),
                    "district": catalog.districts.get(region_code, ""),
                    "cities": len(bucket.cities),
                    **bucket.base_row(),
                }
            )
        _with_scores(destinations)
        destinations.sort(key=lambda row: (-row["popularity_score"], row["region_code"]))

        city_rows = []
        for (region_code, city_id), bucket in cities.items():
            if bucket.unique_travelers < min_group:
                suppressed["cities"] += 1
                continue
            city_rows.append(
                {
                    "region_code": region_code,
                    "region_name": _region_name(region_code),
                    "city_id": city_id,
                    "city_name": _city_name(city_id),
                    **bucket.base_row(),
                }
            )
        _with_scores(city_rows)
        city_rows.sort(key=lambda row: (-row["popularity_score"], row["city_id"]))

        route_rows = []
        for (home_code, region_code), bucket in routes.items():
            if bucket.unique_travelers < min_group:
                suppressed["routes"] += 1
                continue
            route_rows.append(
                {
                    "home_region_code": home_code,
                    "home_region_name": (
                        "Не указан" if home_code == UNKNOWN_REGION else _region_name(home_code)
                    ),
                    "destination_region_code": region_code,
                    "destination_region_name": _region_name(region_code),
                    "travelers": bucket.unique_travelers,
                    "visits": bucket.visits,
                    "trips": len(bucket.trips),
                    "photos": bucket.photos,
                }
            )
        route_rows.sort(
            key=lambda row: (
                -row["travelers"],
                -row["visits"],
                row["home_region_code"],
                row["destination_region_code"],
            )
        )

        seasonality = []
        for month, bucket in sorted(months.items()):
            if bucket.unique_travelers < min_group:
                suppressed["seasonality"] += 1
                continue
            seasonality.append(
                {
                    "year_month": month,
                    "visits": bucket.visits,
                    "travelers": bucket.unique_travelers,
                    "trips": len(bucket.trips),
                    "photos": bucket.photos,
                    "regions": len(bucket.regions),
                    "cities": len(bucket.cities),
                }
            )

        seasonality_regions = []
        for (month, region_code), bucket in sorted(region_months.items()):
            if bucket.unique_travelers < min_group:
                suppressed["seasonality_regions"] += 1
                continue
            seasonality_regions.append(
                {
                    "year_month": month,
                    "region_code": region_code,
                    "region_name": _region_name(region_code),
                    "visits": bucket.visits,
                    "travelers": bucket.unique_travelers,
                    "trips": len(bucket.trips),
                    "photos": bucket.photos,
                }
            )

        generated_at = datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        summary = {
            "period_from": date_from.isoformat() if date_from else "",
            "period_to": date_to.isoformat() if date_to else "",
            "generated_at": generated_at,
            "travelers": total.unique_travelers,
            "visits": total.visits,
            "trips": len(total.trips),
            "photos": total.photos,
            "regions": len(total.regions),
            "cities": len(total.cities),
            "avg_rating": total.avg_rating if total.avg_rating is not None else "",
            "min_group_size": min_group,
        }
        return {
            "period": _period(date_from, date_to),
            "generated_at": generated_at,
            "min_group_size": min_group,
            "summary": summary,
            "destinations": destinations,
            "cities": city_rows,
            "routes": route_rows,
            "seasonality": seasonality,
            "seasonality_regions": seasonality_regions,
            "suppressed": suppressed,
        }

    @staticmethod
    async def summary(date_from: date | None = None, date_to: date | None = None) -> dict:
        dataset = await AnalyticsService._dataset(date_from, date_to)
        return {
            "schema_version": SCHEMA_VERSION,
            "period": dataset["period"],
            "generated_at": dataset["generated_at"],
            "min_group_size": dataset["min_group_size"],
            "summary": dataset["summary"],
            "suppressed": dataset["suppressed"],
            "destinations": dataset["destinations"][:20],
            "cities": dataset["cities"][:20],
            "routes": dataset["routes"][:20],
            "seasonality": dataset["seasonality"][-24:],
        }

    @staticmethod
    async def export(
        date_from: date | None = None, date_to: date | None = None
    ) -> tuple[bytes, str]:
        dataset = await AnalyticsService._dataset(date_from, date_to)
        files: dict[str, bytes] = {}
        manifest_files = []

        def add_csv(name: str, columns: tuple[str, ...], rows: list[dict]) -> None:
            content = _csv_bytes(columns, rows)
            files[name] = content
            manifest_files.append(
                {
                    "name": name,
                    "rows": len(rows),
                    "bytes": len(content),
                    "sha256": hashlib.sha256(content).hexdigest(),
                }
            )

        add_csv("destinations.csv", DESTINATION_COLUMNS, dataset["destinations"])
        add_csv("cities.csv", CITY_COLUMNS, dataset["cities"])
        add_csv("routes.csv", ROUTE_COLUMNS, dataset["routes"])
        add_csv("seasonality.csv", SEASONALITY_COLUMNS, dataset["seasonality"])
        add_csv(
            "seasonality_regions.csv",
            SEASONALITY_REGION_COLUMNS,
            dataset["seasonality_regions"],
        )
        add_csv("summary.csv", SUMMARY_COLUMNS, [dataset["summary"]])
        dictionary = [
            {"file": file, "column": column, "description": description}
            for file, column, description in DATA_DICTIONARY
        ]
        add_csv("data_dictionary.csv", DICTIONARY_COLUMNS, dictionary)

        manifest = {
            "schema_version": SCHEMA_VERSION,
            "generated_at": dataset["generated_at"],
            "period": dataset["period"],
            "files": manifest_files,
            "privacy": {
                "aggregates_only": True,
                "no_pii": True,
                "min_group_size": dataset["min_group_size"],
                "suppressed_rows": dataset["suppressed"],
                "notes": (
                    "Только агрегаты. Email, имена, идентификаторы пользователей, "
                    "координаты и тексты воспоминаний не выгружаются."
                ),
            },
            "definitions": {
                "travelers": "Уникальные пользователи с посещением в периоде",
                "repeat_travelers": "Пользователи с двумя и более посещениями направления",
                "trips": "Уникальные поездки, к которым привязаны посещения",
                "photos": "Фотографии, прикреплённые к посещениям",
                "popularity_score": (
                    "Относительный рейтинг 0..1 внутри выгрузки: "
                    "0.40 путешественники + 0.25 посещения + 0.15 фото + "
                    "0.10 поездки + 0.10 средний рейтинг (min-max)"
                ),
                "min_group_size": (
                    "Минимальное число уникальных путешественников в строке; "
                    "строки меньше порога подавлены"
                ),
            },
        }

        buffer = BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, content in files.items():
                archive.writestr(name, content)
            archive.writestr(
                "manifest.json",
                json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"),
            )
        start = date_from.isoformat() if date_from else "start"
        end = date_to.isoformat() if date_to else "latest"
        return buffer.getvalue(), f"punktir-analytics-{start}_{end}.zip"
