"""Auth unit tests plus opt-in HTTP/persistence checks on disposable PostgreSQL."""

import io
import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import bcrypt
from fastapi.testclient import TestClient
from jose import jwt
from pydantic import ValidationError
from sqlalchemy import create_engine, delete, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.auth.service import token_hash
from app.core.config import settings
from app.core.security import create_access_token, get_password_hash, verify_password
from app.database import Base, get_db
from app.main import app
from app.manage_users import main as manage_users
from app.models import (
    AuthSession,
    AuthThrottle,
    Player,
    RefreshToken,
    Team,
    User,
    UserFavoritePlayer,
)
from app.schemas.user import UserCreate

PASSWORD = "a long baseball passphrase"


class AuthUnitTests(unittest.TestCase):
    def test_signup_validation_and_normalization(self):
        user = UserCreate(username=" Fan_1 ", email=" FAN@example.com ", password=PASSWORD)
        self.assertEqual(user.username, "fan_1")
        self.assertEqual(user.email, "fan@example.com")
        for fields in (
            {"username": "ab"},
            {"password": "short"},
            {"is_admin": True},
            {"username": "fan@email"},
        ):
            with self.assertRaises(ValidationError):
                UserCreate(
                    **(
                        {"username": "fan", "email": "fan@example.com", "password": PASSWORD}
                        | fields
                    )
                )

    def test_hashes_and_access_claims(self):
        hashed = get_password_hash(PASSWORD)
        self.assertTrue(hashed.startswith("$argon2id$"))
        self.assertTrue(verify_password(PASSWORD, hashed))
        self.assertFalse(verify_password("incorrect", hashed))
        token = create_access_token({"sub": str(uuid.uuid4()), "sid": str(uuid.uuid4())})
        claims = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
        self.assertEqual(claims["exp"] - claims["iat"], 900)


