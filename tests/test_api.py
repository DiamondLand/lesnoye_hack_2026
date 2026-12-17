"""Сквозные проверки на отдельной SQLite с настоящими миграциями."""

import hashlib
import hmac
import inspect
import json
import tempfile
import time
import unittest
from datetime import date, timedelta
from email import policy
from email.parser import BytesParser
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from PIL import Image, TiffImagePlugin

from src.cli import app
from src.core import config, lifespan
from src.core.security import create_access_token, hash_password, verify_password
from src.service.telegram_service import TELEGRAM_ISSUER, TELEGRAM_KEYS, TelegramProfile
from src.utils import confirmation

API = "/api/v1"
BOT = "123456:local-test-key"


def telegram_data(user_id: int, age: int = 0, **profile) -> dict:
    values = {
        "auth_date": str(int(time.time()) - age),
        "user": json.dumps({"id": user_id, "first_name": "Иван", **profile}),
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
        self.enterContext(
            patch(
                "src.service.auth_service.send_confirmation_code",
                namespace["send_confirmation_code"],
            )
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

    def action_code(self, path, **kwargs):
        self.mail.reset_mock()
        self.call("POST", path, **kwargs)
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

    def test_analytics_export(self):
        import csv
        import io
        import json
        import zipfile

        token = "analytics-test-token"
        self.enterContext(patch.object(config, "ANALYTICS_EXPORT_TOKEN", token))
        self.enterContext(patch.object(config, "ANALYTICS_MIN_GROUP_SIZE", 1))
        header = {"X-Analytics-Token": token}

        first = self.register("analytics_first")
        self.call("PATCH", "/auth/me", json={"home_region_code": "RU-MOW"})
        trip = self.call("POST", "/trips", 201, json={"title": "Аналитика"})
        suzdal = self.call(
            "GET", "/places", params={"q": "Суздаль", "kind": "city"}
        )[0]
        kazan = self.call("GET", "/places", params={"q": "Казань", "kind": "city"})[0]
        photo = self.call(
            "POST", "/photos", 201, files={"file": ("analytics.jpg", picture(False))}
        )
        self.call(
            "POST",
            "/visits",
            201,
            json={
                "location": {"place_id": suzdal["place_id"]},
                "visited_on": "2025-05-01",
                "trip_id": trip["id"],
                "rating": 5,
                "photo_ids": [photo["id"]],
            },
        )
        self.call(
            "POST",
            "/visits",
            201,
            json={
                "location": {"place_id": kazan["place_id"]},
                "visited_on": "2025-06-01",
                "trip_id": trip["id"],
                "rating": 4,
            },
        )

        second = self.register("analytics_second")
        self.call("PATCH", "/auth/me", json={"home_region_code": "RU-TA"})
        self.call(
            "POST",
            "/visits",
            201,
            json={
                "location": {"place_id": suzdal["place_id"]},
                "visited_on": "2025-05-15",
                "rating": 3,
            },
        )

        self.assertEqual(
            self.client.get(API + "/analytics/export").status_code, 401
        )
        self.assertEqual(
            self.client.get(
                API + "/analytics/export", headers={"X-Analytics-Token": "wrong"}
            ).status_code,
            401,
        )
        with patch.object(config, "ANALYTICS_EXPORT_TOKEN", ""):
            self.assertEqual(
                self.client.get(API + "/analytics/export", headers=header).status_code,
                503,
            )

        response = self.client.get(API + "/analytics/export", headers=header)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("application/zip"))
        self.assertIn("punktir-analytics-start_latest.zip", response.headers["content-disposition"])

        archive = zipfile.ZipFile(io.BytesIO(response.content))
        names = set(archive.namelist())
        self.assertTrue(
            {
                "destinations.csv",
                "cities.csv",
                "routes.csv",
                "seasonality.csv",
                "seasonality_regions.csv",
                "summary.csv",
                "data_dictionary.csv",
                "manifest.json",
            }.issubset(names)
        )

        def csv_rows(name):
            text = archive.read(name).decode("utf-8-sig")
            return list(csv.DictReader(io.StringIO(text)))

        destinations = {row["region_code"]: row for row in csv_rows("destinations.csv")}
        self.assertEqual(destinations["RU-VLA"]["visits"], "2")
        self.assertEqual(destinations["RU-VLA"]["unique_travelers"], "2")
        self.assertEqual(destinations["RU-VLA"]["repeat_travelers"], "0")
        self.assertEqual(destinations["RU-VLA"]["photos"], "1")
        self.assertEqual(destinations["RU-VLA"]["trips"], "1")
        self.assertEqual(destinations["RU-VLA"]["avg_rating"], "4.0")
        self.assertEqual(destinations["RU-TA"]["visits"], "1")
        self.assertEqual(destinations["RU-TA"]["unique_travelers"], "1")

        cities = {row["city_name"]: row for row in csv_rows("cities.csv")}
        self.assertEqual(cities["Суздаль"]["visits"], "2")
        self.assertEqual(cities["Суздаль"]["unique_travelers"], "2")
        self.assertEqual(cities["Суздаль"]["photos"], "1")
        self.assertEqual(cities["Казань"]["visits"], "1")

        routes = {
            (row["home_region_code"], row["destination_region_code"]): row
            for row in csv_rows("routes.csv")
        }
        self.assertEqual(
            set(routes),
            {("RU-MOW", "RU-VLA"), ("RU-MOW", "RU-TA"), ("RU-TA", "RU-VLA")},
        )
        self.assertEqual(routes[("RU-MOW", "RU-VLA")]["travelers"], "1")
        self.assertEqual(routes[("RU-MOW", "RU-VLA")]["photos"], "1")
        self.assertEqual(routes[("RU-MOW", "RU-TA")]["trips"], "1")

        seasonality = {row["year_month"]: row for row in csv_rows("seasonality.csv")}
        self.assertEqual(seasonality["2025-05"]["visits"], "2")
        self.assertEqual(seasonality["2025-05"]["travelers"], "2")
        self.assertEqual(seasonality["2025-05"]["photos"], "1")
        self.assertEqual(seasonality["2025-06"]["visits"], "1")
        self.assertEqual(seasonality["2025-06"]["trips"], "1")

        seasonality_regions = {
            (row["year_month"], row["region_code"]): row
            for row in csv_rows("seasonality_regions.csv")
        }
        self.assertEqual(seasonality_regions[("2025-05", "RU-VLA")]["visits"], "2")
        self.assertEqual(seasonality_regions[("2025-06", "RU-TA")]["visits"], "1")

        summary_row = csv_rows("summary.csv")[0]
        self.assertEqual(summary_row["travelers"], "2")
        self.assertEqual(summary_row["visits"], "3")
        self.assertEqual(summary_row["trips"], "1")
        self.assertEqual(summary_row["photos"], "1")
        self.assertEqual(summary_row["regions"], "2")
        self.assertEqual(summary_row["cities"], "2")
        self.assertEqual(summary_row["avg_rating"], "4.0")
        self.assertEqual(summary_row["min_group_size"], "1")

        manifest = json.loads(archive.read("manifest.json"))
        self.assertEqual(manifest["schema_version"], "1.0")
        self.assertTrue(manifest["privacy"]["aggregates_only"])
        self.assertTrue(manifest["privacy"]["no_pii"])
        self.assertEqual(manifest["privacy"]["min_group_size"], 1)
        self.assertEqual(
            {item["name"] for item in manifest["files"]},
            {
                "destinations.csv",
                "cities.csv",
                "routes.csv",
                "seasonality.csv",
                "seasonality_regions.csv",
                "summary.csv",
                "data_dictionary.csv",
            },
        )
        self.assertTrue(csv_rows("data_dictionary.csv"))
        all_text = b"".join(archive.read(name) for name in names if not name.endswith(".zip"))
        self.assertNotIn(first["user"]["email"].encode(), all_text)
        self.assertNotIn(second["user"]["email"].encode(), all_text)

        filtered = self.client.get(
            API + "/analytics/export",
            headers=header,
            params={"date_from": "2025-06-01", "date_to": "2025-06-01"},
        )
        self.assertEqual(filtered.status_code, 200)
        self.assertIn("2025-06-01_2025-06-01", filtered.headers["content-disposition"])
        filtered_archive = zipfile.ZipFile(io.BytesIO(filtered.content))
        filtered_summary = next(
            csv.DictReader(
                io.StringIO(filtered_archive.read("summary.csv").decode("utf-8-sig"))
            )
        )
        self.assertEqual(filtered_summary["visits"], "1")
        self.assertEqual(filtered_summary["travelers"], "1")
        self.assertEqual(filtered_summary["regions"], "1")
        filtered_destinations = list(
            csv.DictReader(
                io.StringIO(
                    filtered_archive.read("destinations.csv").decode("utf-8-sig")
                )
            )
        )
        self.assertEqual(
            [row["region_code"] for row in filtered_destinations], ["RU-TA"]
        )

        self.assertEqual(
            self.client.get(
                API + "/analytics/export",
                headers=header,
                params={"date_from": "2025-06-02", "date_to": "2025-06-01"},
            ).status_code,
            422,
        )

        summary = self.call("GET", "/analytics/summary", headers=header)
        self.assertEqual(summary["schema_version"], "1.0")
        self.assertEqual(summary["summary"]["travelers"], 2)
        self.assertEqual(summary["summary"]["visits"], 3)
        self.assertEqual(summary["destinations"][0]["region_code"], "RU-VLA")
        self.assertEqual(len(summary["routes"]), 3)
        self.assertEqual(
            self.client.get(
                API + "/analytics/summary", params={"token": token}
            ).status_code,
            200,
        )

        with patch.object(config, "ANALYTICS_MIN_GROUP_SIZE", 2):
            limited = self.call("GET", "/analytics/summary", headers=header)
        self.assertEqual(
            [row["region_code"] for row in limited["destinations"]], ["RU-VLA"]
        )
        self.assertEqual(limited["suppressed"]["destinations"], 1)
        self.assertEqual(limited["suppressed"]["routes"], 3)
        self.assertEqual(
            [row["year_month"] for row in limited["seasonality"]], ["2025-05"]
        )

    def test_map_comparison(self):
        self.call("GET", "/map/compare?friend_id=1", 401)
        me = self.register("compare_me")
        friend = self.register("compare_friend")
        friend_id = friend["user"]["id"]
        path = f"/map/compare?friend_id={friend_id}"

        def visit(name, day, expected=201):
            city = self.call("GET", "/places", params={"q": name, "kind": "city"})[0]
            return self.call("POST", "/visits", expected, json={
                "location": {"place_id": city["place_id"]}, "visited_on": day,
            })

        visit("Суздаль", "2024-01-01")
        self.use(me)
        visit("Суздаль", "2024-01-01")
        self.assertEqual(self.call("GET", path)["winner"], "tie")
        visit("Суздаль", "2024-02-01", 409)
        visit("Казань", "2024-03-01")
        result = self.call("GET", path)
        self.assertEqual(result["me"]["city_count"], 2)
        self.assertEqual(result["friend"]["city_count"], 1)
        self.assertEqual(result["winner"], "me")
        self.assertEqual(result["difference"], 1)
        self.assertEqual(len(result["common_cities"]), 1)
        self.assertEqual(len(result["only_me"]), 1)
        self.assertEqual(result["only_friend"], [])
        self.call("GET", f"/map/compare?friend_id={me['user']['id']}", 422)

        original = self.client.get(API + path)
        self.assertIn("private", original.headers["cache-control"])
        self.assertIn("Authorization", original.headers["vary"])
        headers = {"If-None-Match": original.headers["etag"]}
        unchanged = self.client.get(API + path, headers=headers)
        self.assertEqual(unchanged.status_code, 304)
        self.assertFalse(unchanged.content)

        self.use(friend)
        added = visit("Казань", "2024-04-01")
        self.use(me)
        changed = self.call("GET", path, headers=headers)
        self.assertEqual(changed["winner"], "tie")
        self.assertEqual(len(changed["common_cities"]), 2)

        self.use(friend)
        self.call("DELETE", f"/visits/{added['id']}", 204)
        self.use(me)
        self.assertEqual(self.call("GET", path), result)
        self.use(friend)
        self.call("PATCH", "/settings", json={"private_profile": True})
        self.use(me)
        self.call("GET", path, 404, headers=headers)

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

    def test_rate_limit_on_code_requests(self):
        email = "rate_limited@example.org"
        for _ in range(5):
            self.code(email)
        self.mail.reset_mock()
        self.call("POST", "/auth/code", 429, json={"email": email, "purpose": "register"})
        self.mail.assert_not_called()

    def test_dev_console_code_survives_smtp_failure(self):
        email = "smtp_fallback@example.org"
        self.mail.side_effect = OSError("SMTP unavailable")
        with patch.object(config, "MODE", "DEV"), patch.object(config, "MAIL_CODE_TO_CONSOLE", True):
            response = self.call("POST", "/auth/code", json={"email": email, "purpose": "register"})
        self.assertIn("направили", response["message"])
        code = self.mail.call_args.args[-1]
        self.mail.side_effect = None
        self.call("POST", "/auth/register", 201, json={
            "email": email, "password": "Test-pass-25", "code": code,
        })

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

    def test_telegram_profile_import(self):
        data = telegram_data(4010, last_name="Петров", photo_url="https://t.me/i/userpic/test.jpg")
        with patch("src.service.telegram_service.build_opener") as opener:
            opener.return_value.open.return_value.__enter__.return_value.read.return_value = picture()
            session = self.call("POST", "/auth/telegram", json=data)
            self.use(session)
            self.assertEqual(session["user"]["display_name"], "Иван Петров")
            self.assertTrue(session["user"]["has_avatar"])
            self.assertEqual(self.client.get(API + "/auth/me/avatar").status_code, 200)
            self.call("PATCH", "/auth/me", json={"display_name": "Моё имя"})
            again = self.call("POST", "/auth/telegram", json=data)
            self.assertEqual(again["user"]["display_name"], "Моё имя")
            opener.assert_called_once()
            opener.return_value.open.side_effect = TimeoutError
            missing = self.call("POST", "/auth/telegram", json=telegram_data(
                4011, photo_url="https://t.me/i/userpic/missing.jpg"
            ))
            self.assertFalse(missing["user"]["has_avatar"])

    def test_link_mini_app_and_browser(self):
        session = self.register("link_user")
        valid = telegram_data(1001)
        telegram_session = self.call("POST", "/auth/telegram", json=valid)
        self.assertNotEqual(telegram_session["user"]["id"], session["user"]["id"])
        self.call("POST", "/auth/telegram/link", 401, json=telegram_data(1001, 900))
        self.call("POST", "/auth/telegram/link", 401, json={"init_data": valid["init_data"] + "0"})
        self.call("POST", "/auth/telegram/link", 409, json=valid)
        self.call("POST", "/auth/telegram/link", json=telegram_data(1002))
        login = self.call("POST", "/auth/telegram", json=valid)
        self.assertEqual(login["user"]["id"], telegram_session["user"]["id"])
        self.register("second_user")
        self.call("POST", "/auth/telegram/link", 409, json=telegram_data(1002))

        malformed = self.call(
            "POST",
            "/auth/telegram",
            401,
            json={"init_data": "user=%FF&hash=bad"},
        )
        self.assertIn("данные Mini App", malformed["detail"])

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
            profile_token = jwt.encode(
                {**claims, "id": 4012, "name": "Анна Орлова", "picture": "https://t.me/i/userpic/a.jpg"},
                key, algorithm="RS256",
            )
            with patch("src.service.telegram_service.build_opener") as opener:
                opener.return_value.open.return_value.__enter__.return_value.read.return_value = picture()
                profile = self.call("POST", "/auth/telegram", json={"id_token": profile_token})
                self.assertEqual(profile["user"]["display_name"], "Анна Орлова")
                self.assertTrue(profile["user"]["has_avatar"])
            token = jwt.encode({**claims, "aud": "different"}, key, algorithm="RS256")
            rejected = self.call("POST", "/auth/telegram", 401, json={"id_token": token})
            self.assertIn("Client ID", rejected["detail"])
            token = jwt.encode({**claims, "id": None}, key, algorithm="RS256")
            rejected = self.call("POST", "/auth/telegram", 401, json={"id_token": token})
            self.assertIn("profile", rejected["detail"])
            token = jwt.encode(
                {**claims, "iat": now - 900, "exp": now + 300},
                key,
                algorithm="RS256",
            )
            accepted = self.call("POST", "/auth/telegram", json={"id_token": token})
            self.assertEqual(accepted["user"], login["user"])

    def test_telegram_oauth_gzip(self):
        import gzip
        from src.service.telegram_service import TelegramKeys

        private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        key = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key()))
        key.update(kid="test", alg="RS256", use="sig")
        now = int(time.time())
        token = jwt.encode(
            {"iss": TELEGRAM_ISSUER, "aud": "123456", "sub": "777", "id": 777,
             "iat": now, "exp": now + 300},
            private, algorithm="RS256", headers={"kid": "test"},
        )
        path = "/auth/telegram/oauth"
        body = {"code": "test-code", "redirect_uri": "https://map.oak-jads.ru/telegram-callback.html"}
        with (
            patch.object(config, "TELEGRAM_CLIENT_SECRET", "test-secret"),
            patch("src.service.telegram_service.TELEGRAM_KEYS", TelegramKeys(TELEGRAM_KEYS.uri)),
            patch("src.service.telegram_service.urlopen") as exchange,
            patch("src.service.telegram_service.build_opener") as opener,
        ):
            exchange.return_value.__enter__.return_value.read.return_value = gzip.compress(
                json.dumps({"id_token": token}).encode()
            )
            response = opener.return_value.open.return_value.__enter__.return_value
            response.read.return_value = b"\x1f\x8btruncated"
            self.call("POST", path, 503, json=body)
            response.read.return_value = gzip.compress(json.dumps({"keys": [key]}).encode())
            session = self.call("POST", path, json=body)
            self.assertEqual(session["user"]["telegram_id"], 777)
            self.call("POST", path, json=body)
            self.assertEqual(opener.return_value.open.call_count, 2)

    def test_telegram_oauth_login_and_link(self):
        profile = self.register("oauth_link")["user"]
        path = "/auth/telegram/oauth"
        callback = "https://map.oak-jads.ru/telegram-callback.html"
        with (
            patch("src.service.auth_service.TelegramService.exchange_code", return_value="token")
            as exchange,
            patch("src.service.auth_service.TelegramService.verify", return_value=TelegramProfile(4003)),
        ):
            for field in ("code", "oauth_code"):
                with self.subTest(field=field):
                    body = {field: "browser-code", "redirect_uri": callback}
                    linked = self.call("POST", path + "/link", json=body)
                    self.assertEqual(linked["telegram_id"], 4003)
                    self.client.headers.pop("Authorization")
                    session = self.call("POST", path, json=body)
                    self.assertEqual(session["user"]["id"], profile["id"])
                    self.use(session)
                    self.assertEqual(exchange.call_args.args[0].code, "browser-code")
                    self.assertEqual(exchange.call_args.args[0].redirect_uri, callback)
            self.call("POST", path, 422, json={**body, "code": "another-code"})
            self.call("POST", path, 422, json={"redirect_uri": callback})
            self.assertEqual(exchange.call_count, 4)

    def test_telegram_oauth_code_exchange_uses_pkce(self):
        from src.schema.auth_schema import TelegramOAuthSchema
        from src.service.telegram_service import TelegramService

        schema = TelegramOAuthSchema(
            code="one-time-code",
            redirect_uri="https://map.oak-jads.ru/telegram-callback.html",
            code_verifier="a" * 64,
        )
        response = self.enterContext(patch("src.service.telegram_service.urlopen"))
        response.return_value.__enter__.return_value.read.return_value = b'{"id_token":"signed"}'
        with patch.object(config, "TELEGRAM_CLIENT_SECRET", "test-secret"):
            self.assertEqual(TelegramService.exchange_code(schema), "signed")
        request = response.call_args.args[0]
        self.assertEqual(parse_qs(request.data.decode())["code_verifier"], ["a" * 64])
        self.assertEqual(
            parse_qs(request.data.decode())["redirect_uri"], [schema.redirect_uri]
        )

        response.side_effect = HTTPError(
            request.full_url, 400, "Bad Request", {},
            BytesIO(b'{"error":"invalid_client"}'),
        )
        with (
            patch.object(config, "TELEGRAM_CLIENT_SECRET", "test-secret"),
            self.assertRaisesRegex(Exception, "Client ID и Client Secret"),
        ):
            TelegramService.exchange_code(schema)

    def test_telegram_first_email_and_password(self):
        tg = telegram_data(4512)
        session = self.call("POST", "/auth/telegram", json=tg)
        self.use(session)
        self.assertFalse(session["user"]["has_password"])
        self.call("POST", "/auth/password/change/code", 400)
        email = "from_telegram@example.org"
        request = {"new_email": email}
        code = self.action_code("/auth/email/change/code", json=request)
        wrong = f"{(int(code) + 1) % 1000000:06}"
        self.call("POST", "/auth/email/change", 400, json={**request, "code": wrong})
        linked = self.call("POST", "/auth/email/change", json={**request, "code": code})
        self.assertEqual(linked["email"], email)
        self.assertEqual(linked["telegram_id"], 4512)
        other = {"new_email": "another_mail@example.org"}
        self.call("POST", "/auth/email/change", 400, json={**other, "code": code})
        password = "Example1234"
        body = {"new_password": password, "code": self.action_code("/auth/password/change/code")}
        updated = self.call("POST", "/auth/password/change", json=body)
        self.assertTrue(updated["user"]["has_password"])
        self.use(updated)
        self.call("POST", "/auth/password/change", 422, json=body)
        self.call("POST", "/auth/email/change", 422, json={**other, "code": code})
        by_email = self.call("POST", "/auth/login", json={"email": email, "password": password})
        by_telegram = self.call("POST", "/auth/telegram", json=tg)
        for result in (by_email, by_telegram):
            self.assertEqual(result["user"]["id"], session["user"]["id"])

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
        self.call("POST", "/visits", 409, json={**body, "visited_on": "2022-01-01"})
        first = self.call("POST", "/visits", 201, json={**body, "location": {"place_id": "RU-TA"}})
        stats = self.call("GET", "/stats")
        self.assertEqual((stats["cities"], stats["regions"], stats["visits"]), (1, 2, 2))
        self.assertEqual(stats["years"][0], {"year": 2025, "visits": 2, "new_regions": 2})
        self.assertEqual(len(self.call("GET", "/visits?year=2025")), 2)
        self.assertEqual(len(self.call("GET", "/map?until=2024-12-31")["timeline"]), 0)
        self.assertEqual(self.call("GET", f"/trips/{trip['id']}")["visits"][0]["id"], repeated["id"])
        self.assertEqual(self.call("GET", "/passport")[0]["opened_on"], "2025-01-01")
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

    def test_system_and_public_endpoints(self):
        health = self.client.get("/health")
        self.assertEqual(health.status_code, 200)
        self.assertGreaterEqual(health.json()["uptime"], 0)
        self.assertIn("X-execute-time", health.headers)

        shapes = self.client.get(API + "/regions.geojson")
        self.assertEqual(shapes.status_code, 200)
        self.assertTrue(shapes.headers["content-type"].startswith("application/geo+json"))
        self.assertEqual(shapes.headers["cache-control"], "public, max-age=86400")
        self.assertTrue(shapes.json()["features"])

        region_map = self.client.get(API + "/regions.map.json")
        self.assertEqual(region_map.status_code, 200)
        self.assertTrue(region_map.headers["content-type"].startswith("application/json"))
        self.assertEqual(region_map.headers["cache-control"], "public, max-age=86400")
        map_data = region_map.json()
        self.assertEqual((map_data["width"], map_data["height"]), (1200, 630))
        self.assertEqual(len(map_data["regions"]), len(shapes.json()["features"]))
        self.assertTrue(all(row["id"] and row["d"].startswith("M") for row in map_data["regions"]))
        self.assertTrue(
            {"parallels", "rotate", "center", "scale", "translate"}.issubset(
                map_data["projection"]
            )
        )

        schema = self.client.get("/openapi.json").json()
        expected = {
            "/api/v1/auth/me",
            "/api/v1/visits",
            "/api/v1/trips",
            "/api/v1/photos",
            "/api/v1/map",
            "/api/v1/places/nearby",
        }
        self.assertTrue(expected.issubset(schema["paths"]))

        with patch("src.cli.UserORM.all", side_effect=RuntimeError("db down")):
            failed = self.client.get("/health")
        self.assertEqual(failed.status_code, 503)

    def test_places_search_and_nearby(self):
        for name in ("Москва", "Санкт-Петербург", "Севастополь"):
            matches = self.call("GET", "/places", params={"q": name.lower()})
            self.assertEqual([p["kind"] for p in matches if p["name"] == name], ["city"])
        first = self.call("GET", "/places", params={"q": "моск", "limit": 1})
        self.assertEqual(first[0]["kind"], "city")
        region = self.call("GET", "/places", params={"q": "Москва", "kind": "region"})
        self.assertEqual(region[0]["place_id"], "RU-MOW")
        namesakes = self.call("GET", "/places", params={"q": "Киров"})
        self.assertEqual(
            {p["region_code"] for p in namesakes if p["name"] == "Киров"}, {"RU-KLU", "RU-KIR"}
        )

        regions = self.call("GET", "/places", params={"kind": "region", "limit": 1})
        self.assertEqual(len(regions), 1)
        self.assertEqual(regions[0]["kind"], "region")

        cities = self.call(
            "GET",
            "/places",
            params={"q": "суздаль", "kind": "city", "region": "RU-VLA", "limit": 1},
        )
        self.assertEqual(cities[0]["name"], "Суздаль")
        self.assertEqual(cities[0]["region_code"], "RU-VLA")

        # Поиск не учитывает регистр и разницу между «ё» и «е».
        normalized = self.call("GET", "/places", params={"q": "ОРЕЛ", "kind": "city"})
        self.assertTrue(normalized)
        self.assertTrue(all("ор" in item["name"].lower() for item in normalized))

        paged = self.call("GET", "/places", params={"q": "", "offset": 1, "limit": 2})
        self.assertEqual(len(paged), 2)
        self.call("GET", "/places", params={"kind": "unknown"}, expected=422)
        self.call("GET", "/places", params={"limit": 0}, expected=422)
        self.call("GET", "/places", params={"limit": 501}, expected=422)

        nearby = self.call(
            "GET", "/places/nearby", params={"latitude": 55.7539, "longitude": 37.6208}
        )
        self.assertEqual(nearby["region"]["place_id"], "RU-MOW")
        self.assertEqual(nearby["city"]["name"], "Москва")
        self.assertEqual(nearby["landmark"]["place_id"], "landmark:red-square")

        empty = self.call("GET", "/places/nearby", params={"latitude": 0, "longitude": 0})
        self.assertEqual(empty, {"region": None, "city": None, "landmark": None})
        self.call("GET", "/places/nearby", params={"latitude": 91, "longitude": 0}, expected=422)
        self.call("GET", "/places/nearby", params={"latitude": 55}, expected=422)

    def test_visits_and_trips_crud_filters(self):
        self.register("filters_user")
        city = self.call("GET", "/places", params={"q": "Суздаль", "kind": "city"})[0]
        other_city = self.call("GET", "/places", params={"q": "Владимир", "kind": "city"})[0]
        kazan = self.call("GET", "/places", params={"q": "Казань", "kind": "city"})[0]
        trip_a = self.call("POST", "/trips", 201, json={"title": "Поездка A"})
        trip_b = self.call(
            "POST", "/trips", 201, json={"title": "Поездка B", "description": "Описание"}
        )
        trips = self.call("GET", "/trips")
        self.assertEqual([trip["id"] for trip in trips], [trip_b["id"], trip_a["id"]])
        self.assertEqual(
            [trip["id"] for trip in self.call("GET", "/trips", params={"limit": 1})],
            [trip_b["id"]],
        )
        self.assertEqual(
            [trip["id"] for trip in self.call("GET", "/trips", params={"offset": 1})],
            [trip_a["id"]],
        )

        updated_trip = self.call(
            "PATCH",
            f"/trips/{trip_a['id']}",
            json={"title": "Поездка A2", "description": "Новое описание"},
        )
        self.assertEqual(updated_trip["title"], "Поездка A2")
        cleared = self.call("PATCH", f"/trips/{trip_a['id']}", json={"description": None})
        self.assertIsNone(cleared["description"])
        self.call("PATCH", f"/trips/{trip_a['id']}", json={"title": None}, expected=422)
        self.call("PATCH", f"/trips/{trip_a['id']}", json={"title": "   "}, expected=422)
        self.call("PATCH", "/trips/999999", json={"title": "Нет"}, expected=404)

        base = {"location": {"place_id": city["place_id"]}, "visited_on": "2023-05-01"}
        v1 = self.call(
            "POST", "/visits", 201, json={**base, "position": 2, "trip_id": trip_a["id"]}
        )
        v2 = self.call(
            "POST", "/visits", 201, json={**base, "location": {"place_id": other_city["place_id"]}, "position": 1, "trip_id": trip_a["id"]}
        )
        v3 = self.call(
            "POST",
            "/visits",
            201,
            json={"location": {"place_id": kazan["place_id"]}, "visited_on": "2024-01-01"},
        )
        v4 = self.call(
            "POST",
            "/visits",
            201,
            json={
                "location": {"place_id": "landmark:red-square"},
                "visited_on": "2022-12-31",
                "trip_id": trip_b["id"],
            },
        )

        ordered = self.call("GET", "/visits")
        self.assertEqual([v["id"] for v in ordered], [v4["id"], v2["id"], v1["id"], v3["id"]])
        self.assertEqual(
            [v["id"] for v in self.call("GET", "/visits", params={"year": 2023})],
            [v2["id"], v1["id"]],
        )
        self.assertEqual(
            [v["id"] for v in self.call("GET", "/visits", params={"region": "RU-VLA"})],
            [v2["id"], v1["id"]],
        )
        self.assertEqual(
            [v["id"] for v in self.call("GET", "/visits", params={"trip_id": trip_a["id"]})],
            [v2["id"], v1["id"]],
        )
        page = self.call("GET", "/visits", params={"offset": 1, "limit": 2})
        self.assertEqual([v["id"] for v in page], [v2["id"], v1["id"]])
        self.call("GET", "/visits", params={"year": 0}, expected=422)
        self.call("GET", "/visits", params={"limit": 501}, expected=422)

        route = self.call("GET", f"/trips/{trip_a['id']}")
        self.assertEqual(route["title"], "Поездка A2")
        self.assertEqual([v["id"] for v in route["visits"]], [v2["id"], v1["id"]])

        changed = self.call(
            "PATCH",
            f"/visits/{v2['id']}",
            json={
                "memory": "Вкусные пряники",
                "emotions": ["радость", "восторг"],
                "rating": 5,
                "position": 0,
                "visited_on": "2023-06-01",
                "trip_id": None,
            },
        )
        self.assertEqual(changed["memory"], "Вкусные пряники")
        self.assertEqual(changed["emotions"], ["радость", "восторг"])
        self.assertEqual(changed["rating"], 5)
        self.assertIsNone(changed["trip_id"])
        self.assertEqual(self.call("GET", f"/trips/{trip_a['id']}")["visits"][0]["id"], v1["id"])
        cleared_visit = self.call(
            "PATCH", f"/visits/{v2['id']}", json={"memory": None, "rating": None}
        )
        self.assertIsNone(cleared_visit["memory"])
        self.assertIsNone(cleared_visit["rating"])
        self.assertEqual(self.call("GET", f"/visits/{v2['id']}")["rating"], None)
        self.call("PATCH", "/visits/999999", json={}, expected=404)
        self.call("GET", "/visits/999999", expected=404)

        self.call(
            "PATCH",
            f"/visits/{v1['id']}",
            json={"visited_on": "2999-01-01"},
            expected=422,
        )
        self.call(
            "PATCH",
            f"/visits/{v1['id']}",
            json={"location": {"place_id": city["place_id"], "point": {
                "name": "Точка", "latitude": 55.75, "longitude": 37.62}}},
            expected=422,
        )
        self.call(
            "PATCH",
            f"/visits/{v1['id']}",
            json={"location": {"point": {
                "name": "Чужая", "latitude": 55.75, "longitude": 37.62,
                "city_id": city["city_id"]}}},
            expected=422,
        )
        self.call(
            "PATCH",
            f"/visits/{v1['id']}",
            json={"emotions": [f"эмоция {i}" for i in range(13)]},
            expected=422,
        )
        self.call("PATCH", f"/visits/{v1['id']}", json={"unknown": 1}, expected=422)
        self.call(
            "PATCH",
            f"/visits/{v1['id']}",
            json={"location": {"point": {
                "name": "Другая", "latitude": 55.75, "longitude": 37.62,
                "region_code": "RU-TA"}}},
            expected=422,
        )

        self.call("DELETE", f"/trips/{trip_b['id']}", 204)
        self.assertIsNone(self.call("GET", f"/visits/{v4['id']}")["trip_id"])
        self.call("GET", f"/trips/{trip_b['id']}", expected=404)
        self.call("DELETE", f"/trips/{trip_b['id']}", expected=404)
        self.call("DELETE", f"/visits/{v1['id']}", 204)
        self.call("GET", f"/visits/{v1['id']}", expected=404)
        self.call("DELETE", f"/visits/{v1['id']}", expected=404)
        self.assertNotIn(v1["id"], [v["id"] for v in self.call("GET", "/visits")])

    def test_trip_route_order(self):
        self.register("route_order_user")
        trip = self.call("POST", "/trips", 201, json={"title": "План поездки"})
        trip_id = trip["id"]
        kazan = self.call("GET", "/places", params={"q": "Казань", "kind": "city"})[0]
        suzdal = self.call("GET", "/places", params={"q": "Суздаль", "kind": "city"})[0]
        moscow = self.call("GET", "/places", params={"q": "Москва", "kind": "city"})[0]
        spb = self.call("GET", "/places", params={"q": "Санкт-Петербург", "kind": "city"})[0]
        vladimir = self.call("GET", "/places", params={"q": "Владимир", "kind": "city"})[0]
        base = {"location": {"place_id": kazan["place_id"]}, "trip_id": trip_id}
        first = self.call("POST", "/visits", 201, json={**base, "visited_on": "2024-01-01"})
        second = self.call(
            "POST",
            "/visits",
            201,
            json={
                **base,
                "location": {"place_id": suzdal["place_id"]},
                "visited_on": "2022-01-01",
            },
        )
        third = self.call(
            "POST",
            "/visits",
            201,
            json={
                **base,
                "location": {"place_id": moscow["place_id"]},
                "visited_on": "2023-01-01",
            },
        )
        self.assertEqual([first["position"], second["position"], third["position"]], [0, 1, 2])
        route = self.call("GET", f"/trips/{trip_id}")
        self.assertEqual(
            [v["id"] for v in route["visits"]],
            [first["id"], second["id"], third["id"]],
        )

        ids = [third["id"], first["id"], second["id"]]
        self.call("PUT", f"/trips/{trip_id}/order", 204, json={"visit_ids": ids})
        route = self.call("GET", f"/trips/{trip_id}")
        self.assertEqual([v["id"] for v in route["visits"]], ids)
        self.assertEqual([v["position"] for v in route["visits"]], [0, 1, 2])

        # Обычное редактирование записи не меняет место в маршруте.
        self.call("PATCH", f"/visits/{first['id']}", json={"memory": "Не переставлять"})
        self.assertEqual(
            [v["id"] for v in self.call("GET", f"/trips/{trip_id}")["visits"]], ids
        )

        fourth = self.call(
            "POST",
            "/visits",
            201,
            json={
                **base,
                "location": {"place_id": spb["place_id"]},
                "visited_on": "2021-01-01",
            },
        )
        self.assertEqual(fourth["position"], 3)
        self.assertEqual(
            [v["id"] for v in self.call("GET", f"/trips/{trip_id}")["visits"]],
            [*ids, fourth["id"]],
        )

        # Перенос записи в поездку из дневника добавляет её в конец маршрута.
        separate = self.call(
            "POST",
            "/visits",
            201,
            json={"location": {"place_id": vladimir["place_id"]}, "visited_on": "2020-01-01"},
        )
        moved = self.call("PATCH", f"/visits/{separate['id']}", json={"trip_id": trip_id})
        self.assertEqual(moved["position"], 4)
        self.assertEqual(
            self.call("GET", f"/trips/{trip_id}")["visits"][-1]["id"], separate["id"]
        )

        self.call("PUT", f"/trips/{trip_id}/order", 422, json={"visit_ids": ids})
        self.call(
            "PUT",
            f"/trips/{trip_id}/order",
            422,
            json={"visit_ids": [ids[0], ids[0], ids[1], ids[2], fourth["id"], separate["id"]]},
        )
        self.call("PUT", f"/trips/{trip_id}/order", 422, json={"visit_ids": []})
        self.call("PUT", "/trips/999999/order", 404, json={"visit_ids": ids})

        self.register("route_order_other")
        self.call("PUT", f"/trips/{trip_id}/order", 404, json={"visit_ids": ids})

    def test_trip_transport_persistence_and_ownership(self):
        self.register("trip_transport_owner")
        trip = self.call("POST", "/trips", 201, json={"title": "Смешанный маршрут"})
        visits = []
        for name in ("Суздаль", "Казань", "Владимир"):
            place = self.call("GET", "/places", params={"q": name, "kind": "city"})[0]
            visits.append(self.call("POST", "/visits", 201, json={
                "location": {"place_id": place["place_id"]}, "trip_id": trip["id"], "planned": True,
            }))
        a, b, c = [v["id"] for v in visits]
        path = f"/trips/{trip['id']}"
        choice = {"from_visit_id": a, "to_visit_id": b, "mode": "boat"}
        self.call("PUT", path + "/transport", 204, json=choice)
        self.assertEqual(self.call("GET", path)["transport_modes"][f"{a}:{b}"], "boat")
        result = self.call("GET", path + "/leg", params={"from_visit_id": a, "to_visit_id": b})
        self.assertEqual((result["mode"], result["status"]), ("boat", "planned"))
        self.call("PUT", path + "/transport", 422, json={**choice, "mode": "invalid"})
        self.call("PUT", path + "/transport", 422, json={**choice, "to_visit_id": c})
        self.call("PUT", path + "/order", 204, json={"visit_ids": [a, c, b]})
        self.call("GET", path + "/leg", 422, params={"from_visit_id": a, "to_visit_id": b})
        self.call("PUT", path + "/order", 204, json={"visit_ids": [a, b, c]})
        self.assertEqual(self.call("GET", path)["transport_modes"][f"{a}:{b}"], "boat")
        self.register("trip_transport_other")
        self.call("PUT", path + "/transport", 404, json=choice)
        self.call("GET", path + "/leg", 404, params={"from_visit_id": a, "to_visit_id": b})

    def test_trip_planning_is_not_visited(self):
        self.register("trip_planning_user")
        trip = self.call("POST", "/trips", 201, json={"title": "Планируемый маршрут"})
        other_trip = self.call("POST", "/trips", 201, json={"title": "Ещё один маршрут"})
        trip_id = trip["id"]
        suzdal = self.call("GET", "/places", params={"q": "Суздаль", "kind": "city"})[0]
        kazan = self.call("GET", "/places", params={"q": "Казань", "kind": "city"})[0]
        vladimir = self.call("GET", "/places", params={"q": "Владимир", "kind": "city"})[0]

        first = self.call(
            "POST",
            "/visits",
            201,
            json={
                "location": {"place_id": suzdal["place_id"]},
                "trip_id": trip_id,
                "planned": True,
            },
        )
        second = self.call(
            "POST",
            "/visits",
            201,
            json={
                "location": {"place_id": kazan["place_id"]},
                "trip_id": trip_id,
                "planned": True,
            },
        )
        self.assertTrue(first["planned"])
        self.assertTrue(second["planned"])
        self.assertEqual([first["position"], second["position"]], [0, 1])
        self.assertEqual(first["visited_on"], date.today().isoformat())
        self.call(
            "POST",
            "/visits",
            409,
            json={
                "location": {"place_id": suzdal["place_id"]},
                "trip_id": trip_id,
                "planned": True,
            },
        )
        # В другом маршруте то же место запланировать можно.
        self.call(
            "POST",
            "/visits",
            201,
            json={
                "location": {"place_id": suzdal["place_id"]},
                "trip_id": other_trip["id"],
                "planned": True,
            },
        )
        # Маршрут без поездки не создаётся.
        self.call(
            "POST",
            "/visits",
            422,
            json={"location": {"place_id": suzdal["place_id"]}, "planned": True},
        )

        self.assertEqual(self.call("GET", "/visits"), [])
        self.assertEqual(
            [
                item["id"]
                for item in self.call(
                    "GET", "/visits", params={"include_planned": True, "trip_id": trip_id}
                )
            ],
            [first["id"], second["id"]],
        )
        stats = self.call("GET", "/stats")
        self.assertEqual((stats["visits"], stats["cities"], stats["regions"]), (0, 0, 0))
        self.assertEqual(self.call("GET", "/map")["timeline"], [])
        self.assertFalse(any(region["visited"] for region in self.call("GET", "/map")["regions"]))
        self.assertEqual(self.call("GET", "/passport"), [])
        self.assertFalse(any(item["unlocked"] for item in self.call("GET", "/achievements")))
        self.assertFalse(any(item["visited"] for item in self.call("GET", "/collections")))

        # Настоящее посещение можно добавить даже в город, который уже есть в плане.
        real = self.call(
            "POST",
            "/visits",
            201,
            json={
                "location": {"place_id": suzdal["place_id"]},
                "trip_id": trip_id,
                "visited_on": "2024-05-01",
            },
        )
        self.assertFalse(real["planned"])
        self.assertEqual(self.call("GET", "/stats")["visits"], 1)
        self.assertEqual(
            [item["id"] for item in self.call("GET", "/visits", params={"trip_id": trip_id})],
            [real["id"]],
        )
        self.assertEqual(
            [item["id"] for item in self.call("GET", f"/trips/{trip_id}")["visits"]],
            [first["id"], second["id"], real["id"]],
        )

        self.call(
            "PATCH",
            f"/visits/{first['id']}",
            json={"location": {"place_id": vladimir["place_id"]}},
        )
        self.call("PATCH", f"/visits/{first['id']}", json={"trip_id": None}, expected=422)

        ids = [second["id"], real["id"], first["id"]]
        self.call("PUT", f"/trips/{trip_id}/order", 204, json={"visit_ids": ids})
        self.assertEqual(
            [item["id"] for item in self.call("GET", f"/trips/{trip_id}")["visits"]], ids
        )
        self.call("DELETE", f"/visits/{second['id']}", 204)
        self.assertEqual(self.call("GET", "/stats")["visits"], 1)

        self.call("DELETE", f"/trips/{trip_id}", 204)
        self.assertIsNone(self.call("GET", f"/visits/{real['id']}")["trip_id"])
        self.call("GET", f"/visits/{first['id']}", expected=404)
        self.assertEqual(
            len(self.call("GET", f"/trips/{other_trip['id']}")["visits"]), 1
        )

    def test_auth_validation_conflicts_and_guards(self):
        # Для несуществующего адреса код восстановления не создаётся и не отправляется.
        self.mail.reset_mock()
        response = self.call(
            "POST", "/auth/code", json={"email": "nobody@example.org", "purpose": "password"}
        )
        self.assertIn("message", response)
        self.mail.assert_not_called()
        self.call(
            "POST",
            "/auth/register",
            400,
            json={"email": "nobody@example.org", "code": "123456", "password": "Test-pass-25"},
        )

        self.register("guard_user")
        self.mail.reset_mock()
        response = self.call(
            "POST",
            "/auth/code",
            json={"email": "guard_user@example.org", "purpose": "register"},
        )
        self.assertIn("message", response)
        self.mail.assert_not_called()
        self.call(
            "POST",
            "/auth/code",
            json={"email": "bad-email", "purpose": "register"},
            expected=422,
        )
        self.call(
            "POST",
            "/auth/code",
            json={"email": "guard_user@example.org", "purpose": "other"},
            expected=422,
        )
        self.call(
            "POST",
            "/auth/login",
            401,
            json={"email": "guard_user@example.org", "password": "Wrong-pass-25"},
        )
        self.call(
            "POST",
            "/auth/login",
            401,
            json={"email": "missing@example.org", "password": "Test-pass-25"},
        )
        invalid_login = self.client.post(
            API + "/auth/login",
            json={"email": "guard_user@example.org", "password": "qwerty1"},
        )
        self.assertEqual(invalid_login.status_code, 422)
        self.assertNotIn("qwerty1", invalid_login.text)
        invalid_register = self.client.post(
            API + "/auth/register",
            json={"email": "new@example.org", "code": "123456", "password": "qwerty1"},
        )
        self.assertEqual(invalid_register.status_code, 422)
        self.assertNotIn("qwerty1", invalid_register.text)
        self.call(
            "POST",
            "/auth/register",
            422,
            json={"email": "new@example.org", "code": "123456"},
        )
        self.call(
            "POST",
            "/auth/telegram",
            422,
            json={},
        )
        self.call(
            "POST",
            "/auth/telegram",
            422,
            json={"init_data": "a", "id_token": "b"},
        )

        first_email = "telegram_conflict_first@example.org"
        first = self.call(
            "POST",
            "/auth/register",
            201,
            json={
                "email": first_email,
                "code": self.code(first_email),
                "telegram": telegram_data(3003),
            },
        )
        self.assertEqual(first["user"]["telegram_id"], 3003)
        second_email = "telegram_conflict_second@example.org"
        second_code = self.code(second_email)
        self.call(
            "POST",
            "/auth/register",
            409,
            json={
                "email": second_email,
                "code": second_code,
                "telegram": telegram_data(3003),
            },
        )
        # Транзакция откатилась, поэтому код можно использовать с паролем.
        second = self.call(
            "POST",
            "/auth/register",
            201,
            json={
                "email": second_email,
                "code": second_code,
                "password": "Test-pass-25",
            },
        )
        self.assertIsNone(second["user"]["telegram_id"])

        with patch.object(config, "TELEGRAM_BOT_TOKEN", ""), patch.object(
            config, "TELEGRAM_CLIENT_ID", ""
        ):
            self.call("POST", "/auth/telegram", 503, json=telegram_data(3003))
            self.use(second)
            self.call("POST", "/auth/telegram/link", 503, json=telegram_data(3003))

        self.client.headers.pop("Authorization", None)
        protected = (
            ("GET", "/auth/me"),
            ("POST", "/auth/logout"),
            ("POST", "/visits"),
            ("GET", "/visits"),
            ("GET", "/visits/1"),
            ("PATCH", "/visits/1"),
            ("DELETE", "/visits/1"),
            ("POST", "/trips"),
            ("GET", "/trips"),
            ("GET", "/trips/1"),
            ("PATCH", "/trips/1"),
            ("DELETE", "/trips/1"),
            ("POST", "/photos"),
            ("GET", "/photos"),
            ("GET", "/photos/1"),
            ("DELETE", "/photos/1"),
            ("POST", "/photos/1/import"),
            ("POST", "/auth/telegram/link"),
            ("GET", "/map"),
            ("GET", "/stats"),
            ("GET", "/passport"),
            ("GET", "/achievements"),
            ("GET", "/collections"),
        )
        for method, path in protected:
            self.call(method, path, 401, json={} if method in {"POST", "PATCH"} else None)

    def test_photo_listing_attachments_and_formats(self):
        self.client.headers.pop("Authorization", None)
        self.call("POST", "/photos", 401, files={"file": ("unauth.jpg", picture())})
        self.register("photo_extra")
        self.call("POST", "/photos", 422, files={"file": ("bad.png", b"not-an-image")})
        png = BytesIO()
        Image.new("RGB", (24, 16), (255, 0, 0)).save(png, format="PNG")
        first = self.call(
            "POST",
            "/photos",
            201,
            files={"file": ("picture.png", png.getvalue(), "image/png")},
        )
        webp = BytesIO()
        Image.new("RGB", (24, 16), (0, 255, 0)).save(webp, format="WEBP")
        second = self.call(
            "POST",
            "/photos",
            201,
            files={"file": ("picture.webp", webp.getvalue(), "image/webp")},
        )
        self.assertIsNone(first["suggestion"])
        self.assertIsNone(second["suggestion"])
        for item in (first, second):
            self.assertIsNone(item["visit_id"])
            self.assertIsNone(item["taken_at"])

        listed = self.call("GET", "/photos")
        self.assertEqual([item["id"] for item in listed[:2]], [second["id"], first["id"]])
        limited = self.call("GET", "/photos", params={"limit": 1, "offset": 1})
        self.assertEqual(limited[0]["id"], first["id"])
        drafts = self.call("GET", "/photos", params={"drafts": True})
        self.assertIn(first["id"], [item["id"] for item in drafts])
        self.call("GET", "/photos", params={"limit": 0}, expected=422)
        self.call("GET", "/photos", params={"limit": 101}, expected=422)

        content = self.client.get(API + f"/photos/{first['id']}")
        self.assertEqual(content.status_code, 200)
        self.assertEqual(content.headers["content-type"], "image/jpeg")
        self.assertEqual(content.headers["cache-control"], "private, no-store")
        self.assertEqual(Image.open(BytesIO(content.content)).format, "JPEG")

        visit = self.call(
            "POST",
            "/visits",
            201,
            json={
                "location": {"place_id": "landmark:red-square"},
                "visited_on": "2024-05-05",
            },
        )
        visit_url = f"/visits/{visit['id']}"
        attached = self.call(
            "PATCH", visit_url, json={"photo_ids": [second["id"], first["id"]]}
        )
        self.assertEqual(attached["photo_ids"], [first["id"], second["id"]])
        self.assertEqual(self.call("GET", "/photos", params={"drafts": True}), [])
        self.call("PATCH", visit_url, json={"photo_ids": [second["id"], second["id"]]}, expected=422)
        other_visit = self.call(
            "POST",
            "/visits",
            409,
            json={
                "location": {"place_id": "landmark:red-square"},
                "visited_on": "2024-05-06",
                "photo_ids": [second["id"]],
            },
        )
        self.assertNotIn("id", other_visit)

        self.register("photo_extra_other")
        other = self.call(
            "POST", "/photos", 201, files={"file": ("other.jpg", picture(False))}
        )
        self.use({"access_token": self.call(
            "POST",
            "/auth/login",
            json={"email": "photo_extra@example.org", "password": "Test-pass-25"},
        )["access_token"]})
        self.call("PATCH", visit_url, json={"photo_ids": [other["id"]]}, expected=404)
        detached = self.call("PATCH", visit_url, json={"photo_ids": [second["id"]]})
        self.assertEqual(detached["photo_ids"], [second["id"]])
        drafts = self.call("GET", "/photos", params={"drafts": True})
        self.assertEqual([item["id"] for item in drafts], [first["id"]])

        trip = self.call("POST", "/trips", 201, json={"title": "Фототур"})
        import_path = f"/photos/{other['id']}/import"
        self.call(
            "POST",
            import_path,
            404,
            json={
                "visited_on": "2024-07-01",
                "location": {"place_id": "RU-TA"},
                "trip_id": trip["id"],
            },
        )
        self.use({"access_token": self.call(
            "POST",
            "/auth/login",
            json={"email": "photo_extra_other@example.org", "password": "Test-pass-25"},
        )["access_token"]})
        other_trip = self.call("POST", "/trips", 201, json={"title": "Фототур"})
        imported = self.call(
            "POST",
            import_path,
            201,
            json={
                "visited_on": "2024-07-01",
                "location": {"place_id": "RU-TA"},
                "trip_id": other_trip["id"],
                "position": 7,
            },
        )
        self.assertEqual(imported["region_code"], "RU-TA")
        self.assertEqual(imported["trip_id"], other_trip["id"])
        self.assertEqual(imported["position"], 7)
        self.assertEqual(imported["photo_ids"], [other["id"]])

    def test_city_and_landmarks_are_distinct_visits(self):
        self.register("city_landmarks")
        city = "city:7700000000000"
        square = "landmark:red-square"

        def mark(place_id, status=201):
            return self.call("POST", "/visits", status, json={
                "location": {"place_id": place_id}, "visited_on": "2025-03-09",
            })

        moscow = mark(city)
        self.assertEqual(mark(square)["place_id"], square)
        mark("landmark:moscow-kremlin")
        self.assertIn("Красная площадь", mark(square, 409)["detail"])
        self.assertIn("Москва", mark(city, 409)["detail"])
        stats = self.call("GET", "/stats")
        self.assertEqual((stats["cities"], stats["landmarks"]), (1, 2))
        stamps = [s["place"]["place_id"] for s in self.call("GET", "/passport")]
        self.assertEqual(stamps.count(city), 1)
        self.assertEqual(stamps.count(square), 1)
        self.call("PATCH", f"/visits/{moscow['id']}", json={
            "location": {"place_id": city}, "memory": "Прогулка",
        })

    def test_empty_progress_and_markers(self):
        self.register("progress_empty")
        total_regions = len(self.call("GET", "/regions.geojson")["features"])
        stats = self.call("GET", "/stats")
        self.assertEqual(
            (stats["visits"], stats["cities"], stats["regions"]), (0, 0, 0)
        )
        self.assertEqual(stats["total_regions"], total_regions)
        self.assertEqual(stats["country_percent"], 0.0)
        self.assertEqual(stats["landmarks"], 0)
        self.assertEqual(stats["custom_places"], 0)
        self.assertEqual(stats["years"], [])
        self.assertEqual(stats["level"], "Новичок")
        self.assertEqual(stats["next_level_regions"], 1)
        self.assertEqual(sum(d["total"] for d in stats["districts"]), total_regions)
        self.assertTrue(all(d["visited"] == 0 for d in stats["districts"]))

        empty_map = self.call("GET", "/map")
        self.assertEqual(len(empty_map["regions"]), total_regions)
        self.assertTrue(all(not r["visited"] for r in empty_map["regions"]))
        self.assertTrue(all(r["color"] == "#D7DBE0" for r in empty_map["regions"]))
        self.assertTrue(all(r["first_visit"] is None for r in empty_map["regions"]))
        self.assertEqual(empty_map["timeline"], [])
        self.assertEqual(self.call("GET", "/passport"), [])

        achievements = self.call("GET", "/achievements")
        self.assertEqual(
            {item["key"] for item in achievements},
            {"first", "cities", "regions", "landmarks", "districts", "collection", "country"},
        )
        self.assertTrue(all(not item["unlocked"] for item in achievements))
        collections = self.call("GET", "/collections")
        self.assertEqual(len(collections), 5)
        self.assertTrue(all(c["visited"] == 0 and not c["completed"] for c in collections))
        self.assertTrue(all(len(c["items"]) == c["total"] for c in collections))

        custom = self.call(
            "POST",
            "/visits",
            201,
            json={
                "location": {
                    "point": {
                        "name": "Моя смотровая",
                        "latitude": 55.75,
                        "longitude": 37.62,
                        "kind": "landmark",
                    }
                },
                "visited_on": "2025-03-08",
            },
        )
        self.assertEqual(custom["kind"], "landmark")
        self.assertEqual(custom["region_code"], "RU-MOW")
        self.assertIsNone(custom["place_id"])
        self.assertIsNone(custom["trip_id"])
        landmark = self.call(
            "POST",
            "/visits",
            201,
            json={
                "location": {"place_id": "landmark:red-square"},
                "visited_on": "2025-03-09",
            },
        )
        self.assertEqual(landmark["city_id"], "city:7700000000000")
        stats = self.call("GET", "/stats")
        self.assertEqual(
            (stats["visits"], stats["cities"], stats["regions"],
             stats["landmarks"], stats["custom_places"]),
            (2, 1, 1, 2, 0),
        )
        self.assertEqual(stats["level"], "Путешественник")
        self.assertEqual(stats["country_percent"], round(100 / total_regions, 2))
        self.assertEqual(
            stats["years"],
            [{"year": 2025, "visits": 2, "new_regions": 1}],
        )
        map_now = self.call("GET", "/map")
        visited = {r["region_code"]: r for r in map_now["regions"] if r["visited"]}
        self.assertEqual(set(visited), {"RU-MOW"})
        self.assertEqual(visited["RU-MOW"]["color"], "#188569")
        self.assertEqual(visited["RU-MOW"]["first_visit"], "2025-03-08")
        self.assertEqual([v["id"] for v in map_now["timeline"]],
                         [custom["id"], landmark["id"]])
        self.assertEqual(len(self.call("GET", "/map", params={"until": "2025-03-08"})
                             ["timeline"]), 1)
        self.assertEqual(self.call("GET", "/map", params={"until": "2024-12-31"})
                         ["timeline"], [])
        self.call("GET", "/map", params={"until": "not-a-date"}, expected=422)
        opened = {stamp["place"]["place_id"]: stamp["opened_on"]
                  for stamp in self.call("GET", "/passport")}
        self.assertEqual(opened["RU-MOW"], "2025-03-08")
        self.assertEqual(opened["landmark:red-square"], "2025-03-09")
        self.assertEqual(opened["city:7700000000000"], "2025-03-09")
        history = next(c for c in self.call("GET", "/collections") if c["key"] == "history")
        self.assertIn("landmark:red-square", history["visited_ids"])
        self.assertTrue(
            next(a for a in self.call("GET", "/achievements") if a["key"] == "first")["unlocked"]
        )

    def test_password_change_with_confirmation(self):
        session = self.register("pwd_change_user")
        email = session["user"]["email"]
        self.client.headers.pop("Authorization", None)
        self.call("POST", "/auth/password/change/code", 401)
        self.call(
            "POST",
            "/auth/password/change",
            401,
            json={
                "current_password": "Test-pass-25",
                "new_password": "New-pass-25",
                "code": "123456",
            },
        )
        self.use(session)
        self.call(
            "POST",
            "/auth/password/change",
            400,
            json={
                "current_password": "Test-pass-25",
                "new_password": "New-pass-25",
                "code": "123456",
            },
        )
        # Неверный текущий пароль не расходует код.
        code = self.action_code("/auth/password/change/code")
        self.mail.assert_called_with(email, "password_change", code)
        self.call(
            "POST",
            "/auth/password/change",
            401,
            json={
                "current_password": "Wrong-pass-25",
                "new_password": "New-pass-25",
                "code": code,
            },
        )
        self.call(
            "POST",
            "/auth/password/change",
            400,
            json={
                "current_password": "Test-pass-25",
                "new_password": "New-pass-25",
                "code": f"{(int(code) + 1) % 1000000:06}",
            },
        )
        # Код восстановления с другим назначением не подходит для смены пароля.
        recovery = self.code(email, "password")
        self.call(
            "POST",
            "/auth/password/change",
            400,
            json={
                "current_password": "Test-pass-25",
                "new_password": "New-pass-25",
                "code": recovery,
            },
        )
        changed = self.call(
            "POST",
            "/auth/password/change",
            json={
                "current_password": "Test-pass-25",
                "new_password": "New-pass-25",
                "code": code,
            },
        )
        self.assertNotEqual(changed["access_token"], session["access_token"])
        self.use(session)
        self.call("GET", "/auth/me", 401)
        self.use(changed)
        self.assertEqual(self.call("GET", "/auth/me")["email"], email)
        self.call(
            "POST",
            "/auth/password/change",
            400,
            json={
                "current_password": "New-pass-25",
                "new_password": "Other-pass-25",
                "code": code,
            },
        )
        self.call(
            "POST",
            "/auth/login",
            401,
            json={"email": email, "password": "Test-pass-25"},
        )
        fresh = self.call(
            "POST",
            "/auth/login",
            json={"email": email, "password": "New-pass-25"},
        )
        self.assertEqual(fresh["user"]["id"], session["user"]["id"])

    def test_profile_editing_avatar_email_and_deletion(self):
        session = self.register("profile_user")
        email = session["user"]["email"]
        me = self.call("GET", "/auth/me")
        self.assertIsNone(me["display_name"])
        self.assertIsNone(me["bio"])
        self.assertIsNone(me["home_region_code"])
        self.assertFalse(me["has_avatar"])

        updated = self.call(
            "PATCH",
            "/auth/me",
            json={
                "display_name": "Иван",
                "bio": "Люблю горы",
                "home_region_code": "RU-MOW",
            },
        )
        self.assertEqual(updated["display_name"], "Иван")
        self.assertEqual(updated["bio"], "Люблю горы")
        self.assertEqual(updated["home_region_code"], "RU-MOW")
        self.call("PATCH", "/auth/me", json={"home_region_code": "NOPE"}, expected=422)
        self.call("PATCH", "/auth/me", json={"display_name": "   "}, expected=422)
        self.call("PATCH", "/auth/me", json={"gender": "m"}, expected=422)
        cleared = self.call("PATCH", "/auth/me", json={"bio": None, "display_name": None})
        self.assertIsNone(cleared["bio"])
        self.assertIsNone(cleared["display_name"])

        self.call("PUT", "/auth/me/avatar", 422, files={"file": ("bad.png", b"bad")})
        picture_bytes = picture()
        uploaded = self.call(
            "PUT",
            "/auth/me/avatar",
            200,
            files={"file": ("avatar.jpg", picture_bytes, "image/jpeg")},
        )
        self.assertTrue(uploaded["has_avatar"])
        avatar = self.client.get(API + "/auth/me/avatar")
        self.assertEqual(avatar.status_code, 200)
        self.assertEqual(avatar.headers["content-type"], "image/jpeg")
        self.assertEqual(avatar.headers["cache-control"], "private, no-store")
        self.assertFalse(Image.open(BytesIO(avatar.content)).getexif())
        self.call("DELETE", "/auth/me/avatar", 204)
        self.assertFalse(self.call("GET", "/auth/me")["has_avatar"])
        self.call("GET", "/auth/me/avatar", 404)

        taken = self.register("email_taken")
        self.use(session)
        self.call(
            "POST",
            "/auth/email/change/code",
            409,
            json={"new_email": taken["user"]["email"]},
        )
        self.call(
            "POST",
            "/auth/email/change/code",
            422,
            json={"new_email": email},
        )
        new_email = "profile_user_new@example.org"
        code = self.action_code(
            "/auth/email/change/code", json={"new_email": new_email}
        )
        self.mail.assert_called_with(new_email, "email_change", code)
        self.call(
            "POST",
            "/auth/email/change",
            401,
            json={
                "new_email": new_email,
                "password": "Wrong-pass-25",
                "code": code,
            },
        )
        self.call(
            "POST",
            "/auth/email/change",
            400,
            json={
                "new_email": new_email,
                "password": "Test-pass-25",
                "code": f"{(int(code) + 1) % 1000000:06}",
            },
        )
        changed = self.call(
            "POST",
            "/auth/email/change",
            json={
                "new_email": new_email,
                "password": "Test-pass-25",
                "code": code,
            },
        )
        self.assertEqual(changed["email"], new_email)
        self.assertEqual(self.call("GET", "/auth/me")["email"], new_email)
        self.call(
            "POST",
            "/auth/login",
            401,
            json={"email": email, "password": "Test-pass-25"},
        )
        self.call(
            "POST",
            "/auth/login",
            json={"email": new_email, "password": "Test-pass-25"},
        )

        # Удаление аккаунта по коду с последующим освобождением почты.
        delete_code = self.action_code("/auth/delete/code")
        self.call("DELETE", "/auth/me", 400, json={"code": "000000"})
        self.call(
            "DELETE",
            "/auth/me",
            401,
            json={"password": "Wrong-pass-25"},
        )
        self.call("DELETE", "/auth/me", 204, json={"code": delete_code})
        self.call("GET", "/auth/me", 401)
        self.call(
            "POST",
            "/auth/login",
            401,
            json={"email": new_email, "password": "Test-pass-25"},
        )
        self.register("profile_user")  # Старая почта снова свободна.
        self.client.headers.pop("Authorization", None)
        self.call("POST", "/auth/delete/code", 401)

    def test_session_management(self):
        first = self.register("sessions_user")
        email = first["user"]["email"]
        second = self.call(
            "POST",
            "/auth/login",
            json={"email": email, "password": "Test-pass-25"},
            headers={"User-Agent": "SecondBrowser/1.0"},
        )
        self.use(first)
        sessions = self.call("GET", "/auth/sessions")
        self.assertEqual(len(sessions), 2)
        self.assertEqual(sum(item["current"] for item in sessions), 1)
        current = next(item for item in sessions if item["current"])
        other = next(item for item in sessions if not item["current"])
        self.assertIsNotNone(current["last_used_at"])
        self.assertIsNotNone(other["expires_at"])
        self.assertEqual(other["user_agent"], "SecondBrowser/1.0")

        self.call("POST", "/auth/logout/current", 204)
        self.call("GET", "/auth/me", 401)
        self.use(second)
        active = self.call("GET", "/auth/sessions")
        self.assertEqual(len(active), 1)
        self.assertTrue(active[0]["current"])
        second_session_id = active[0]["id"]

        self.register("sessions_other")
        self.call("DELETE", f"/auth/sessions/{second_session_id}", 404)
        self.use(second)
        self.assertEqual(self.call("GET", "/auth/me")["email"], email)
        self.call("DELETE", f"/auth/sessions/{second_session_id}", 204)
        self.call("GET", "/auth/me", 401)
        self.use(self.call(
            "POST",
            "/auth/login",
            json={"email": "sessions_other@example.org", "password": "Test-pass-25"},
        ))
        self.call("DELETE", "/auth/sessions/999999", 404)

        third = self.call(
            "POST",
            "/auth/login",
            json={"email": "sessions_other@example.org", "password": "Test-pass-25"},
        )
        fourth = self.call(
            "POST",
            "/auth/login",
            json={"email": "sessions_other@example.org", "password": "Test-pass-25"},
        )
        self.use(third)
        self.call("POST", "/auth/logout", 204)
        self.use(third)
        self.call("GET", "/auth/me", 401)
        self.use(fourth)
        self.call("GET", "/auth/me", 401)
        self.call("GET", "/auth/sessions", 401)

    def test_persistent_achievements_and_seen(self):
        self.register("achievements_user")
        items = self.call("GET", "/achievements")
        self.assertEqual(len(items), 7)
        self.assertTrue(all(not item["unlocked"] for item in items))
        self.assertTrue(all(item["unlocked_at"] is None for item in items))
        self.assertTrue(all(not item["seen"] for item in items))
        self.assertEqual(
            self.call("GET", "/achievements/summary"),
            {"unlocked": 0, "total": 7, "unseen": 0},
        )
        visit = self.call(
            "POST",
            "/visits",
            201,
            json={
                "location": {"place_id": "landmark:red-square"},
                "visited_on": "2025-02-01",
            },
        )
        items = self.call("GET", "/achievements")
        first = next(item for item in items if item["key"] == "first")
        self.assertTrue(first["unlocked"])
        self.assertIsNotNone(first["unlocked_at"])
        self.assertFalse(first["seen"])
        unlocked_at = first["unlocked_at"]
        self.assertEqual(
            self.call("GET", "/achievements/summary"),
            {"unlocked": 1, "total": 7, "unseen": 1},
        )
        self.assertEqual(
            next(item for item in self.call("GET", "/achievements") if item["key"] == "first")[
                "unlocked_at"
            ],
            unlocked_at,
        )
        self.call("POST", "/achievements/seen", 422, json={"keys": ["unknown"]})
        self.call("POST", "/achievements/seen", 204, json={"keys": ["first"]})
        self.assertTrue(
            next(item for item in self.call("GET", "/achievements") if item["key"] == "first")[
                "seen"
            ]
        )
        self.assertEqual(
            self.call("GET", "/achievements/summary"),
            {"unlocked": 1, "total": 7, "unseen": 0},
        )

        # Достижение остаётся полученным после удаления посещения.
        self.call("DELETE", f"/visits/{visit['id']}", 204)
        items = self.call("GET", "/achievements")
        first = next(item for item in items if item["key"] == "first")
        self.assertTrue(first["unlocked"])
        self.assertEqual(first["current"], 0)
        self.assertEqual(first["unlocked_at"], unlocked_at)

        # Второе достижение и отметка всех просмотренными.
        for landmark in (
            "landmark:moscow-kremlin",
            "landmark:hermitage",
            "landmark:kizhi",
        ):
            self.call(
                "POST",
                "/visits",
                201,
                json={
                    "location": {"place_id": landmark},
                    "visited_on": "2025-02-02",
                },
            )
        items = {item["key"]: item for item in self.call("GET", "/achievements")}
        self.assertTrue(items["landmarks"]["unlocked"])
        self.assertFalse(items["landmarks"]["seen"])
        self.call("POST", "/achievements/seen", 204, json={})
        self.assertEqual(
            self.call("GET", "/achievements/summary"),
            {"unlocked": 2, "total": 7, "unseen": 0},
        )

    def test_mailing_only_to_current_subscribers(self):
        from telegram_bot import Mailing, deliver_mailing, subscribers

        async def audience():
            return await subscribers().values_list("id", "email")

        self.register("mail_default")
        self.call("GET", "/settings")
        subscriber = self.register("mail_yes")
        self.call("PATCH", "/settings", json={"email_notifications": True})
        self.call("PATCH", "/settings", json={"map_theme": "dark"})
        tg = self.call("POST", "/auth/telegram", json=telegram_data(50001))
        self.use(tg)
        self.call("PATCH", "/settings", json={"email_notifications": True})
        self.register("mail_unsubscribe")
        self.call("PATCH", "/settings", json={"email_notifications": True})
        recipients = self.client.portal.call(audience)
        self.assertEqual({email for _, email in recipients}, {
            "mail_yes@example.org", "mail_unsubscribe@example.org",
        })
        self.call("PATCH", "/settings", json={"email_notifications": False})
        draft = Mailing("test", 0, "Новости", "Привет", recipients)
        with patch("telegram_bot.MailService.send_notice") as send:
            self.assertEqual(self.client.portal.call(deliver_mailing, draft), (1, 1, 0))
            send.assert_called_once()
            self.assertEqual(send.call_args.args[0], subscriber["user"]["email"])
            send.side_effect = OSError()
            self.assertEqual(self.client.portal.call(deliver_mailing, draft), (0, 1, 1))

    def test_settings_summary_and_export(self):
        self.register("settings_user")
        settings = self.call("GET", "/settings")
        self.assertEqual(
            settings,
            {
                "language": "ru",
                "map_theme": "system",
                "email_notifications": False,
                "private_profile": False,
            },
        )
        for theme in ("light", "system"):
            self.call("PATCH", "/settings", json={"map_theme": theme})
            self.assertEqual(self.call("GET", "/settings")["map_theme"], theme)
        changed = self.call(
            "PATCH",
            "/settings",
            json={"map_theme": "dark", "email_notifications": False},
        )
        self.assertEqual(changed["map_theme"], "dark")
        self.assertFalse(changed["email_notifications"])
        self.call("PATCH", "/settings", json={"map_theme": "neon"}, expected=422)
        self.call("PATCH", "/settings", json={"language": None}, expected=422)

        summary = self.call("GET", "/profile/summary")
        self.assertEqual(summary["user"]["email"], "settings_user@example.org")
        self.assertEqual(summary["stats"]["visits"], 0)
        self.assertEqual(summary["achievements"]["total"], 7)
        self.assertEqual(summary["collections"]["total"], 5)

        trip = self.call("POST", "/trips", 201, json={"title": "Поездка"})
        visit = self.call(
            "POST",
            "/visits",
            201,
            json={
                "location": {"place_id": "landmark:red-square"},
                "visited_on": "2025-01-01",
                "trip_id": trip["id"],
            },
        )
        photo = self.call(
            "POST", "/photos", 201, files={"file": ("exp.jpg", picture(False))}
        )
        exported = self.call("GET", "/profile/export")
        self.assertEqual(exported["user"]["email"], "settings_user@example.org")
        self.assertEqual(exported["settings"]["map_theme"], "dark")
        self.assertEqual([item["id"] for item in exported["visits"]], [visit["id"]])
        self.assertEqual([item["id"] for item in exported["trips"]], [trip["id"]])
        self.assertEqual([item["id"] for item in exported["photos"]], [photo["id"]])
        summary = self.call("GET", "/profile/summary")
        self.assertEqual(summary["achievements"]["unlocked"], 1)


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
            self.assertIn("012345", message.get_body(preferencelist=("plain",)).get_content())
            registration_html = message.get_body(preferencelist=("html",)).get_content()
            self.assertIn("Подтвердите регистрацию", registration_html)
            MailService.send_code("demo@example.org", "password", "654321")
            recovery_path = next(item for item in Path(directory).glob("*.eml") if item != path)
            recovery = BytesParser(policy=policy.default).parsebytes(recovery_path.read_bytes())
            recovery_html = recovery.get_body(preferencelist=("html",)).get_content()
            self.assertIn("Восстановление пароля", recovery_html)
            self.assertIn("654321", recovery_html)
            with patch.object(config, "MODE", "PROD"), self.assertRaises(HTTPException):
                MailService.send_code("demo@example.org", "register", "999999")

    def test_code_emails(self):
        from src.service.mail_service import MailService

        with (
            patch.object(config, "MODE", "PROD"),
            patch.object(MailService, "_deliver") as deliver,
        ):
            for purpose in confirmation.PURPOSE_REQUIRES_EXISTING_USER:
                with self.subTest(purpose=purpose):
                    deliver.reset_mock()
                    MailService.send_code("demo@example.org", purpose, "012345")
                    deliver.assert_called_once()
                    message = BytesParser(policy=policy.default).parsebytes(
                        deliver.call_args.args[0].as_bytes()
                    )
                    plain = message.get_body(preferencelist=("plain",)).get_content()
                    html = message.get_body(preferencelist=("html",)).get_content()
                    self.assertIn("Пунктир", message["Subject"])
                    self.assertIn("Пунктир", html)
                    self.assertIn("background-color:#111a3a", html)
                    self.assertNotIn("cid:", html)
                    for body in (plain, html):
                        self.assertEqual(body.count("012345"), 1)
                        self.assertIn("10 минут", body)
                        self.assertIn("Никому не сообщайте", body)

    def test_smtp_none_security_and_sender(self):
        from unittest.mock import MagicMock

        from src.service.mail_service import MailService

        client = MagicMock()
        with (
            patch.object(config, "SMTP_HOST", "mail.testdomain.com"),
            patch.object(config, "SMTP_PORT", 25),
            patch.object(config, "SMTP_SECURITY", "none"),
            patch.object(config, "SMTP_USER", "noreply@testdomain.com"),
            patch.object(config, "SMTP_PASSWORD", "secret"),
            patch.object(config, "SMTP_FROM", "noreply@testdomain.com"),
            patch("src.service.mail_service.smtplib.SMTP", return_value=client) as smtp,
        ):
            MailService.send_notice("user@example.org", "Проверка", "SMTP работает")

        smtp.assert_called_once_with("mail.testdomain.com", 25, timeout=10)
        client.starttls.assert_not_called()
        client.login.assert_called_once_with("noreply@testdomain.com", "secret")
        message = client.send_message.call_args.args[0]
        self.assertEqual(message["From"], "noreply@testdomain.com")
        self.assertEqual(message["To"], "user@example.org")
        self.assertIn("SMTP работает", message.get_body(preferencelist=("plain",)).get_content())
        html = message.get_body(preferencelist=("html",)).get_content()
        self.assertIn("SMTP работает", html)
        self.assertNotIn("Код действует", html)
