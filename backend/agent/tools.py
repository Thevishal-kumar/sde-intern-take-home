"""Simple LangChain @tool wrappers calling the Alcovia HTTP Tool Server."""

from __future__ import annotations

import json
import logging
from typing import Any, Literal, Optional

import httpx
from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, ConfigDict, Field

from .config import CallerIdentity, Settings

logger = logging.getLogger(__name__)

WRITE_TOOLS = frozenset({"reschedule_session", "escalate_to_coach", "log_feedback"})
INTERNAL_TOKEN_HEADER = "X-Internal-Service-Token"


class ToolServerUnavailableError(RuntimeError):
    """Raised when the Alcovia HTTP tool server cannot be reached."""


def _build_internal_headers(settings: Settings) -> dict[str, str]:
    """Return internal authentication headers for Agent -> Tool Server calls."""
    token = settings.internal_service_token.strip()
    if not token:
        raise ToolServerUnavailableError(
            "Internal service authentication token is not configured."
        )
    return {INTERNAL_TOKEN_HEADER: token}


def check_tool_server(settings: Settings) -> list[dict[str, Any]]:
    """Fetch GET /tools from the existing tool server to verify availability."""
    url = f"{settings.tool_server_url}/tools"
    headers = _build_internal_headers(settings)
    try:
        response = httpx.get(
            url,
            headers=headers,
            timeout=settings.tool_http_timeout_seconds,
        )
    except httpx.TimeoutException as exc:
        raise ToolServerUnavailableError(
            "Timed out connecting to Alcovia tool server."
        ) from exc
    except httpx.RequestError as exc:
        raise ToolServerUnavailableError(
            f"Alcovia tool server unavailable: {exc}"
        ) from exc

    if response.status_code != 200:
        logger.warning("Tool server GET /tools returned HTTP %s", response.status_code)
        raise ToolServerUnavailableError(
            f"Tool server GET /tools returned HTTP {response.status_code}."
        )

    try:
        data = response.json()
    except ValueError as exc:
        logger.warning("Tool server GET /tools returned invalid JSON")
        raise ToolServerUnavailableError("Tool server GET /tools returned invalid JSON.") from exc

    if not isinstance(data, dict):
        raise ToolServerUnavailableError("Tool server GET /tools returned unexpected JSON type.")

    tools = data.get("tools")
    if not isinstance(tools, list):
        raise ToolServerUnavailableError("Tool server GET /tools returned invalid data.")
    return tools


def call_tool_server_json(
    tool_name: str,
    caller: CallerIdentity,
    args: dict[str, Any],
    settings: Settings,
) -> dict[str, Any]:
    """Send a POST /tools/{tool_name} request with backend-authenticated caller context."""
    try:
        headers = _build_internal_headers(settings)
    except ToolServerUnavailableError:
        logger.warning("Tool '%s' blocked: internal service token missing", tool_name)
        return {
            "ok": False,
            "error": {
                "code": "tool_auth_not_configured",
                "message": "Internal service authentication is not configured.",
            },
        }

    url = f"{settings.tool_server_url}/tools/{tool_name}"
    # Remove None values so optional parameters stay omitted.
    clean_args = {k: v for k, v in args.items() if v is not None}
    payload = {
        "caller_id": caller.caller_id,
        "role": caller.role,
        "args": clean_args,
    }

    try:
        response = httpx.post(
            url,
            json=payload,
            headers=headers,
            timeout=settings.tool_http_timeout_seconds,
        )
    except httpx.TimeoutException:
        logger.warning("Tool '%s' request timed out", tool_name)
        return {
            "ok": False,
            "error": {
                "code": "tool_timeout",
                "message": f"Request to tool '{tool_name}' timed out.",
            },
        }
    except httpx.RequestError:
        logger.warning("Tool '%s' unreachable due to network error", tool_name)
        return {
            "ok": False,
            "error": {
                "code": "tool_server_unavailable",
                "message": "Alcovia tool server is currently unavailable.",
            },
        }

    try:
        parsed = response.json()
    except ValueError:
        logger.warning(
            "Tool '%s' returned invalid JSON (HTTP %s)", tool_name, response.status_code
        )
        return {
            "ok": False,
            "error": {
                "code": "invalid_tool_response",
                "message": f"Tool '{tool_name}' returned an invalid response (HTTP {response.status_code}).",
            },
        }

    if not isinstance(parsed, dict) or not isinstance(parsed.get("ok"), bool):
        logger.warning(
            "Tool '%s' returned unexpected JSON structure (HTTP %s)",
            tool_name,
            response.status_code,
        )
        return {
            "ok": False,
            "error": {
                "code": "invalid_tool_response",
                "message": f"Tool '{tool_name}' returned an unexpected response format.",
            },
        }

    if response.status_code >= 400 and parsed.get("ok") is True:
        logger.warning(
            "Tool '%s' returned HTTP %s with ok=True", tool_name, response.status_code
        )
        return {
            "ok": False,
            "error": {
                "code": "tool_http_error",
                "message": f"Tool '{tool_name}' failed with HTTP {response.status_code}.",
            },
        }

    if response.status_code >= 400:
        logger.warning("Tool '%s' returned HTTP %s", tool_name, response.status_code)

    return parsed