@unittest.skipUnless(os.getenv("TEST_DATABASE_URL"), "Disposable PostgreSQL not configured")
class AuthPersistenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        url = make_url(os.environ["TEST_DATABASE_URL"])
        if (
            url.host not in {"localhost", "127.0.0.1"}
            or url.port != 55439
            or url.database != "ingestion_test"
        ):
            raise RuntimeError("Refusing non-disposable auth test database")
        cls.engine = create_engine(url)
        Base.metadata.create_all(cls.engine)

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()

    def setUp(self):
        with Session(self.engine) as db:
            for model in (RefreshToken, AuthSession, AuthThrottle, User):
                db.execute(delete(model))
            db.commit()

        def database():
            with Session(self.engine) as db:
                yield db

        app.dependency_overrides[get_db] = database
        self.client = TestClient(app, base_url="https://testserver")
        self.addCleanup(self.client.close)
        self.addCleanup(app.dependency_overrides.clear)

    def register(self, **fields):
        return self.client.post(
            "/auth/register",
            json={"username": "fan", "email": "fan@example.com", "password": PASSWORD} | fields,
        )

    def login(self, identifier="fan", password=PASSWORD, browser=False):
        return self.client.post(
            "/auth/browser/login" if browser else "/auth/login",
            data={"username": identifier, "password": password},
            headers=self.browser_headers() if browser else {},
        )

    def browser_headers(self):
        return {"Origin": "http://localhost:8081", "X-Diamond-CSRF": "1"}

    def me(self, token):
        return self.client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})

    def test_player_picker_and_signup_preferences(self):
        with Session(self.engine) as db:
            home = Team(name="Home", city="Test", abbreviation="FAV1", league="A", division="W")
            away = Team(name="Away", city="Test", abbreviation="FAV2", league="N", division="E")
            julio = Player(team=home, first_name="Julio", last_name="Rodríguez", position="CF")
            judge = Player(team=away, first_name="Aaron", last_name="Judge", position="RF")
            former = Player(
                team=home,
                first_name="Former",
                last_name="Regular",
                position="C",
                is_current_roster=False,
            )
            db.add_all([julio, judge, former])
            db.commit()
            home_id, away_id, julio_id, judge_id = home.id, away.id, julio.id, judge.id
            fixture_ids = [julio.id, judge.id, former.id]

        def cleanup_players():
            with Session(self.engine) as db:
                db.execute(delete(Player).where(Player.id.in_(fixture_ids)))
                db.execute(delete(Team).where(Team.id.in_([home_id, away_id])))
                db.commit()

        self.addCleanup(cleanup_players)
        grouped = self.client.get(
            "/players/recommendations", params={"team_id": str(home_id)}
        ).json()
        self.assertEqual([card["id"] for card in grouped["team"]], [str(julio_id)])
        self.assertIn(str(judge_id), [card["id"] for card in grouped["league"]])
        self.assertNotIn(str(julio_id), [card["id"] for card in grouped["league"]])
        self.assertEqual(self.client.get("/players/recommendations").json()["team"], [])
        matches = self.client.get("/players/search", params={"q": "Rodriguez"}).json()
        self.assertIn(str(julio_id), [card["id"] for card in matches])
        self.assertEqual(self.client.get("/players/search", params={"q": "%_"}).json(), [])

        picks = [
            {"player_id": str(julio_id), "source": "team"},
            {"player_id": str(judge_id), "source": "search"},
        ]
        for invalid in (
            [*picks, picks[0]],
            [*picks, {"player_id": str(uuid.uuid4()), "source": "league"}],
        ):
            self.assertEqual(self.register(favorite_players=invalid).status_code, 422)
        response = self.register(favorite_players=picks)
        self.assertEqual(response.status_code, 200)
        self.assertCountEqual(
            response.json()["favorite_player_ids"], [str(julio_id), str(judge_id)]
        )
        with Session(self.engine) as db:
            db.get(Player, julio_id).team_id = away_id
            db.commit()
            saved = db.get(UserFavoritePlayer, (uuid.UUID(response.json()["id"]), julio_id))
            self.assertEqual(saved.source, "team")
            self.assertIsNotNone(saved.created_at)
        profile = self.me(self.login().json()["access_token"]).json()
        self.assertCountEqual(profile["favorite_player_ids"], [str(julio_id), str(judge_id)])

    def test_registration_and_both_identifiers(self):
        self.assertEqual(self.register().status_code, 200)
        self.assertEqual(self.register(username="FAN").status_code, 400)
        self.assertEqual(self.register(username="other", email="FAN@example.com").status_code, 400)
        for identifier in ("FAN", " FAN@EXAMPLE.COM "):
            tokens = self.login(identifier).json()
            me = self.me(tokens["access_token"])
            self.assertEqual(me.status_code, 200)
            self.assertNotIn("hashed_password", me.json())
            self.assertNotIn("is_admin", me.json())

    def test_legacy_hash_upgrade_and_inactive_user(self):
        self.register()
        with Session(self.engine) as db:
            user = db.scalar(select(User))
            user.hashed_password = bcrypt.hashpw(b"old password", bcrypt.gensalt()).decode()
            db.commit()
        tokens = self.login(password="old password").json()
        with Session(self.engine) as db:
            user = db.scalar(select(User))
            self.assertTrue(user.hashed_password.startswith("$argon2id$"))
            user.is_active = False
            db.commit()
        self.assertEqual(self.me(tokens["access_token"]).status_code, 401)
        self.assertEqual(self.login(password="old password").status_code, 401)
        self.assertEqual(
            self.client.post(
                "/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
            ).status_code,
            401,
        )

    def test_refresh_replay_revokes_only_affected_session(self):
        self.register()
        first, other = self.login().json(), self.login().json()
        rotated = self.client.post("/auth/refresh", json={"refresh_token": first["refresh_token"]})
        self.assertEqual(rotated.status_code, 200)
        self.assertEqual(rotated.json()["session_expires_at"], first["session_expires_at"])
        self.assertEqual(
            self.client.post(
                "/auth/refresh", json={"refresh_token": first["refresh_token"]}
            ).status_code,
            401,
        )
        self.assertEqual(self.me(rotated.json()["access_token"]).status_code, 401)
        self.assertEqual(self.me(other["access_token"]).status_code, 200)
        with Session(self.engine) as db:
            self.assertIsNone(db.get(RefreshToken, first["refresh_token"]))

    def test_logout_and_expiration(self):
        self.register()
        tokens = self.login().json()
        for _ in range(2):
            self.assertEqual(
                self.client.post(
                    "/auth/logout", json={"refresh_token": tokens["refresh_token"]}
                ).status_code,
                204,
            )
        self.assertEqual(self.me(tokens["access_token"]).status_code, 401)
        tokens = self.login().json()
        claims = jwt.decode(tokens["access_token"], settings.secret_key, algorithms=["HS256"])
        expired = create_access_token(
            {"sub": claims["sub"], "sid": claims["sid"]}, timedelta(seconds=-5)
        )
        self.assertEqual(self.me(expired).status_code, 401)
        with Session(self.engine) as db:
            db.get(AuthSession, uuid.UUID(claims["sid"])).expires_at = datetime.now(
                timezone.utc
            ) - timedelta(seconds=1)
            db.commit()
        self.assertEqual(self.me(tokens["access_token"]).status_code, 401)
        self.assertEqual(
            self.client.post(
                "/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
            ).status_code,
            401,
        )

    def test_browser_cookie_csrf_and_transport_isolation(self):
        self.register()
        self.assertEqual(
            self.client.post(
                "/auth/browser/login", data={"username": "fan", "password": PASSWORD}
            ).status_code,
            403,
        )
        response = self.login(browser=True)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("refresh_token", response.json())
        for attribute in ("HttpOnly", "Secure", "SameSite=lax", "Path=/auth/browser"):
            self.assertIn(attribute, response.headers["set-cookie"])
        cookie = self.client.cookies.get("dm_refresh")
        self.assertEqual(
            self.client.post("/auth/refresh", json={"refresh_token": cookie}).status_code, 401
        )
        bad_headers = self.browser_headers() | {"Origin": "http://evil.example"}
        self.assertEqual(
            self.client.post("/auth/browser/refresh", headers=bad_headers).status_code, 403
        )
        self.assertEqual(
            self.client.post("/auth/browser/refresh", headers=self.browser_headers()).status_code,
            200,
        )
        self.assertEqual(
            self.client.post("/auth/browser/logout", headers=self.browser_headers()).status_code,
            204,
        )
        self.assertIsNone(self.client.cookies.get("dm_refresh"))
        self.assertEqual(self.me(response.json()["access_token"]).status_code, 401)

    def test_permissions_and_preferences(self):
        self.register()
        tokens = self.login().json()
        headers = {"Authorization": f"Bearer {tokens['access_token']}"}
        team_body = {
            "name": "Auth test",
            "city": "Test",
            "abbreviation": uuid.uuid4().hex[:5],
            "league": "AL",
            "division": "East",
        }
        self.assertEqual(self.client.post("/teams/", json=team_body).status_code, 401)
        self.assertEqual(
            self.client.post("/teams/", json=team_body, headers=headers).status_code, 403
        )
        with Session(self.engine) as db:
            db.scalar(select(User)).is_admin = True
            db.commit()
        team = self.client.post("/teams/", json=team_body, headers=headers)
        self.assertEqual(team.status_code, 200)
        try:
            result = self.client.patch(
                "/auth/me/preferences",
                json={"favorite_team_id": team.json()["id"]},
                headers=headers,
            )
            self.assertEqual(result.json()["favorite_team_id"], team.json()["id"])
            self.assertEqual(
                self.client.patch(
                    "/auth/me/preferences",
                    json={"favorite_team_id": str(uuid.uuid4())},
                    headers=headers,
                ).status_code,
                422,
            )
            self.assertEqual(
                self.client.patch(
                    "/auth/me/preferences",
                    json={"favorite_team_id": None, "is_admin": True},
                    headers=headers,
                ).status_code,
                422,
            )
            self.assertEqual(
                self.client.patch(
                    "/auth/me/preferences", json={"favorite_team_id": None}, headers=headers
                ).status_code,
                200,
            )
        finally:
            with Session(self.engine) as db:
                db.execute(delete(Team).where(Team.id == uuid.UUID(team.json()["id"])))
                db.commit()

    def test_throttling_and_concurrent_registration(self):
        with ThreadPoolExecutor(max_workers=2) as executor:
            statuses = list(executor.map(lambda _: self.register().status_code, range(2)))
        self.assertEqual(sorted(statuses), [200, 400])
        with patch.object(settings, "auth_login_identifier_limit", 2):
            self.assertEqual(self.login(password="wrong").status_code, 401)
            self.assertEqual(self.login(password="wrong").status_code, 401)
            result = self.login()
            self.assertEqual(result.status_code, 429)
            self.assertIn("retry-after", result.headers)

    def test_concurrent_refresh_has_one_winner_and_detects_reuse(self):
        self.register()
        tokens = self.login().json()
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(
                executor.map(
                    lambda _: self.client.post(
                        "/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
                    ),
                    range(2),
                )
            )
        self.assertEqual(sorted(r.status_code for r in results), [200, 401])
        winner = next(r.json() for r in results if r.status_code == 200)
        self.assertEqual(self.me(winner["access_token"]).status_code, 401)

    def test_successful_logins_share_account_limit_across_aliases_and_transports(self):
        self.register()
        with patch.object(settings, "auth_login_account_limit", 2):
            first = self.login().json()
            self.assertEqual(self.login("fan@example.com", browser=True).status_code, 200)
            blocked = self.login(" FAN ")
            self.assertEqual(blocked.status_code, 429)
            self.assertGreater(int(blocked.headers["retry-after"]), 0)
            with Session(self.engine) as db:
                self.assertEqual(db.scalar(select(func.count()).select_from(AuthSession)), 2)
                self.assertEqual(db.scalar(select(func.count()).select_from(RefreshToken)), 2)
                for row in db.scalars(select(AuthThrottle)):
                    row.window_start -= timedelta(hours=2)
                db.commit()
            self.assertEqual(self.login().status_code, 200)
            self.assertEqual(self.me(first["access_token"]).status_code, 200)

    def test_successful_logins_count_toward_identifier_and_ip_limits(self):
        self.register()
        self.register(username="second", email="second@example.com")
        with patch.object(settings, "auth_login_identifier_limit", 1):
            self.assertEqual(self.login().status_code, 200)
            self.assertEqual(self.login(" FAN ").status_code, 429)
        with patch.object(settings, "auth_login_ip_limit", 1):
            self.assertEqual(self.login("second").status_code, 429)
        with Session(self.engine) as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(AuthSession)), 1)

    def test_concurrent_alias_logins_cannot_exceed_account_limit(self):
        self.register()

        def sign_in(identifier):
            return self.client.post(
                "/auth/login",
                data={"username": identifier, "password": PASSWORD},
                headers={"x-test-ip": identifier},
            )

        with (
            patch.object(settings, "auth_login_account_limit", 1),
            patch("app.routers.auth.client_ip", lambda request: request.headers["x-test-ip"]),
            ThreadPoolExecutor(max_workers=2) as executor,
        ):
            responses = list(executor.map(sign_in, ["fan", "fan@example.com"]))
        self.assertEqual(sorted(response.status_code for response in responses), [200, 429])
        with Session(self.engine) as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(AuthSession)), 1)
            self.assertEqual(db.scalar(select(func.count()).select_from(RefreshToken)), 1)

    def test_failed_token_creation_rolls_back_session_and_issuance_counters(self):
        self.register()
        with (
            patch.object(settings, "auth_login_account_limit", 1),
            patch.object(settings, "auth_login_identifier_limit", 1),
            patch.object(settings, "auth_login_ip_limit", 1),
        ):
            with patch(
                "app.auth.service.issue_tokens", side_effect=RuntimeError("Issuance failed")
            ):
                with self.assertRaisesRegex(RuntimeError, "Issuance failed"):
                    self.login()
            self.assertEqual(self.login().status_code, 200)
        with Session(self.engine) as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(AuthSession)), 1)
            self.assertEqual(db.scalar(select(func.count()).select_from(RefreshToken)), 1)

    def test_refresh_account_limit_preserves_cookie_and_replay_detection(self):
        self.register()
        native = self.login().json()
        browser = self.login(browser=True).json()
        cookie = self.client.cookies.get("dm_refresh")
        with patch.object(settings, "auth_refresh_account_limit", 1):
            rotated = self.client.post(
                "/auth/refresh", json={"refresh_token": native["refresh_token"]}
            )
            self.assertEqual(rotated.status_code, 200)
            blocked = self.client.post("/auth/browser/refresh", headers=self.browser_headers())
            self.assertEqual(blocked.status_code, 429)
            self.assertIn("retry-after", blocked.headers)
            self.assertNotIn("set-cookie", blocked.headers)
            self.assertEqual(self.client.cookies.get("dm_refresh"), cookie)
            with Session(self.engine) as db:
                self.assertIsNone(db.get(RefreshToken, token_hash(cookie)).consumed_at)
                self.assertEqual(db.scalar(select(func.count()).select_from(RefreshToken)), 3)
            # Exhausted quotas must not hide reuse or prevent logout.
            self.assertEqual(
                self.client.post(
                    "/auth/refresh", json={"refresh_token": native["refresh_token"]}
                ).status_code,
                401,
            )
            self.assertEqual(self.me(rotated.json()["access_token"]).status_code, 401)
            self.assertEqual(self.me(browser["access_token"]).status_code, 200)
            with Session(self.engine) as db:
                for row in db.scalars(select(AuthThrottle)):
                    row.window_start -= timedelta(hours=2)
                db.commit()
            self.assertEqual(
                self.client.post(
                    "/auth/browser/refresh", headers=self.browser_headers()
                ).status_code,
                200,
            )
            self.assertEqual(
                self.client.post(
                    "/auth/browser/logout", headers=self.browser_headers()
                ).status_code,
                204,
            )

    def test_refresh_session_limit_does_not_consume_the_retry_token(self):
        self.register()
        first, second = self.login().json(), self.login().json()
        with patch.object(settings, "auth_refresh_session_limit", 1):
            rotated = self.client.post(
                "/auth/refresh", json={"refresh_token": first["refresh_token"]}
            ).json()
            body = {"refresh_token": rotated["refresh_token"]}
            self.assertEqual(self.client.post("/auth/refresh", json=body).status_code, 429)
            self.assertEqual(
                self.client.post(
                    "/auth/refresh", json={"refresh_token": second["refresh_token"]}
                ).status_code,
                200,
            )
            with Session(self.engine) as db:
                self.assertIsNone(
                    db.get(RefreshToken, token_hash(rotated["refresh_token"])).consumed_at
                )
                for row in db.scalars(select(AuthThrottle)):
                    row.window_start -= timedelta(hours=2)
                db.commit()
            self.assertEqual(self.client.post("/auth/refresh", json=body).status_code, 200)

    def test_refresh_ip_limit_applies_across_accounts(self):
        self.register()
        self.register(username="second", email="second@example.com")
        first, second = self.login().json(), self.login("second").json()
        with patch.object(settings, "auth_refresh_ip_limit", 1):
            self.assertEqual(
                self.client.post(
                    "/auth/refresh", json={"refresh_token": first["refresh_token"]}
                ).status_code,
                200,
            )
            self.assertEqual(
                self.client.post(
                    "/auth/refresh", json={"refresh_token": second["refresh_token"]}
                ).status_code,
                429,
            )
            self.assertEqual(
                self.client.post(
                    "/auth/logout", json={"refresh_token": second["refresh_token"]}
                ).status_code,
                204,
            )

    def test_concurrent_sessions_cannot_exceed_account_refresh_limit(self):
        self.register()
        tokens = [self.login().json(), self.login().json()]
        with patch.object(settings, "auth_refresh_account_limit", 1):
            with ThreadPoolExecutor(max_workers=2) as executor:
                responses = list(
                    executor.map(
                        lambda token: self.client.post(
                            "/auth/refresh", json={"refresh_token": token["refresh_token"]}
                        ),
                        tokens,
                    )
                )
            self.assertEqual(sorted(response.status_code for response in responses), [200, 429])
        with Session(self.engine) as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(RefreshToken)), 3)

    def test_ip_registration_limits_and_window_expiration(self):
        self.register()
        with patch.object(settings, "auth_login_ip_limit", 1):
            self.assertEqual(self.login("missing", "wrong").status_code, 401)
            self.assertEqual(self.login("another", "wrong").status_code, 429)
            with Session(self.engine) as db:
                for row in db.scalars(select(AuthThrottle)):
                    row.window_start = datetime.now(timezone.utc) - timedelta(hours=2)
                db.commit()
            self.assertEqual(self.login().status_code, 200)
        with patch.object(settings, "auth_register_ip_limit", 1):
            self.assertEqual(
                self.register(username="fan2", email="two@example.com").status_code, 200
            )
            self.assertEqual(
                self.register(username="fan3", email="three@example.com").status_code, 429
            )

    def test_preferences_are_owned_by_the_authenticated_user(self):
        first = self.register().json()
        self.register(username="second", email="second@example.com")
        tokens = self.login("second").json()
        headers = {"Authorization": f"Bearer {tokens['access_token']}"}
        response = self.client.patch(
            "/auth/me/preferences",
            headers=headers,
            json={"favorite_team_id": None, "user_id": first["id"]},
        )
        self.assertEqual(response.status_code, 422)
        self.assertNotEqual(self.me(tokens["access_token"]).json()["id"], first["id"])

    def test_operator_role_and_cleanup_commands_preview_before_writing(self):
        user_id = self.register().json()["id"]
        tokens = self.login().json()
        claims = jwt.decode(tokens["access_token"], settings.secret_key, algorithms=["HS256"])

        def run(*arguments):
            with (
                patch("app.manage_users.SessionLocal", lambda: Session(self.engine)),
                patch("sys.argv", ["manage_users", *arguments]),
                redirect_stdout(io.StringIO()),
            ):
                manage_users()

        run("set-admin", user_id, "--enabled")
        with Session(self.engine) as db:
            self.assertFalse(db.get(User, uuid.UUID(user_id)).is_admin)
        run("set-admin", user_id, "--enabled", "--apply")
        with Session(self.engine) as db:
            self.assertTrue(db.get(User, uuid.UUID(user_id)).is_admin)
            db.get(AuthSession, uuid.UUID(claims["sid"])).expires_at = datetime.now(
                timezone.utc
            ) - timedelta(days=1)
            db.commit()
        run("cleanup")
        with Session(self.engine) as db:
            self.assertIsNotNone(db.get(AuthSession, uuid.UUID(claims["sid"])))
        run("cleanup", "--apply")
        with Session(self.engine) as db:
            self.assertIsNone(db.get(AuthSession, uuid.UUID(claims["sid"])))
            self.assertEqual(db.scalars(select(RefreshToken)).all(), [])
