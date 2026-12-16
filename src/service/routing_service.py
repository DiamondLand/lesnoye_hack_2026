"""Road directions and explicitly unconfirmed air/water travel plans."""

import asyncio
import json
import math
import threading
import time
from collections import OrderedDict
from itertools import pairwise
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from fastapi import HTTPException

from src.core import config
from src.schema.travel_schema import RouteLegSchema, RouteSectionSchema
from src.service.trip_service import TripService

_cache: OrderedDict[str, tuple[float, dict]] = OrderedDict()
_lock = threading.Lock()
_last_request = 0.0
FERRY_CORRIDORS = (
    ((28.289, 59.668), (19.904, 54.642), "Усть-Луга — Балтийск"),
    ((36.716, 45.350), (35.354, 45.352), "Кавказ — Керчь"),
    ((132.075, 43.106), (131.889, 43.115), "Владивосток — Русский"),
)
KERCH_BRIDGE_APPROACHES = ((36.716, 45.350), (35.354, 45.352))


def road_route(source: tuple, target: tuple) -> dict:
    """Bounded cache and rate limit for the public OSRM endpoint (per process)."""
    global _last_request
    coords = f"{source[0]:.6f},{source[1]:.6f};{target[0]:.6f},{target[1]:.6f}"
    url = f"{config.ROUTING_URL}/route/v1/driving/{coords}?steps=true&geometries=geojson&overview=simplified&radiuses=5000;5000"
    with _lock:
        cached = _cache.get(url)
        if cached and time.monotonic() - cached[0] < 3600:
            _cache.move_to_end(url)
            return cached[1]
        time.sleep(max(0, 1.05 - (time.monotonic() - _last_request)))
        _last_request = time.monotonic()
        request = Request(
            url, headers={"User-Agent": "PunktirTravel/1.0", "Accept": "application/json"}
        )
        try:
            response = urlopen(request, timeout=10)
        except HTTPError as exc:
            if exc.code != 400:
                raise
            response = exc
        with response:
            content = response.read(4_000_001)
        if len(content) > 4_000_000:
            raise ValueError("Routing response too large")
        data = json.loads(content)
        if data.get("code") in {"Ok", "NoRoute", "NoSegment"}:
            _cache[url] = (time.monotonic(), data)
            if len(_cache) > 256:
                _cache.popitem(last=False)
        return data


def direct_distance(source: tuple, target: tuple) -> float:
    lon1, lat1, lon2, lat2 = map(math.radians, (*source, *target))
    value = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 12_742_000 * math.asin(math.sqrt(min(1, value)))


def corridor_for(source: tuple, target: tuple):
    choices = []
    for first, second, name in FERRY_CORRIDORS:
        choices.extend(((direct_distance(source, first) + direct_distance(target, second), first, second, name),
                        (direct_distance(source, second) + direct_distance(target, first), second, first, name)))
    score, first, second, name = min(choices, key=lambda item: item[0])
    return (first, second, name) if score <= 1_600_000 else None


def road_section(data: dict) -> RouteSectionSchema | None:
    if data.get("code") != "Ok" or not data.get("routes"):
        return None
    coordinates = []
    for leg in data["routes"][0].get("legs", []):
        for step in leg.get("steps", []):
            coordinates.extend(step.get("geometry", {}).get("coordinates", []))
    return RouteSectionSchema(mode="car", coordinates=coordinates) if coordinates else None


def is_kerch_bridge_segment(points: list) -> bool:
    """The Kerch crossing is a road bridge, not a ferry leg for travellers."""
    for point in points:
        if len(point) < 2:
            continue
        if min(direct_distance((point[0], point[1]), approach) for approach in KERCH_BRIDGE_APPROACHES) < 35_000:
            return True
    return False


