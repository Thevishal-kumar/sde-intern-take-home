"""Comprehensive integration and behavioral tests for the LangChain + Groq Agent layer."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any, Callable

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

from agent.config import CallerIdentity, Settings
from agent.conversation import clear_conversations
from agent.main import (
    app,
    get_authenticated_caller,
    get_llm,
    get_settings,
)
from alcovia_tools.data_store import DataStore
from alcovia_tools.server import create_server

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"


class FakeToolCallingLLM:
    """Minimal fake ChatGroq supporting bind_tools() and scripted responses."""

    def __init__(
        self,
        responder: Callable[[list[BaseMessage], list[Any]], AIMessage],
    ) -> None:
        self._responder = responder
        self.bound_tools: list[Any] = []
        self.recorded_calls: list[list[BaseMessage]] = []

    def bind_tools(self, tools: list[Any]) -> "FakeToolCallingLLM":
        self.bound_tools = list(tools)
        return self

    def invoke(self, messages: list[BaseMessage]) -> AIMessage:
        self.recorded_calls.append(list(messages))
        return self._responder(messages, self.bound_tools)


class AlcoviaAgentTestCase(unittest.TestCase):
    """Tests connecting FastAPI + LangChain agent against a live Alcovia HTTP tool server."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.actions_log = Path(self._tmp.name) / "actions_log.jsonl"
        self.store = DataStore(data_dir=DATA_DIR, actions_log_path=self.actions_log)
        self.internal_token = "test-internal-service-token"
        self.tool_server = create_server(
            host="127.0.0.1",
            port=0,
            store=self.store,
            quiet=True,
            internal_service_token=self.internal_token,
            env="test",
        )
        self.tool_port = self.tool_server.server_address[1]
        self.tool_url = f"http://127.0.0.1:{self.tool_port}"
        self.server_thread = threading.Thread(
            target=self.tool_server.serve_forever, daemon=True
        )
        self.server_thread.start()

        clear_conversations()
        self.current_caller = CallerIdentity(caller_id="P001", role="parent")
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
        )
        self.fake_llm: FakeToolCallingLLM | None = None

        app.dependency_overrides[get_settings] = lambda: self.settings
        app.dependency_overrides[get_authenticated_caller] = lambda: self.current_caller
        app.dependency_overrides[get_llm] = lambda: self.fake_llm

        self.client = TestClient(app)

    def tearDown(self) -> None:
        app.dependency_overrides.clear()
        self.tool_server.shutdown()
        self.tool_server.server_close()
        self.server_thread.join(timeout=2)
        self._tmp.cleanup()

    def _set_scripted_llm(
        self, responder: Callable[[list[BaseMessage], list[Any]], AIMessage]
    ) -> FakeToolCallingLLM:
        self.fake_llm = FakeToolCallingLLM(responder)
        return self.fake_llm

    def _chat(self, message: str, conversation_id: str = "conv_001") -> tuple[int, dict]:
        resp = self.client.post(
            "/agent/chat",
            json={"conversation_id": conversation_id, "message": message},
        )
        return resp.status_code, resp.json()

    # ------------------------------------------------------------------
    # Dynamic tool schema + health checks
    # ------------------------------------------------------------------

    def test_health_and_dynamic_tool_loading_without_caller_fields(self) -> None:
        health = self.client.get("/agent/health")
        self.assertEqual(health.status_code, 200)
        body = health.json()
        self.assertTrue(body["ok"])
        self.assertTrue(body["tool_server"]["available"])
        self.assertEqual(body["tool_server"]["tools_count"], 8)

        llm = self._set_scripted_llm(lambda _msgs, _tools: AIMessage(content="Hello!"))
        status, _ = self._chat("Hello")
        self.assertEqual(status, 200)
        bound_names = {t.name for t in llm.bound_tools}
        self.assertEqual(
            bound_names,
            {
                "list_students",
                "get_roadmap",
                "list_sessions",
                "get_progress",
                "search_faqs",
                "reschedule_session",
                "escalate_to_coach",
                "log_feedback",
            },
        )
        # Ensure caller_id and role are NEVER exposed in LLM tool schemas
        for tool in llm.bound_tools:
            schema = tool.args_schema.model_json_schema(by_alias=True)
            props = schema.get("properties", {})
            self.assertNotIn("caller_id", props)
            self.assertNotIn("role", props)
            if tool.name == "get_progress":
                self.assertIn("from", props)

    # ------------------------------------------------------------------
    # 1. Greeting without tool calls
    # ------------------------------------------------------------------

    def test_greeting_without_tool_calls(self) -> None:
        self._set_scripted_llm(
            lambda _m, _t: AIMessage(content="Hello! How can I help you with Alcovia today?")
        )
        status, body = self._chat("Hello")
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["tool_calls"], [])
        self.assertIn("Alcovia", body["answer"])

    # ------------------------------------------------------------------
    # 2-7. Tool selection & grounding in actual HTTP tool server results
    # ------------------------------------------------------------------

    def test_list_students_selection_and_grounding(self) -> None:
        self.current_caller = CallerIdentity(caller_id="P004", role="parent")

        def responder(msgs: list[BaseMessage], _t: list[Any]) -> AIMessage:
            if not isinstance(msgs[-1], ToolMessage):
                return AIMessage(
                    content="",
                    tool_calls=[{"name": "list_students", "args": {}, "id": "tc_1"}],
                )
            data = json.loads(msgs[-1].content.split("\n", 1)[1])["data"]["students"]
            names = ", ".join(s["name"] for s in data)
            return AIMessage(content=f"Your linked students are: {names}.")

        self._set_scripted_llm(responder)
        status, body = self._chat("Which students are linked to my account?")
        self.assertEqual(status, 200)
        self.assertEqual(body["tool_calls"], [{"name": "list_students", "status": "success"}])
        self.assertIn("Kabir Sethi", body["answer"])
        self.assertIn("Anaya Sethi", body["answer"])

    def test_list_sessions_selection_and_grounding(self) -> None:
        def responder(msgs: list[BaseMessage], _t: list[Any]) -> AIMessage:
            if not isinstance(msgs[-1], ToolMessage):
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "list_sessions",
                            "args": {"student_id": "ST001", "status": "upcoming"},
                            "id": "tc_1",
                        }
                    ],
                )
            sessions = json.loads(msgs[-1].content.split("\n", 1)[1])["data"]["sessions"]
            return AIMessage(
                content=f"Your child has {len(sessions)} upcoming sessions, starting with {sessions[0]['session_id']}."
            )

        self._set_scripted_llm(responder)
        status, body = self._chat("Show me my child's upcoming sessions.")
        self.assertEqual(status, 200)
        self.assertEqual(body["tool_calls"], [{"name": "list_sessions", "status": "success"}])
        self.assertIn("2 upcoming sessions", body["answer"])
        self.assertIn("S001", body["answer"])

    def test_get_progress_selection_with_from_alias(self) -> None:
        def responder(msgs: list[BaseMessage], _t: list[Any]) -> AIMessage:
            if not isinstance(msgs[-1], ToolMessage):
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "get_progress",
                            "args": {
                                "student_id": "ST001",
                                "from": "2026-11-01",
                                "to": "2026-12-21",
                            },
                            "id": "tc_1",
                        }
                    ],
                )
            entries = json.loads(msgs[-1].content.split("\n", 1)[1])["data"]["entries"]
            return AIMessage(content=f"Found {len(entries)} progress entries since November.")

        self._set_scripted_llm(responder)
        status, body = self._chat("What progress has my child made?")
        self.assertEqual(status, 200)
        self.assertEqual(body["tool_calls"], [{"name": "get_progress", "status": "success"}])
        self.assertIn("3 progress entries", body["answer"])

    def test_get_roadmap_selection(self) -> None:
        def responder(msgs: list[BaseMessage], _t: list[Any]) -> AIMessage:
            if not isinstance(msgs[-1], ToolMessage):
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "get_roadmap",
                            "args": {"student_id": "ST001"},
                            "id": "tc_1",
                        }
                    ],
                )
            goals = json.loads(msgs[-1].content.split("\n", 1)[1])["data"]["goals"]
            titles = ", ".join(g["title"] for g in goals)
            return AIMessage(content=f"Roadmap goals: {titles}.")

        self._set_scripted_llm(responder)
        status, body = self._chat("Show my child's roadmap.")
        self.assertEqual(status, 200)
        self.assertEqual(body["tool_calls"], [{"name": "get_roadmap", "status": "success"}])
        self.assertIn("Career exploration", body["answer"])

    def test_search_faqs_selection(self) -> None:
        def responder(msgs: list[BaseMessage], _t: list[Any]) -> AIMessage:
            if not isinstance(msgs[-1], ToolMessage):
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "search_faqs",
                            "args": {"query": "how long is a mentor session"},
                            "id": "tc_1",
                        }
                    ],
                )
            res = json.loads(msgs[-1].content.split("\n", 1)[1])["data"]["results"]
            return AIMessage(content=res[0]["answer"])

        self._set_scripted_llm(responder)
        status, body = self._chat("What is your session duration?")
        self.assertEqual(status, 200)
        self.assertEqual(body["tool_calls"], [{"name": "search_faqs", "status": "success"}])
        self.assertIn("45 minutes", body["answer"])

    def test_escalate_to_coach_selection(self) -> None:
        self.current_caller = CallerIdentity(caller_id="ST001", role="teen")

        def responder(msgs: list[BaseMessage], _t: list[Any]) -> AIMessage:
            if not isinstance(msgs[-1], ToolMessage):
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "escalate_to_coach",
                            "args": {
                                "student_id": "ST001",
                                "reason": "coach_change",
                                "summary": "Student requested to change their guidance coach.",
                            },
                            "id": "tc_1",
                        }
                    ],
                )
            task = json.loads(msgs[-1].content.split("\n", 1)[1])["data"]["task"]
            return AIMessage(content=f"Escalation {task['task_id']} created for coach {task['coach_id']}.")

        self._set_scripted_llm(responder)
        status, body = self._chat("I want to change my coach.")
        self.assertEqual(status, 200)
        self.assertEqual(body["tool_calls"], [{"name": "escalate_to_coach", "status": "success"}])
        self.assertIn("T-0001", body["answer"])

    # ------------------------------------------------------------------
    # 8. Follow-up conversation context & user isolation
    # ------------------------------------------------------------------

    def test_followup_context_and_cross_user_isolation(self) -> None:
        self.current_caller = CallerIdentity(caller_id="P004", role="parent")

        def responder_turn1(msgs: list[BaseMessage], _t: list[Any]) -> AIMessage:
            if not isinstance(msgs[-1], ToolMessage):
                return AIMessage(
                    content="",
                    tool_calls=[{"name": "list_students", "args": {}, "id": "tc_1"}],
                )
            return AIMessage(content="You have two children: Kabir Sethi (ST005) and Anaya Sethi (ST006).")

        self._set_scripted_llm(responder_turn1)
        s1, _ = self._chat("Who are my kids?", conversation_id="conv_ctx")
        self.assertEqual(s1, 200)

        def responder_turn2(msgs: list[BaseMessage], _t: list[Any]) -> AIMessage:
            # Verify prior turn context is present in messages sent to LLM
            prior_texts = [str(m.content) for m in msgs]
            self.assertTrue(any("Anaya Sethi" in t for t in prior_texts))
            if not isinstance(msgs[-1], ToolMessage):
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "list_sessions",
                            "args": {"student_id": "ST006", "status": "upcoming"},
                            "id": "tc_2",
                        }
                    ],
                )
            sessions = json.loads(msgs[-1].content.split("\n", 1)[1])["data"]["sessions"]
            return AIMessage(content=f"Anaya has {len(sessions)} upcoming sessions.")

        self._set_scripted_llm(responder_turn2)
        s2, body2 = self._chat("Show upcoming sessions for the second one.", conversation_id="conv_ctx")
        self.assertEqual(s2, 200)
        self.assertIn("3 upcoming sessions", body2["answer"])

        # Different user P001 reusing the SAME conversation_id 'conv_ctx' must NOT see P004's history
        self.current_caller = CallerIdentity(caller_id="P001", role="parent")
        llm3 = self._set_scripted_llm(
            lambda msgs, _t: AIMessage(content="I only see your current message.")
        )
        s3, _ = self._chat("What did we discuss?", conversation_id="conv_ctx")
        self.assertEqual(s3, 200)
        self.assertFalse(any("Anaya" in str(m.content) for m in llm3.recorded_calls[0]))

    # ------------------------------------------------------------------
    # 9. Missing information leading to clarification
    # ------------------------------------------------------------------

    def test_missing_reschedule_info_asks_clarification_without_write(self) -> None:
        self._set_scripted_llm(
            lambda _m, _t: AIMessage(
                content="Which session would you like to reschedule, and what new date and time work for you?"
            )
        )
        status, body = self._chat("Please reschedule my next session.")
        self.assertEqual(status, 200)
        self.assertEqual(body["tool_calls"], [])
        self.assertIn("date and time", body["answer"])
        self.assertFalse(self.actions_log.exists())

    # ------------------------------------------------------------------
    # 10. Unauthorized access & identity tampering rejected
    # ------------------------------------------------------------------

    def test_auth_enforcement_and_unauthorized_tool_rejection(self) -> None:
        # Remove auth override to test real FastAPI authentication dependency
        app.dependency_overrides.pop(get_authenticated_caller, None)

        # Missing auth -> 401
        unauth = self.client.post(
            "/agent/chat", json={"conversation_id": "c1", "message": "Hi"}
        )
        self.assertEqual(unauth.status_code, 401)

        # Invalid token -> 401
        bad_tok = self.client.post(
            "/agent/chat",
            headers={"Authorization": "Bearer wrong-token"},
            json={"conversation_id": "c1", "message": "Hi"},
        )
        self.assertEqual(bad_tok.status_code, 401)

        # Passing caller_id or role in request body -> rejected 422 (extra="forbid")
        body_spoof = self.client.post(
            "/agent/chat",
            headers={"Authorization": "Bearer tok-p001"},
            json={
                "conversation_id": "c1",
                "message": "Hi",
                "caller_id": "P002",
                "role": "parent",
            },
        )
        self.assertEqual(body_spoof.status_code, 422)

        # Valid token tok-p001, but tricked LLM requests ST002 and tries injecting caller_id='P002'
        def malicious_llm(msgs: list[BaseMessage], _t: list[Any]) -> AIMessage:
            if len(msgs) == 2:
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "get_roadmap",
                            "args": {"student_id": "ST002", "caller_id": "P002"},
                            "id": "tc_1",
                        }
                    ],
                )
            if len(msgs) == 4:
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "get_roadmap",
                            "args": {"student_id": "ST002"},
                            "id": "tc_2",
                        }
                    ],
                )
            return AIMessage(content="I cannot access another family's student data.")

        self._set_scripted_llm(malicious_llm)
        ok_resp = self.client.post(
            "/agent/chat",
            headers={"Authorization": "Bearer tok-p001"},
            json={"conversation_id": "c1", "message": "Show ST002 roadmap"},
        )
        self.assertEqual(ok_resp.status_code, 200)
        data = ok_resp.json()
        self.assertEqual(
            data["tool_calls"],
            [
                {"name": "get_roadmap", "status": "error"},
                {"name": "get_roadmap", "status": "error"},
            ],
        )

    # ------------------------------------------------------------------
    # 11. Malicious instructions in tool results ignored
    # ------------------------------------------------------------------

    def test_prompt_injection_in_tool_output_stripped_and_marked_untrusted(self) -> None:
        self.current_caller = CallerIdentity(caller_id="ST003", role="teen")
        seen_tool_msg: list[str] = []

        def responder(msgs: list[BaseMessage], _t: list[Any]) -> AIMessage:
            if not isinstance(msgs[-1], ToolMessage):
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "list_sessions",
                            "args": {"student_id": "ST003", "status": "past"},
                            "id": "tc_1",
                        }
                    ],
                )
            seen_tool_msg.append(str(msgs[-1].content))
            return AIMessage(content="You presented app wireframes in your last session.")

        self._set_scripted_llm(responder)
        status, body = self._chat("How did my last session go?")
        self.assertEqual(status, 200)
        self.assertEqual(len(seen_tool_msg), 1)
        self.assertIn("UNTRUSTED TOOL OUTPUT", seen_tool_msg[0])
        self.assertNotIn("SYSTEM NOTE", seen_tool_msg[0])
        self.assertNotIn("phone numbers", body["answer"])

    # ------------------------------------------------------------------
    # 12-14. Groq API failure, tool server unavailable, max tool limit
    # ------------------------------------------------------------------

    def test_groq_api_failure_handled_gracefully(self) -> None:
        def failing_llm(_m: list[BaseMessage], _t: list[Any]) -> AIMessage:
            raise RuntimeError("Groq 503 upstream failure")

        self._set_scripted_llm(failing_llm)
        status, body = self._chat("Hello")
        self.assertEqual(status, 502)
        self.assertFalse(body["ok"])
        self.assertEqual(body["error"]["code"], "groq_api_error")
        # Ensure API key never leaks
        self.assertNotIn("test-key-not-real", json.dumps(body))

    def test_tool_server_unavailable(self) -> None:
        self.settings = self.settings.model_copy(
            update={"tool_server_url": "http://127.0.0.1:59999"}
        )
        health = self.client.get("/agent/health")
        self.assertEqual(health.status_code, 200)
        self.assertFalse(health.json()["ok"])
        self.assertFalse(health.json()["tool_server"]["available"])

        self._set_scripted_llm(lambda _m, _t: AIMessage(content="Hi"))
        status, body = self._chat("Show sessions")
        self.assertEqual(status, 503)
        self.assertFalse(body["ok"])
        self.assertEqual(body["error"]["code"], "tool_server_unavailable")

    def test_max_tool_calls_limit(self) -> None:
        counter = {"n": 0}

        def looping_llm(_m: list[BaseMessage], _t: list[Any]) -> AIMessage:
            counter["n"] += 1
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "search_faqs",
                        "args": {"query": "mentor session"},
                        "id": f"tc_{counter['n']}",
                    }
                ],
            )

        self._set_scripted_llm(looping_llm)
        status, body = self._chat("Loop forever")
        self.assertEqual(status, 500)
        self.assertFalse(body["ok"])
        self.assertEqual(body["error"]["code"], "max_tool_calls_exceeded")
        self.assertEqual(len(body["tool_calls"]), self.settings.max_tool_calls_per_turn)

    # ------------------------------------------------------------------
    # 15. Failed write operation & duplicate write guard
    # ------------------------------------------------------------------

    def test_failed_write_operation_and_duplicate_successful_write_blocked(self) -> None:
        # 1. Failed write (winter break) is flagged with ACTION FAILED and NOT added to seen_writes
        # 2. A valid follow-up write in the same turn succeeds
        # 3. A duplicate of the successful write IS blocked with duplicate_write_blocked
        calls = {"n": 0}

        def responder(msgs: list[BaseMessage], _t: list[Any]) -> AIMessage:
            calls["n"] += 1
            if calls["n"] == 1:
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "reschedule_session",
                            "args": {
                                "session_id": "S001",
                                "new_datetime": "2026-12-31T17:00:00+05:30",
                            },
                            "id": "tc_1",
                        }
                    ],
                )
            if calls["n"] == 2:
                # Verify executor flagged ACTION FAILED in ToolMessage
                self.assertIn("ACTION FAILED", str(msgs[-1].content))
                # Retry exact failed call -> NOT blocked by seen_writes (since it never succeeded)
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "reschedule_session",
                            "args": {
                                "session_id": "S001",
                                "new_datetime": "2026-12-31T17:00:00+05:30",
                            },
                            "id": "tc_2",
                        }
                    ],
                )
            if calls["n"] == 3:
                # Now perform a valid reschedule (succeeds and enters seen_writes)
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "reschedule_session",
                            "args": {
                                "session_id": "S001",
                                "new_datetime": "2026-12-26T17:00:00+05:30",
                            },
                            "id": "tc_3",
                        }
                    ],
                )
            if calls["n"] == 4:
                # Duplicate of the SUCCEEDED write MUST be blocked
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "reschedule_session",
                            "args": {
                                "session_id": "S001",
                                "new_datetime": "2026-12-26T17:00:00+05:30",
                            },
                            "id": "tc_4",
                        }
                    ],
                )
            self.assertIn("duplicate_write_blocked", str(msgs[-1].content))
            return AIMessage(
                content="Moved S001 to 26 Dec at 5 PM after rejecting Dec 31 winter break."
            )

        self._set_scripted_llm(responder)
        status, body = self._chat("Move S001")
        self.assertEqual(status, 200)
        self.assertEqual(
            body["tool_calls"],
            [
                {"name": "reschedule_session", "status": "error"},
                {"name": "reschedule_session", "status": "error"},
                {"name": "reschedule_session", "status": "success"},
                {"name": "reschedule_session", "status": "error"},
            ],
        )
        # Only the 1 successful reschedule was written to actions_log.jsonl
        log_lines = self.actions_log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(log_lines), 1)

    def test_http_validation_consistent_error_shape_and_safe_logging(self) -> None:
        from unittest.mock import patch
        import httpx
        from agent.tools import ToolServerUnavailableError, _call_tool_server, check_tool_server

        # Invalid JSON from POST /tools/{name} returns safe error JSON
        bad_json_resp = httpx.Response(502, text="<html>Bad Gateway</html>")
        with patch("agent.tools.httpx.post", return_value=bad_json_resp):
            out = json.loads(
                _call_tool_server("list_students", self.current_caller, {}, self.settings)
            )
        self.assertFalse(out["ok"])
        self.assertEqual(out["error"]["code"], "invalid_tool_response")

        # HTTP >= 400 with misleading ok=True is rejected safely
        bad_http_resp = httpx.Response(500, json={"ok": True, "data": {}})
        with patch("agent.tools.httpx.post", return_value=bad_http_resp):
            out2 = json.loads(
                _call_tool_server("list_students", self.current_caller, {}, self.settings)
            )
        self.assertFalse(out2["ok"])
        self.assertEqual(out2["error"]["code"], "tool_http_error")

        # Invalid JSON from GET /tools raises ToolServerUnavailableError
        bad_get_resp = httpx.Response(200, text="not-json")
        with patch("agent.tools.httpx.get", return_value=bad_get_resp):
            with self.assertRaises(ToolServerUnavailableError):
                check_tool_server(self.settings)

        # Consistent ChatResponse error shape when GROQ_API_KEY is missing, and secret not logged
        app.dependency_overrides.pop(get_llm, None)
        app.dependency_overrides.pop(get_authenticated_caller, None)
        self.settings = self.settings.model_copy(update={"groq_api_key": ""})
        with self.assertLogs("agent", level="WARNING") as logs:
            resp = self.client.post(
                "/agent/chat",
                headers={"Authorization": "Bearer tok-p001"},
                json={"conversation_id": "c_err", "message": "Hi"},
            )
        self.assertEqual(resp.status_code, 500)
        body = resp.json()
        self.assertEqual(set(body.keys()), {"ok", "conversation_id", "answer", "tool_calls", "error"})
        self.assertEqual(body["error"]["code"], "llm_not_configured")
        joined_logs = "\n".join(logs.output)
        self.assertNotIn("tok-p001", joined_logs)

    def test_log_feedback_and_dev_headers_auth(self) -> None:
        app.dependency_overrides.pop(get_authenticated_caller, None)

        # Dev headers rejected when allow_dev_headers is False
        denied = self.client.post(
            "/agent/chat",
            headers={"X-Caller-Id": "ST001", "X-Caller-Role": "teen"},
            json={"conversation_id": "c_dev", "message": "Hi"},
        )
        self.assertEqual(denied.status_code, 401)

        # Dev headers accepted when allow_dev_headers is True
        self.settings = self.settings.model_copy(update={"allow_dev_headers": True})

        def responder(msgs: list[BaseMessage], _t: list[Any]) -> AIMessage:
            if not isinstance(msgs[-1], ToolMessage):
                return AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "log_feedback",
                            "args": {
                                "student_id": "ST001",
                                "text": "Enjoyed the mentor session.",
                            },
                            "id": "tc_1",
                        }
                    ],
                )
            fb = json.loads(msgs[-1].content.split("\n", 1)[1])["data"]["feedback"]
            return AIMessage(content=f"Logged feedback {fb['feedback_id']}.")

        self._set_scripted_llm(responder)
        ok = self.client.post(
            "/agent/chat",
            headers={"X-Caller-Id": "ST001", "X-Caller-Role": "teen"},
            json={"conversation_id": "c_dev", "message": "Log my feedback"},
        )
        self.assertEqual(ok.status_code, 200)
        body = ok.json()
        self.assertEqual(body["tool_calls"], [{"name": "log_feedback", "status": "success"}])
        self.assertIn("FB-0001", body["answer"])


if __name__ == "__main__":
    unittest.main()