def _call_tool_server(
    tool_name: str,
    caller: CallerIdentity,
    args: dict[str, Any],
    settings: Settings,
) -> str:
    """Serialize tool server result for LangChain tool output."""
    return json.dumps(
        call_tool_server_json(tool_name, caller, args, settings),
        ensure_ascii=False,
    )


class GetProgressInput(BaseModel):
    """Input schema for get_progress ('from' is a Python keyword, so we alias it)."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    student_id: str = Field(..., description="Unique student ID, e.g. 'ST001'.")
    from_date: Optional[str] = Field(
        default=None,
        alias="from",
        description="Optional inclusive start date in YYYY-MM-DD format.",
    )
    to: Optional[str] = Field(
        default=None,
        description="Optional inclusive end date in YYYY-MM-DD format.",
    )


def create_tools(caller: CallerIdentity, settings: Settings) -> list[BaseTool]:
    """Create the 8 LangChain tools bound to the authenticated caller."""

    @tool
    def list_students(name: Optional[str] = None) -> str:
        """List students this caller can access, optionally filtered by a name substring."""
        return _call_tool_server("list_students", caller, {"name": name}, settings)

    @tool
    def get_roadmap(student_id: str) -> str:
        """Get a student's goals, milestones, due dates, and any roadmap warnings."""
        return _call_tool_server(
            "get_roadmap", caller, {"student_id": student_id}, settings
        )

    @tool
    def list_sessions(
        student_id: str,
        status: Optional[Literal["upcoming", "past"]] = None,
    ) -> str:
        """List a student's mentor sessions filtered by 'upcoming', 'past', or omitted for all."""
        return _call_tool_server(
            "list_sessions",
            caller,
            {"student_id": student_id, "status": status},
            settings,
        )

    @tool(args_schema=GetProgressInput)
    def get_progress(
        student_id: str,
        from_date: Optional[str] = None,
        to: Optional[str] = None,
    ) -> str:
        """Get dated progress entries for a student within an optional inclusive date range."""
        return _call_tool_server(
            "get_progress",
            caller,
            {"student_id": student_id, "from": from_date, "to": to},
            settings,
        )

    @tool
    def search_faqs(query: str) -> str:
        """Search Alcovia program FAQs for policies, session rules, payments, and support hours."""
        return _call_tool_server("search_faqs", caller, {"query": query}, settings)

    @tool
    def reschedule_session(session_id: str, new_datetime: str) -> str:
        """Move an upcoming scheduled session to a new ISO-8601 datetime (e.g. '2026-12-28T17:30:00+05:30')."""
        return _call_tool_server(
            "reschedule_session",
            caller,
            {"session_id": session_id, "new_datetime": new_datetime},
            settings,
        )

    @tool
    def escalate_to_coach(student_id: str, reason: str, summary: str) -> str:
        """Create an escalation task for the student's assigned coach."""
        return _call_tool_server(
            "escalate_to_coach",
            caller,
            {"student_id": student_id, "reason": reason, "summary": summary},
            settings,
        )

    @tool
    def log_feedback(student_id: str, text: str) -> str:
        """Record feedback or a complaint about a student's experience."""
        return _call_tool_server(
            "log_feedback", caller, {"student_id": student_id, "text": text}, settings
        )

    return [
        list_students,
        get_roadmap,
        list_sessions,
        get_progress,
        search_faqs,
        reschedule_session,
        escalate_to_coach,
        log_feedback,
    ]