class RoutingService:
    @staticmethod
    async def leg(user_id: int, trip_id: int, source_id: int, target_id: int):
        trip = await TripService.route(user_id, trip_id)
        pair = next(
            (
                (a, b)
                for a, b in pairwise(trip["visits"])
                if a["id"] == source_id and b["id"] == target_id
            ),
            None,
        )
        if pair is None:
            raise HTTPException(422, "Остановки изменились. Обновите маршрут")
        source, target = pair
        mode = trip["transport_modes"].get(f"{source_id}:{target_id}", "auto")
        return await RoutingService.calculate(source, target, mode)

    @staticmethod
    async def calculate(source: dict, target: dict, mode: str) -> RouteLegSchema:
        start = (source["longitude"], source["latitude"])
        end = (target["longitude"], target["latitude"])
        result = RouteLegSchema(
            from_visit_id=source["id"],
            to_visit_id=target["id"],
            requested_mode=mode,
            mode=mode if mode in {"plane", "boat"} else "car",
            status="planned",
            message="",
        )
        if mode in {"plane", "boat"}:
            if mode == "boat":
                corridor = corridor_for(start, end)
                if corridor:
                    port_a, port_b, name = corridor
                    try:
                        road_a, road_b = await asyncio.gather(
                            asyncio.to_thread(road_route, start, port_a),
                            asyncio.to_thread(road_route, port_b, end),
                        )
                        first, last = road_section(road_a), road_section(road_b)
                        if first and last:
                            result.sections = [first, RouteSectionSchema(mode="boat", coordinates=[port_a, port_b]), last]
                            result.message = f"Машина → паром {name} → машина. Водный участок показан между портами."
                            result.distance_m = road_a["routes"][0]["distance"] + direct_distance(port_a, port_b) + road_b["routes"][0]["distance"]
                            return result
                    except (URLError, OSError, ValueError, KeyError, IndexError, TypeError):
                        pass
                result.message = "Портовая связка не найдена для этого направления. Выберите машину или другой транспорт."
                result.status = "planned"
                result.distance_m = None
                result.sections = []
                return result
            result.sections = [RouteSectionSchema(mode=mode, coordinates=[start, end])]
            result.message = (
                "План перелёта. Выберите аэропорты и проверьте наличие рейсов; линия на карте условная."
                if mode == "plane"
                else "План водного перехода. Уточните порты, навигацию и рейсы у перевозчика; линия на карте условная."
            )
            result.distance_m = direct_distance(start, end)
            return result
        try:
            data = await asyncio.to_thread(road_route, start, end)
            if data.get("code") == "NoRoute":
                result.mode = "plane"
                result.status = "suggested"
                result.message = "Сквозной автомобильный путь не найден. Предложен перелёт — проверьте аэропорты и рейсы. Можно выбрать водный транспорт."
                result.distance_m = direct_distance(start, end)
                result.sections = [RouteSectionSchema(mode="plane", coordinates=[start, end])]
                return result
            if data.get("code") == "NoSegment":
                result.status = "unavailable"
                result.message = "Рядом с остановкой не найдена дорога. Уточните точку подъезда или выберите другой транспорт."
                return result
            if data.get("code") != "Ok":
                raise ValueError("Routing service did not return a route")
            route = data["routes"][0]
            sections: list[RouteSectionSchema] = []
            for leg in route["legs"]:
                for step in leg["steps"]:
                    points = step["geometry"]["coordinates"]
                    transport = "boat" if step.get("mode") == "ferry" and not is_kerch_bridge_segment(points) else "car"
                    if sections and sections[-1].mode == transport:
                        sections[-1].coordinates.extend(points)
                    else:
                        sections.append(RouteSectionSchema(mode=transport, coordinates=points))
            if not sections:
                raise ValueError("Empty route")
            result.sections = sections
            result.status = "routed"
            result.distance_m = route["distance"]
            result.duration_s = route["duration"]
            result.message = (
                "Машина + паром. Водный участок выделен синим; проверьте расписание и перевозку автомобиля."
                if any(s.mode == "boat" for s in sections)
                else "Путь по дорогам. Время без учёта пробок, остановок и временных ограничений."
            )
        except (URLError, OSError, ValueError, KeyError, IndexError, TypeError):
            result.status = "unavailable"
            result.message = (
                "Не удалось проверить дорогу. Повторите расчёт или выберите другой транспорт."
            )
        return result
