import unittest
from unittest.mock import patch
from urllib.error import URLError

from src.service.routing_service import RoutingService


class RoutingTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.source = {"id": 1, "longitude": 37.62, "latitude": 55.75}
        self.target = {"id": 2, "longitude": 30.32, "latitude": 59.94}

    async def test_no_road_suggests_unconfirmed_flight(self):
        for mode in ("auto", "car"):
            with patch("src.service.routing_service.road_route", return_value={"code": "NoRoute"}):
                result = await RoutingService.calculate(self.source, self.target, mode)
            self.assertEqual((result.mode, result.status), ("plane", "suggested"))
            self.assertIsNone(result.duration_s)

    async def test_outage_and_missing_access_do_not_invent_flight(self):
        with patch("src.service.routing_service.road_route", side_effect=URLError("offline")):
            result = await RoutingService.calculate(self.source, self.target, "auto")
        self.assertEqual((result.mode, result.status, result.sections), ("car", "unavailable", []))
        with patch("src.service.routing_service.road_route", return_value={"code": "NoSegment"}):
            result = await RoutingService.calculate(self.source, self.target, "auto")
        self.assertEqual(result.status, "unavailable")

    async def test_ferry_is_separate_from_driving(self):
        data = {
            "code": "Ok",
            "routes": [
                {
                    "distance": 1000,
                    "duration": 300,
                    "legs": [
                        {
                            "steps": [
                                {
                                    "mode": "driving",
                                    "geometry": {"coordinates": [[37.62, 55.75], [37.63, 55.76]]},
                                },
                                {
                                    "mode": "ferry",
                                    "geometry": {"coordinates": [[37.63, 55.76], [37.64, 55.77]]},
                                },
                                {
                                    "mode": "driving",
                                    "geometry": {"coordinates": [[37.64, 55.77], [37.65, 55.78]]},
                                },
                            ]
                        }
                    ],
                }
            ],
        }
        with patch("src.service.routing_service.road_route", return_value=data):
            result = await RoutingService.calculate(self.source, self.target, "car")
        self.assertEqual([s.mode for s in result.sections], ["car", "boat", "car"])
        self.assertEqual((result.distance_m, result.duration_s), (1000, 300))

    async def test_kerch_bridge_is_car_route(self):
        data = {
            "code": "Ok",
            "routes": [{"distance": 1000, "duration": 300, "legs": [{"steps": [
                {"mode": "driving", "geometry": {"coordinates": [[38.0, 45.0], [36.72, 45.35]]}},
                {"mode": "ferry", "geometry": {"coordinates": [[36.72, 45.35], [35.35, 45.35]]}},
                {"mode": "driving", "geometry": {"coordinates": [[35.35, 45.35], [34.0, 45.0]]}},
            ]}]}],
        }
        with patch("src.service.routing_service.road_route", return_value=data):
            result = await RoutingService.calculate(self.source, self.target, "car")
        self.assertEqual([s.mode for s in result.sections], ["car"])

    async def test_air_and_water_are_plans_without_fake_schedule(self):
        with patch("src.service.routing_service.road_route") as road:
            plane = await RoutingService.calculate(self.source, self.target, "plane")
            self.assertEqual((plane.mode, plane.status), ("plane", "planned"))
            self.assertIsNone(plane.duration_s)
            boat = await RoutingService.calculate(self.source, self.target, "boat")
            self.assertEqual((boat.mode, boat.status), ("boat", "planned"))
            self.assertEqual(boat.sections, [])
            self.assertEqual(road.call_count, 2)
