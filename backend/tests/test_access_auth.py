"""Тесты опциональной защиты приватного демо (HttpOnly cookie + read-only совместимость)."""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent.parent))

import config
from api.auth import COOKIE_NAME, create_session_token, verify_session_token
from api_server import create_app


class TestAccessAuth(unittest.TestCase):
    def test_token_sign_and_verify(self) -> None:
        token = create_session_token("secret123", ttl_seconds=60)
        self.assertTrue(verify_session_token(token, "secret123"))
        self.assertFalse(verify_session_token(token, "wrong"))
        self.assertFalse(verify_session_token("invalid", "secret123"))
        expired = create_session_token("secret123", ttl_seconds=-10)
        self.assertFalse(verify_session_token(expired, "secret123"))

    def test_disabled_when_password_empty(self) -> None:
        with patch.dict(os.environ, {"BOOKWEAVER_ACCESS_PASSWORD": ""}, clear=False):
            client = TestClient(create_app())
            resp = client.get("/api/v1/auth/status")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json(), {"auth_required": False, "authenticated": True})
            proj = client.get("/api/v1/projects/")
            self.assertEqual(proj.status_code, 200)

    def test_login_cookie_and_read_only_compatibility(self) -> None:
        with patch.dict(os.environ, {"BOOKWEAVER_ACCESS_PASSWORD": "my-demo-pass"}, clear=False), \
             patch.object(config, "IS_READ_ONLY", True):
            client = TestClient(create_app())

            # Без cookie доступ к API закрыт
            self.assertEqual(client.get("/api/v1/projects/").status_code, 401)
            status = client.get("/api/v1/auth/status").json()
            self.assertEqual(status, {"auth_required": True, "authenticated": False})

            # Неверный пароль -> 401
            bad = client.post("/api/v1/auth/login", json={"password": "nope"})
            self.assertEqual(bad.status_code, 401)

            # Верный пароль -> 200 даже в READ_ONLY режиме, ставится HttpOnly cookie
            ok = client.post("/api/v1/auth/login", json={"password": "my-demo-pass"})
            self.assertEqual(ok.status_code, 200)
            self.assertEqual(ok.json(), {"auth_required": True, "authenticated": True})
            set_cookie = ok.headers.get("set-cookie", "").lower()
            self.assertIn(f"{COOKIE_NAME}=", set_cookie)
            self.assertIn("httponly", set_cookie)

            # После логина GET работает, а мутация в READ_ONLY всё ещё запрещена (403)
            self.assertEqual(client.get("/api/v1/projects/").status_code, 200)
            self.assertEqual(client.delete("/api/v1/projects/nonexistent").status_code, 403)

            # Logout сбрасывает сессию
            out = client.post("/api/v1/auth/logout")
            self.assertEqual(out.status_code, 200)
            self.assertEqual(client.get("/api/v1/projects/").status_code, 401)


if __name__ == "__main__":
    unittest.main()
