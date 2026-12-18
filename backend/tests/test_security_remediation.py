"""Security regression tests for AUTH-05 (internal Tool Server auth & gateway)."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from agent.config import CallerIdentity, Settings, load_settings
from agent.conversation import clear_conversations
from agent.main import app, get_llm, get_settings
from agent.tools import ToolServerUnavailableError, check_tool_server
from alcovia_tools.data_store import DataStore
from alcovia_tools.server import create_server, make_handler

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"


class SecurityRemediationAuth05TestCase(unittest.TestCase):
    """Verify AUTH-05 internal service authentication, /reset lockdown, and agent gateway."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.actions_log = Path(self._tmp.name) / "actions_log.jsonl"
        self.store = DataStore(data_dir=DATA_DIR, actions_log_path=self.actions_log)
        self.internal_token = "super-secret-internal-token-9981"
        self.tool_server = create_server(
            host="127.0.0.1",
            port=0,
            store=self.store,
            quiet=True,
            internal_service_token=self.internal_token,
            env="test",
            allow_reset=True,
        )
        self.tool_port = self.tool_server.server_address[1]
        self.tool_url = f"http://127.0.0.1:{self.tool_port}"
        self.tool_thread = threading.Thread(
            target=self.tool_server.serve_forever, daemon=True
        )
        self.tool_thread.start()

        clear_conversations()
        self.settings = Settings(
            env="test",
            groq_api_key="test-key-not-real",
            groq_model="openai/gpt-oss-120b",
            tool_server_url=self.tool_url,
            internal_service_token=self.internal_token,
            max_tool_calls_per_turn=4,
            auth_tokens={
                "tok-p001": CallerIdentity(caller_id="P001", role="parent"),
                "tok-p004": CallerIdentity(caller_id="P004", role="parent"),
                "tok-st001": CallerIdentity(caller_id="ST001", role="teen"),
                "tok-c01": CallerIdentity(caller_id="C01", role="coach"),
            },
            allow_dev_headers=False,
        )
        self.fake_llm = None
        app.dependency_overrides.clear()
        app.dependency_overrides[get_settings] = lambda: self.settings
        app.dependency_overrides[get_llm] = lambda: self.fake_llm
        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.tool_server.shutdown()
        self.tool_server.server_close()
        self.tool_thread.join(timeout=2)
        self._tmp.cleanup()

    def _raw_tool_request(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        headers: dict[str, str] | None = None,
        base_url: str | None = None,
    ) -> tuple[int, dict]:
        url = f"{base_url or self.tool_url}{path}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req_headers = dict(headers or {})
        if body is not None:
            req_headers.setdefault("Content-Type", "application/json")
        req = Request(url, data=data, method=method, headers=req_headers)
        try:
            with urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except HTTPError as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    # 1. Tool request without internal secret is rejected
    def test_01_tool_request_without_internal_secret_rejected(self) -> None:
        get_status, get_body = self._raw_tool_request("GET", "/tools")
        self.assertEqual(get_status, 401)
        self.assertFalse(get_body["ok"])
        self.assertEqual(get_body["error"]["code"], "unauthorized")

        post_status, post_body = self._raw_tool_request(
            "POST",
            "/tools/list_students",
            body={"caller_id": "P001", "role": "parent", "args": {}},
        )
        self.assertEqual(post_status, 401)
        self.assertFalse(post_body["ok"])
        self.assertEqual(post_body["error"]["code"], "unauthorized")

        # Minimal public health endpoint exposes no sensitive data or schemas
        h_status, h_body = self._raw_tool_request("GET", "/health")
        self.assertEqual(h_status, 200)
        self.assertEqual(h_body, {"ok": True, "service": "alcovia-tools"})

    # 2. Tool request with incorrect secret is rejected
    def test_02_tool_request_with_incorrect_secret_rejected(self) -> None:
        bad_headers = {"X-Internal-Service-Token": "wrong-secret-value"}
        get_status, get_body = self._raw_tool_request(
            "GET", "/tools", headers=bad_headers
        )
        self.assertEqual(get_status, 401)
        self.assertEqual(get_body["error"]["code"], "unauthorized")

        post_status, post_body = self._raw_tool_request(
            "POST",
            "/tools/list_students",
            body={"caller_id": "C01", "role": "coach", "args": {}},
            headers=bad_headers,
        )
        self.assertEqual(post_status, 401)
        self.assertEqual(post_body["error"]["code"], "unauthorized")

    # 3. Tool request with valid secret reaches normal authorization
    def test_03_tool_request_with_valid_secret_reaches_normal_authorization(self) -> None:
        good_headers = {"X-Internal-Service-Token": self.internal_token}
        st, tools_body = self._raw_tool_request("GET", "/tools", headers=good_headers)
        self.assertEqual(st, 200)
        self.assertEqual(len(tools_body["tools"]), 8)

        st_ok, st_body = self._raw_tool_request(
            "POST",
            "/tools/list_students",
            body={"caller_id": "ST001", "role": "teen", "args": {}},
            headers=good_headers,
        )
        self.assertEqual(st_ok, 200)
        self.assertTrue(st_body["ok"])
        self.assertEqual([s["student_id"] for s in st_body["data"]["students"]], ["ST001"])

        st_unk, unk_body = self._raw_tool_request(
            "POST",
            "/tools/list_students",
            body={"caller_id": "P999", "role": "parent", "args": {}},
            headers=good_headers,
        )
        self.assertEqual(st_unk, 200)
        self.assertFalse(unk_body["ok"])
        self.assertEqual(unk_body["error"]["code"], "forbidden")

    # 4. Spoofed parent identity cannot access unrelated students
    def test_04_spoofed_parent_identity_cannot_access_unrelated_students(self) -> None:
        # Unauthenticated gateway call rejected
        r_unauth = self.client.post(
            "/agent/tools/list_students", json={"args": {}}
        )
        self.assertEqual(r_unauth.status_code, 401)

        # Dev header spoofing rejected when allow_dev_headers=False
        r_dev_off = self.client.post(
            "/agent/tools/get_roadmap",
            headers={"X-Caller-Id": "P004", "X-Caller-Role": "parent"},
            json={"args": {"student_id": "ST005"}},
        )
        self.assertEqual(r_dev_off.status_code, 401)

        # Body injection rejected with 422
        r_inject = self.client.post(
            "/agent/tools/get_roadmap",
            headers={"Authorization": "Bearer tok-p001"},
            json={"caller_id": "P004", "role": "parent", "args": {"student_id": "ST005"}},
        )
        self.assertEqual(r_inject.status_code, 422)

        # Header spoofing ignored when Bearer token resolves P001
        r_spoof = self.client.post(
            "/agent/tools/get_roadmap",
            headers={
                "Authorization": "Bearer tok-p001",
                "X-Caller-Id": "P004",
                "X-Caller-Role": "parent",
            },
            json={"args": {"student_id": "ST005"}},
        )
        self.assertEqual(r_spoof.status_code, 200)
        body = r_spoof.json()
        self.assertFalse(body["ok"])
        self.assertEqual(body["error"]["code"], "forbidden")

    # 5. Spoofed coach identity cannot access unassigned students
    def test_05_spoofed_coach_identity_cannot_access_unassigned_students(self) -> None:
        # Coach C01 attempts to read C02's student ST003 while spoofing header C02
        r_spoof = self.client.post(
            "/agent/tools/get_roadmap",
            headers={
                "Authorization": "Bearer tok-c01",
                "X-Caller-Id": "C02",
                "X-Caller-Role": "coach",
            },
            json={"args": {"student_id": "ST003"}},
        )
        self.assertEqual(r_spoof.status_code, 200)
        self.assertFalse(r_spoof.json()["ok"])
        self.assertEqual(r_spoof.json()["error"]["code"], "forbidden")

        # Coach C01 can still read assigned student ST001
        r_ok = self.client.post(
            "/agent/tools/get_roadmap",
            headers={"Authorization": "Bearer tok-c01"},
            json={"args": {"student_id": "ST001"}},
        )
        self.assertEqual(r_ok.status_code, 200)
        self.assertTrue(r_ok.json()["ok"])

    # 6. Missing internal secret fails closed in production configuration
    def test_06_missing_internal_secret_fails_closed_in_production(self) -> None:
        with self.assertRaises(RuntimeError):
            create_server(
                host="127.0.0.1",
                port=0,
                store=self.store,
                quiet=True,
                internal_service_token="",
                env="production",
            )

        with patch.dict(os.environ, {}, clear=True):
            prod_settings = load_settings()
            self.assertEqual(prod_settings.env, "production")
            self.assertEqual(prod_settings.internal_service_token, "")
            with self.assertRaises(ToolServerUnavailableError):
                check_tool_server(prod_settings)

        # Even if handler is constructed directly without a token, all protected routes fail closed (401)
        handler_cls = make_handler(
            self.store, quiet=True, internal_service_token="", allow_reset=False
        )
        bare_server = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
        bare_port = bare_server.server_address[1]
        bare_thread = threading.Thread(target=bare_server.serve_forever, daemon=True)
        bare_thread.start()
        try:
            bare_url = f"http://127.0.0.1:{bare_port}"
            st1, b1 = self._raw_tool_request("GET", "/tools", base_url=bare_url)
            st2, b2 = self._raw_tool_request(
                "POST",
                "/tools/list_students",
                body={"caller_id": "P001", "role": "parent", "args": {}},
                base_url=bare_url,
            )
            self.assertEqual(st1, 401)
            self.assertEqual(st2, 401)
            self.assertEqual(b1["error"]["code"], "unauthorized")
            self.assertEqual(b2["error"]["code"], "unauthorized")
        finally:
            bare_server.shutdown()
            bare_server.server_close()
            bare_thread.join(timeout=2)

        # Agent gateway fails closed (503) when production settings omit internal_service_token
        self.settings = self.settings.model_copy(
            update={"env": "production", "internal_service_token": ""}
        )
        r_gw = self.client.post(
            "/agent/tools/list_students",
            headers={"Authorization": "Bearer tok-p001"},
            json={"args": {}},
        )
        self.assertEqual(r_gw.status_code, 503)
        self.assertEqual(r_gw.json()["error"]["code"], "tool_auth_not_configured")

    # 7. /reset rejects unauthorized requests
    def test_07_reset_rejects_unauthorized_requests(self) -> None:
        st_missing, body_missing = self._raw_tool_request("POST", "/reset", body={})
        self.assertEqual(st_missing, 401)
        self.assertEqual(body_missing["error"]["code"], "unauthorized")

        st_wrong, body_wrong = self._raw_tool_request(
            "POST",
            "/reset",
            body={},
            headers={"X-Internal-Service-Token": "incorrect"},
        )
        self.assertEqual(st_wrong, 401)
        self.assertEqual(body_wrong["error"]["code"], "unauthorized")

    # 8. /reset is disabled outside permitted development/test mode
    def test_08_reset_disabled_outside_dev_test_mode(self) -> None:
        prod_server = create_server(
            host="127.0.0.1",
            port=0,
            store=self.store,
            quiet=True,
            internal_service_token=self.internal_token,
            env="production",
            allow_reset=True,  # Must still remain disabled in production
        )
        prod_port = prod_server.server_address[1]
        prod_thread = threading.Thread(target=prod_server.serve_forever, daemon=True)
        prod_thread.start()
        try:
            st, body = self._raw_tool_request(
                "POST",
                "/reset",
                body={},
                headers={"X-Internal-Service-Token": self.internal_token},
                base_url=f"http://127.0.0.1:{prod_port}",
            )
            self.assertEqual(st, 403)
            self.assertFalse(body["ok"])
            self.assertEqual(body["error"]["code"], "forbidden")
        finally:
            prod_server.shutdown()
            prod_server.server_close()
            prod_thread.join(timeout=2)

    # 9. Agent Server sends the internal secret to Tool Server
    def test_09_agent_server_sends_internal_secret_to_tool_server(self) -> None:
        captured_headers: list[tuple[str, str]] = []

        class InspectHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):  # noqa: A002
                return

            def do_GET(self):  # noqa: N802
                captured_headers.append(
                    ("GET", self.headers.get("X-Internal-Service-Token", ""))
                )
                raw = json.dumps({"tools": [{"name": "list_students"}]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_POST(self):  # noqa: N802
                captured_headers.append(
                    ("POST", self.headers.get("X-Internal-Service-Token", ""))
                )
                length = int(self.headers.get("Content-Length", "0"))
                _ = self.rfile.read(length)
                raw = json.dumps(
                    {"ok": True, "data": {"students": [{"student_id": "ST001"}]}}
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        probe = ThreadingHTTPServer(("127.0.0.1", 0), InspectHandler)
        probe_port = probe.server_address[1]
        probe_thread = threading.Thread(target=probe.serve_forever, daemon=True)
        probe_thread.start()
        try:
            self.settings = self.settings.model_copy(
                update={"tool_server_url": f"http://127.0.0.1:{probe_port}"}
            )

            class GreetLLM:
                def bind_tools(self, _tools):
                    return self

                def invoke(self, _msgs):
                    return AIMessage(content="Hello!")

            self.fake_llm = GreetLLM()
            r_health = self.client.get("/agent/health")
            r_tool = self.client.post(
                "/agent/tools/list_students",
                headers={"Authorization": "Bearer tok-p001"},
                json={"args": {}},
            )
            r_chat = self.client.post(
                "/agent/chat",
                headers={"Authorization": "Bearer tok-p001"},
                json={"conversation_id": "sec_c1", "message": "Hi"},
            )
            self.assertEqual(r_health.status_code, 200)
            self.assertEqual(r_tool.status_code, 200)
            self.assertEqual(r_chat.status_code, 200)
            self.assertGreaterEqual(len(captured_headers), 3)
            for method, tok in captured_headers:
                self.assertEqual(
                    tok,
                    self.internal_token,
                    f"{method} request missed expected X-Internal-Service-Token",
                )
        finally:
            probe.shutdown()
            probe.server_close()
            probe_thread.join(timeout=2)

    # 10. Secret never appears in logs or API responses
    def test_10_secret_never_appears_in_logs_or_api_responses(self) -> None:
        self.assertNotIn(self.internal_token, repr(self.settings))

        with self.assertLogs("agent", level="WARNING") as logs:
            r_health = self.client.get("/agent/health")
            r_bad_auth = self.client.post(
                "/agent/tools/list_students",
                headers={"Authorization": "Bearer invalid-tok"},
                json={"args": {}},
            )
            r_bad_tool = self.client.post(
                "/agent/tools/list_students",
                headers={"Authorization": "Bearer tok-p001"},
                json={"args": {"student_id": "ST005"}},
            )
            # Also force a missing-secret failure log on a production copy
            self.settings = self.settings.model_copy(
                update={"env": "production", "internal_service_token": ""}
            )
            r_no_sec = self.client.post(
                "/agent/tools/list_students",
                headers={"Authorization": "Bearer tok-p001"},
                json={"args": {}},
            )

        self.assertEqual(r_bad_auth.status_code, 401)
        self.assertEqual(r_no_sec.status_code, 503)

        all_text = "\n".join(
            [
                *logs.output,
                r_health.text,
                r_bad_auth.text,
                r_bad_tool.text,
                r_no_sec.text,
            ]
        )
        self.assertNotIn(self.internal_token, all_text)

    # Backend admin rejection (supports FE-06 backend verification)
    def test_11_backend_rejects_unauthenticated_or_admin_role(self) -> None:
        self.settings = self.settings.model_copy(update={"allow_dev_headers": True})
        r_admin_me = self.client.get(
            "/agent/me",
            headers={"X-Caller-Id": "ADMIN", "X-Caller-Role": "admin"},
        )
        self.assertEqual(r_admin_me.status_code, 401)

        r_admin_tool = self.client.post(
            "/agent/tools/list_students",
            headers={"X-Caller-Id": "ADMIN", "X-Caller-Role": "admin"},
            json={"args": {}},
        )
        self.assertEqual(r_admin_tool.status_code, 401)

        st, body = self._raw_tool_request(
            "POST",
            "/tools/list_students",
            body={"caller_id": "ADMIN", "role": "admin", "args": {}},
            headers={"X-Internal-Service-Token": self.internal_token},
        )
        self.assertEqual(st, 200)
        self.assertFalse(body["ok"])
        self.assertEqual(body["error"]["code"], "invalid_request")

    def test_12_cors_allowlist_and_render_launcher_fail_closed(self) -> None:
        r_root = self.client.get("/")
        r_head = self.client.head("/")
        self.assertEqual(r_root.status_code, 200)
        self.assertEqual(r_head.status_code, 200)
        self.assertTrue(r_root.json()["ok"])

        r_ok = self.client.options(
            "/agent/health",
            headers={
                "Origin": "http://127.0.0.1:5173",
                "Access-Control-Request-Method": "GET",
            },
        )
        self.assertEqual(r_ok.status_code, 200)
        self.assertEqual(
            r_ok.headers.get("access-control-allow-origin"),
            "http://127.0.0.1:5173",
        )

        r_bad = self.client.options(
            "/agent/health",
            headers={
                "Origin": "https://untrusted.example.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        self.assertNotIn("access-control-allow-origin", r_bad.headers)

        import start_services

        with (
            patch("start_services._load_env_files"),
            patch.dict(os.environ, {"ALCOVIA_ENV": "production"}, clear=True),
        ):
            with self.assertRaises(RuntimeError):
                start_services.main()
