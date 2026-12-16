"""Сквозные проверки на отдельной SQLite с настоящими миграциями."""

import hashlib
import hmac
import inspect
import json
import tempfile
import time
import unittest
from datetime import timedelta
from email import policy
from email.parser import BytesParser
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from PIL import Image, TiffImagePlugin

from src.cli import app
from src.core import config, lifespan
from src.core.security import create_access_token, hash_password, verify_password
from src.service.telegram_service import TELEGRAM_ISSUER, TELEGRAM_KEYS
from src.utils import confirmation

API = "/api/v1"
BOT = "123456:local-test-key"


def telegram_data(user_id: int, age: int = 0) -> dict:
    values = {
        "auth_date": str(int(time.time()) - age),
        "user": json.dumps({"id": user_id, "first_name": "Иван"}),
    }
    data = "\n".join(f"{key}={value}" for key, value in sorted(values.items()))
    key = hmac.new(b"WebAppData", BOT.encode(), hashlib.sha256).digest()
    values["hash"] = hmac.new(key, data.encode(), hashlib.sha256).hexdigest()
    return {"init_data": urlencode(values)}


def picture(gps: bool = True) -> bytes:
    file = BytesIO()
    exif = Image.Exif()
    if gps:
        number = TiffImagePlugin.IFDRational
        exif[0x8769] = {36867: "2023:05:07 18:31:00"}
        exif[0x8825] = {
            1: "N",
            2: (number(55), number(45), number(14)),
            3: "E",
            4: (number(37), number(37), number(15)),
        }
    Image.new("RGB", (40, 30)).save(file, format="JPEG", exif=exif)
    return file.getvalue()


class TravelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        database = "sqlite://:memory:"
        for target in (
            patch.dict(config.TORTOISE_ORM["connections"], default=database),
            patch.object(lifespan, "DATABASE_URL", database),
            patch.object(lifespan, "MODE", "DEV"),
            patch.object(config, "TELEGRAM_BOT_TOKEN", BOT),
            patch.object(config, "TELEGRAM_CLIENT_ID", "123456"),
        ):
            cls.enterClassContext(target)
        cls.client = cls.enterClassContext(TestClient(app))

    def setUp(self):
        source = inspect.getsource(confirmation.send_confirmation_code)
        namespace = vars(confirmation).copy()
        exec(source.replace("    return code", "    # return code"), namespace)  # noqa: S102
        self.enterContext(
            patch("src.api.v1.auth.send_confirmation_code", namespace["send_confirmation_code"])
        )
        self.mail = self.enterContext(patch("src.utils.confirmation.MailService.send_code"))
        self.client.headers.pop("Authorization", None)

    def call(self, method, path, expected=200, **kwargs):
        response = self.client.request(method, API + path, **kwargs)
        self.assertEqual(response.status_code, expected, f"{method} {path}: {response.status_code}")
        if expected != 204:
            return response.json()

    def code(self, email, purpose="register"):
        self.mail.reset_mock()
        self.call("POST", "/auth/code", json={"email": email, "purpose": purpose})
        self.mail.assert_called_once()
        return self.mail.call_args.args[-1]

    def use(self, session):
        self.client.headers["Authorization"] = "Bearer " + session["access_token"]

    def register(self, name):
        email = f"{name}@example.org"
        body = {
            "password": "Test-pass-25",
            "email": email,
            "code": self.code(email),
        }
        session = self.call("POST", "/auth/register", 201, json=body)
        self.use(session)
        return session

    def test_password_reset_and_logout(self):
        session = self.register("password_user")
        email = session["user"]["email"]
        self.assertNotIn("password_hash", self.call("GET", "/auth/me"))
        code = self.code(email, "password")
        data = {"email": email, "new_password": "New-password-25", "code": code}
        self.call(
            "POST", "/auth/password", 400, json={**data, "code": f"{(int(code) + 1) % 1000000:06}"}
        )
        changed = self.call("POST", "/auth/password", json=data)
        self.call("GET", "/auth/me", 401)

        self.call("POST", "/auth/password", 400, json=data)
        self.call(
            "POST",
            "/auth/login",
            401,
            json={"email": "password_user@example.org", "password": "Test-pass-25"},
        )
        login = self.call(
            "POST",
            "/auth/login",
            json={"email": "Password_USER@example.org", "password": data["new_password"]},
        )
        self.assertEqual(login["user"]["id"], changed["user"]["id"])
        self.use(login)
        self.call("POST", "/auth/logout", 204)
        self.call("GET", "/auth/me", 401)

    def test_jwt_signature_expiry_and_logout_all(self):
        session = self.register("jwt_user")
        payload = jwt.decode(session["access_token"], options={"verify_signature": False})
        self.assertEqual(payload["sub"], str(session["user"]["id"]))
        expired = create_access_token(payload, expires_delta=timedelta(seconds=-1))
        self.use({"access_token": expired})
        self.call("GET", "/auth/me", 401)
        forged = jwt.encode(payload, "x" * 64, algorithm="HS256")
        self.use({"access_token": forged})
        self.call("GET", "/auth/me", 401)
        self.use(session)
        self.call("POST", "/auth/logout", 204)
        self.call("GET", "/auth/me", 401)

    def test_return_confirmation_code(self):
        # Проверяем именно вариант с раскомментированной строкой, без изменения файла.
        source = inspect.getsource(confirmation.send_confirmation_code)
        namespace = vars(confirmation).copy()
        exec(source.replace("# return code", "return code"), namespace)  # noqa: S102
        with patch("src.api.v1.auth.send_confirmation_code", namespace["send_confirmation_code"]):
            code = self.call(
                "POST", "/auth/code", json={"email": "direct@example.org", "purpose": "register"}
            )
        self.assertRegex(code, r"^[0-9]{6}$")
        self.mail.assert_not_called()
        self.call(
            "POST",
            "/auth/register",
            201,
            json={
                "email": "direct@example.org",
                "code": code,
                "password": "Test-pass-25",
            },
        )

    def test_hashlib_passwords(self):
        first = hash_password("Test-pass-25")
        second = hash_password("Test-pass-25")
        self.assertNotEqual(first, second)
        self.assertTrue(verify_password("Test-pass-25", first))
        self.assertFalse(verify_password("wrong", first))
        self.assertFalse(verify_password("Test-pass-25", None))

    def test_code_purpose_and_attempt_limit(self):
        email = "attempts@example.org"
        code = self.code(email)
        self.call(
            "POST",
            "/auth/password",
            400,
            json={"email": email, "new_password": "Example!23", "code": code},
        )
        body = {"email": email, "password": "Test-pass-25", "code": code}
        for _ in range(5):
            wrong = f"{(int(code) + 1) % 1000000:06}"
            self.call("POST", "/auth/register", 400, json={**body, "code": wrong})
        self.call("POST", "/auth/register", 400, json=body)

    def test_link_mini_app_and_browser(self):
        session = self.register("link_user")
        valid = telegram_data(1001)
        self.call("POST", "/auth/telegram", 404, json=valid)
        self.call("POST", "/auth/telegram/link", 401, json=telegram_data(1001, 900))
        self.call("POST", "/auth/telegram/link", 401, json={"init_data": valid["init_data"] + "0"})
        self.call("POST", "/auth/telegram/link", json=valid)
        self.call("POST", "/auth/telegram/link", 409, json=telegram_data(1002))
        login = self.call("POST", "/auth/telegram", json=valid)
        self.assertEqual(login["user"]["id"], session["user"]["id"])
        self.register("second_user")
        self.call("POST", "/auth/telegram/link", 409, json=valid)

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        now = int(time.time())
        claims = {
            "iss": TELEGRAM_ISSUER,
            "aud": "123456",
            "iat": now,
            "exp": now + 300,
            "id": 1001,
            "sub": "1234",
        }
        with patch.object(TELEGRAM_KEYS, "get_signing_key_from_jwt") as lookup:
            lookup.return_value.key = key.public_key()
            token = jwt.encode(claims, key, algorithm="RS256")
            browser = self.call("POST", "/auth/telegram", json={"id_token": token})
            self.assertEqual(login["user"], browser["user"])
            token = jwt.encode({**claims, "aud": "different"}, key, algorithm="RS256")
            self.call("POST", "/auth/telegram", 401, json={"id_token": token})

    def test_telegram_registration_and_first_password(self):
        email = "telegram@example.org"
        body = {"email": email, "telegram": telegram_data(2002), "code": self.code(email)}
        new = self.call("POST", "/auth/register", 201, json=body)
        self.assertEqual(new["user"]["email"], email)
        data = {
            "email": email,
            "code": self.code(email, "password"),
            "new_password": "Example1234",
        }
        self.call("POST", "/auth/password", json=data)
        login = self.call(
            "POST", "/auth/login", json={"email": "telegram@example.org", "password": "Example1234"}
        )
        self.assertEqual(new["user"]["id"], login["user"]["id"])

    def test_exif_and_access_control(self):
        self.call("GET", "/visits", 401)
        owner = self.register("photo_owner")
        self.call("POST", "/photos", 422, files={"file": ("fake.jpg", b"bad")})
        photo = self.call("POST", "/photos", 201, files={"file": ("image.jpg", picture())})
        self.assertEqual(photo["taken_at"], "2023-05-07T18:31:00")
        suggestion = photo["suggestion"]["landmark"]
        self.assertEqual(suggestion["place_id"], "landmark:red-square")
        self.assertEqual(self.call("GET", "/stats")["visits"], 0)
        trip = self.call("POST", "/trips", 201, json={"title": "Москва"})
        body = {
            "location": {"place_id": suggestion["place_id"]},
            "trip_id": trip["id"],
            "visited_on": photo["taken_at"][:10],
            "photo_ids": [photo["id"]],
            "memory": "Солнечно",
            "emotions": ["Радость"],
            "rating": 5,
        }
        visit = self.call("POST", "/visits", 201, json=body)
        photo_url = f"/photos/{photo['id']}"
        visit_url = f"/visits/{visit['id']}"
        trip_url = f"/trips/{trip['id']}"
        content = self.client.get(API + photo_url)
        self.assertFalse(Image.open(BytesIO(content.content)).getexif())
        self.call("POST", "/visits", 409, json=body)
        self.assertEqual(self.call("GET", "/stats")["visits"], 1)
        self.register("other_traveler")
        for path in (photo_url, visit_url, trip_url):
            self.call("GET", path, 404)
            self.call("DELETE", path, 404)
        self.call("POST", "/visits", 404, json={**body, "trip_id": None})
        self.call("POST", "/visits", 404, json={**body, "photo_ids": []})
        self.assertEqual(self.call("GET", "/map")["timeline"], [])
        self.use(owner)
        self.call("DELETE", trip_url, 204)
        self.assertIsNone(self.call("GET", visit_url)["trip_id"])
        self.call("DELETE", visit_url, 204)
        self.assertEqual(self.call("GET", "/photos?drafts=true")[0]["id"], photo["id"])
        self.call("DELETE", photo_url, 204)
        self.call("GET", photo_url, 404)

    def test_confirm_photo_and_correct_missing_metadata(self):
        self.register("photo_import")
        photo = self.call("POST", "/photos", 201, files={"file": ("image.jpg", picture())})
        path = f"/photos/{photo['id']}/import"
        visit = self.call("POST", path, 201, json={})
        self.assertEqual(visit["visited_on"], "2023-05-07")
        self.assertEqual(visit["place_id"], "landmark:red-square")
        self.assertEqual(visit["photo_ids"], [photo["id"]])
        self.call("POST", path, 409, json={})
        plain = self.call("POST", "/photos", 201, files={"file": ("no-exif.jpg", picture(False))})
        path = f"/photos/{plain['id']}/import"
        self.call("POST", path, 422, json={})
        corrected = self.call(
            "POST", path, 201, json={"visited_on": "2025-01-02", "location": {"place_id": "RU-TA"}}
        )
        self.assertEqual(corrected["region_code"], "RU-TA")

    def test_map_history_and_progress(self):
        self.register("map_user")
        shapes = self.call("GET", "/regions.geojson")
        empty = self.call("GET", "/map")
        self.assertFalse(any(region["visited"] for region in empty["regions"]))
        self.assertEqual(
            {r["region_code"] for r in empty["regions"]}, {f["id"] for f in shapes["features"]}
        )
        trip = self.call("POST", "/trips", 201, json={"title": "Золотое кольцо"})
        city = self.call("GET", "/places", params={"q": "Суздаль", "kind": "city"})[0]
        body = {
            "location": {"place_id": city["place_id"]},
            "visited_on": "2025-01-01",
            "trip_id": trip["id"],
        }
        repeated = self.call("POST", "/visits", 201, json=body)
        first = self.call("POST", "/visits", 201, json={**body, "visited_on": "2022-01-01"})
        self.call("POST", "/visits", 201, json={**body, "location": {"place_id": "RU-TA"}})
        stats = self.call("GET", "/stats")
        self.assertEqual((stats["cities"], stats["regions"], stats["visits"]), (1, 2, 3))
        self.assertEqual(stats["years"][0], {"year": 2022, "visits": 1, "new_regions": 1})
        self.assertEqual(len(self.call("GET", "/visits?year=2025")), 2)
        self.assertEqual(len(self.call("GET", "/map?until=2024-12-31")["timeline"]), 1)
        self.assertEqual(self.call("GET", f"/trips/{trip['id']}")["visits"][0]["id"], first["id"])
        self.assertEqual(self.call("GET", "/passport")[0]["opened_on"], "2022-01-01")
        self.assertTrue(self.call("GET", "/achievements")[0]["unlocked"])
        collections = self.call("GET", "/collections")
        self.assertEqual(
            next(row["visited"] for row in collections if row["key"] == "golden_ring"), 1
        )
        self.call("DELETE", f"/visits/{first['id']}", 204)
        self.assertEqual(self.call("GET", "/passport")[0]["opened_on"], "2025-01-01")
        point = {"name": "Моя скамейка", "latitude": 55.75, "longitude": 37.62}
        updated = self.call(
            "PATCH", f"/visits/{repeated['id']}", json={"location": {"point": point}}
        )
        self.assertEqual(updated["region_code"], "RU-MOW")
        self.assertEqual(self.call("GET", "/stats")["cities"], 0)
        self.call(
            "POST", "/visits", 422, json={**body, "location": {"point": {**point, "latitude": 0}}}
        )
        photo = self.call("POST", "/photos", 201, files={"file": ("without.jpg", picture(False))})
        self.assertIsNone(photo["suggestion"])


class MailTest(unittest.TestCase):
    def test_dev_outbox_and_production(self):
        from fastapi import HTTPException

        from src.service.mail_service import MailService

        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(config, "MAIL_OUTBOX", Path(directory)),
            patch.object(config, "SMTP_HOST", ""),
        ):
            with patch.object(config, "MODE", "DEV"):
                MailService.send_code("demo@example.org", "register", "012345")
            path = next(Path(directory).glob("*.eml"))
            message = BytesParser(policy=policy.default).parsebytes(path.read_bytes())
            self.assertIn("012345", message.get_content())
            with patch.object(config, "MODE", "PROD"), self.assertRaises(HTTPException):
                MailService.send_code("demo@example.org", "register", "999999")
