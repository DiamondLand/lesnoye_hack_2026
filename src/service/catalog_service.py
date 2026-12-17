import csv
import json
import math
from pathlib import Path

from fastapi import HTTPException
from shapely import Point, STRtree
from shapely.geometry import shape

from src.schema.travel_schema import LocationSchema, PlaceSchema, SuggestionSchema

DATA = Path(__file__).resolve().parents[1] / "data"
REGION_FILE = DATA / "regions.geojson"
REGION_MAP_FILE = DATA / "regions-map.json"
COLLECTION_DEFINITIONS = json.loads((DATA / "collections.json").read_text(encoding="utf-8"))
COLLECTIONS = {item["key"]: item["name"] for item in COLLECTION_DEFINITIONS}


def _distance(place: PlaceSchema, latitude: float, longitude: float) -> float:
    """Расстояние по поверхности Земли в километрах."""
    lat = math.radians(latitude)
    other = math.radians(place.latitude)
    delta = math.radians(longitude - place.longitude)
    value = (
        math.sin((lat - other) / 2) ** 2
        + math.cos(lat) * math.cos(other) * math.sin(delta / 2) ** 2
    )
    return 12742 * math.asin(math.sqrt(min(value, 1)))


def _normalize(value: str) -> str:
    return value.casefold().replace("ё", "е")


class CatalogService:
    """Общий справочник для поиска, статистики и определения места по EXIF."""

    def __init__(self) -> None:
        # Старые записи до обновления справочника могли хранить украинские коды
        # Крыма и Севастополя. Они остаются читаемыми после смены кодов карты.
        self.region_aliases = {"UA-43": "RU-CR", "UA-40": "RU-SV"}
        self.places: dict[str, PlaceSchema] = {}
        self.districts: dict[str, str] = {}
        self.collections = {
            item["key"]: list(item["items"]) for item in COLLECTION_DEFINITIONS
        }
        geometries = []
        for feature in json.loads(REGION_FILE.read_text(encoding="utf-8"))["features"]:
            code = feature["id"]
            properties = feature["properties"]
            polygon = shape(feature["geometry"])
            geometries.append(polygon)
            center = polygon.representative_point()
            self.districts[code] = properties["district"]
            self.places[code] = PlaceSchema(
                place_id=code,
                kind="region",
                region_code=code,
                name=properties["name"].replace(" — Югра", " (Югра)"),
                latitude=center.y,
                longitude=center.x,
            )
        self.index = STRtree(geometries)
        self.codes = list(self.districts)
        self.local = {code: [] for code in self.codes}
        self.city_regions: set[str] = set()

        with (DATA / "cities.csv").open(encoding="utf-8") as file:
            for row in csv.DictReader(file):
                city_id = f"city:{row['id']}"
                city = PlaceSchema(
                    place_id=city_id,
                    kind="city",
                    city_id=city_id,
                    name=row["name"],
                    region_code=row["region"],
                    latitude=row["latitude"],
                    longitude=row["longitude"],
                )
                self.places[city_id] = city
                self.local[city.region_code].append(city)
                if _normalize(city.name) == _normalize(self.places[city.region_code].name):
                    self.city_regions.add(city.region_code)

        with (DATA / "landmarks.csv").open(encoding="utf-8") as file:
            for row in csv.DictReader(file):
                place_id = f"landmark:{row['id']}"
                place = PlaceSchema(
                    place_id=place_id,
                    kind="landmark",
                    name=row["name"],
                    region_code=row["region"],
                    city_id=f"city:{row['city']}" if row["city"] else None,
                    latitude=row["latitude"],
                    longitude=row["longitude"],
                )
                self.places[place_id] = place
                self.local[place.region_code].append(place)

    def normalize_region_code(self, code: str) -> str:
        return self.region_aliases.get(code, code)

    def search(
        self, query: str, kind: str | None, region: str | None, offset: int, limit: int
    ) -> list[PlaceSchema]:
        term = _normalize(query.strip())
        places = [
            place
            for place in self.places.values()
            if (not kind or place.kind == kind)
            and (not region or place.region_code == region)
            # В общем поиске отметка города открывает и одноимённый регион.
            and not (term and not kind and place.kind == "region" and place.region_code in self.city_regions)
            and term in _normalize(place.name)
        ]
        places.sort(key=lambda place: (_normalize(place.name) != term, place.name))
        return places[offset : offset + limit]

    def region_at(self, latitude: float, longitude: float) -> str | None:
        # Геометрия GeoJSON хранит долготу перед широтой.
        found = self.index.query(Point(longitude, latitude), predicate="intersects")
        if len(found):
            return self.codes[found[0]]
        return None

    def suggest(self, latitude: float, longitude: float) -> SuggestionSchema:
        code = self.region_at(latitude, longitude)
        if not code:
            # Упрощённая береговая линия может не захватывать узкие косы и острова.
            for place in self.places.values():
                if place.kind == "landmark" and _distance(place, latitude, longitude) <= 0.6:
                    code = place.region_code
                    break
        result = SuggestionSchema(region=self.places.get(code), city=None, landmark=None)
        if code:
            for place in sorted(self.local[code], key=lambda p: _distance(p, latitude, longitude)):
                distance = _distance(place, latitude, longitude)
                if place.kind == "landmark" and not result.landmark and distance <= 0.6:
                    result.landmark = place
                if place.kind == "city" and not result.city and distance <= 12:
                    result.city = place
        return result

    def resolve(self, location: LocationSchema) -> PlaceSchema:
        """Для каталога все связи определяются на сервере."""
        if location.place_id:
            place_id = self.normalize_region_code(location.place_id)
            if place_id not in self.places:
                raise HTTPException(422, "Место не найдено в каталоге")
            return self.places[place_id]

        point = location.point
        region = self.region_at(point.latitude, point.longitude)
        if not region:
            raise HTTPException(422, "Координаты за пределами карты")
        if point.region_code and point.region_code != region:
            raise HTTPException(422, "Точка вне выбранного региона")
        if point.city_id:
            city = self.places.get(point.city_id)
            if (
                not city
                or city.kind != "city"
                or city.region_code != region
                or _distance(city, point.latitude, point.longitude) > 40
            ):
                raise HTTPException(422, "Проверьте город для этой точки")
        return PlaceSchema(
            place_id=None, **point.model_dump(exclude={"region_code"}), region_code=region
        )


catalog = CatalogService()
