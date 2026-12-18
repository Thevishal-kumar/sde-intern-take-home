"""FastAPI endpoints for the Alcovia AI Agent."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .config import CallerIdentity, Settings, load_settings
from .conversation import get_history, save_turn
from .executor import AgentError, ToolCallRecord, run_agent
from .llm import LLMNotConfiguredError, create_llm
from .tools import (
    ToolServerUnavailableError,
    call_tool_server_json,
    check_tool_server,
)

logger = logging.getLogger(__name__)

ALLOWED_TOOL_NAMES = frozenset(
    {
        "list_students",
        "get_roadmap",
        "list_sessions",
        "get_progress",
        "search_faqs",
        "reschedule_session",
        "escalate_to_coach",
        "log_feedback",
    }
)


class ChatRequest(BaseModel):
    """Chat input body; caller_id and role are forbidden here and come from auth only."""

    model_config = ConfigDict(extra="forbid")

    conversation_id: str = Field(..., min_length=1, max_length=128)
    message: str = Field(..., min_length=1, max_length=4000)


class ChatResponse(BaseModel):
    """Unified response model returned by POST /agent/chat on both success and error."""

    ok: bool
    conversation_id: str = ""
    answer: str = ""
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    error: AgentError | None = None


class ToolServerHealth(BaseModel):
    """Status details for the Alcovia HTTP tool server."""

    url: str
    available: bool
    tools_count: int = 0
    error: str | None = None


class HealthResponse(BaseModel):
    """Response model returned by GET /agent/health."""

    ok: bool
    agent: str
    groq_configured: bool
    tool_server: ToolServerHealth


class CallerMeResponse(BaseModel):
    """Server-authenticated caller identity returned by GET /agent/me."""

    ok: bool = True
    caller_id: str
    role: str


class ToolProxyRequest(BaseModel):
    """Tool execution request from the frontend; caller_id and role are forbidden."""

    model_config = ConfigDict(extra="forbid")

    args: dict[str, Any] = Field(default_factory=dict)


def get_settings() -> Settings:
    """Return current environment settings (easily overridable in tests)."""
    return load_settings()


def get_llm(settings: Settings = Depends(get_settings)) -> Any:
    """Return the configured ChatGroq client (or raise HTTP 500 JSON if unconfigured)."""
    return create_llm(settings)


def get_authenticated_caller(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> CallerIdentity:
    """Authenticate caller from Authorization Bearer token or local dev headers."""
    auth_header = request.headers.get("Authorization", "").strip()
    if auth_header.startswith("Bearer "):
        token = auth_header[len("Bearer ") :].strip()
        caller = settings.auth_tokens.get(token)
        if caller is None:
            logger.warning("Rejected invalid Bearer token")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication token.",
            )
        return caller

    if settings.allow_dev_headers:
        caller_id = request.headers.get("X-Caller-Id", "").strip()
        role = request.headers.get("X-Caller-Role", "").strip()
        if caller_id and role:
            try:
                return CallerIdentity(caller_id=caller_id, role=role)  # type: ignore[arg-type]
            except ValidationError as exc:
                logger.warning("Rejected invalid dev auth headers for role=%s", role)
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid caller identity headers.",
                ) from exc

    logger.warning("Rejected unauthenticated request to %s", request.url.path)
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required.",
    )


app = FastAPI(title="Alcovia AI Agent", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=load_settings().cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Caller-Id", "X-Caller-Role"],
)


@app.exception_handler(LLMNotConfiguredError)
async def _llm_not_configured_handler(
    _request: Request, exc: LLMNotConfiguredError
) -> JSONResponse:
    logger.error("LLM configuration error: GROQ_API_KEY missing")
    body = ChatResponse(
        ok=False,
        error=AgentError(code="llm_not_configured", message=str(exc)),
    )
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=body.model_dump(),
    )


@app.api_route("/", methods=["GET", "HEAD"])
def root_status() -> dict[str, Any]:
    """Minimal liveness response for Render default GET/HEAD root probes."""
    return {"ok": True, "service": "alcovia-agent", "health": "/agent/health"}


@app.get("/agent/health", response_model=HealthResponse)
def agent_health(settings: Settings = Depends(get_settings)) -> HealthResponse:
    """Check agent readiness and Alcovia tool server availability."""
    available = False
    tools_count = 0
    error_message = None

    try:
        tools = check_tool_server(settings)
        available = True
        tools_count = len(tools)
    except ToolServerUnavailableError as exc:
        logger.warning("Health check failed: tool server unavailable")
        error_message = str(exc)

    return HealthResponse(
        ok=available,
        agent="ready",
        groq_configured=bool(settings.groq_api_key),
        tool_server=ToolServerHealth(
            url=settings.tool_server_url,
            available=available,
            tools_count=tools_count,
            error=error_message,
        ),
    )


@app.get("/agent/me", response_model=CallerMeResponse)
def agent_me(
    caller: CallerIdentity = Depends(get_authenticated_caller),
) -> CallerMeResponse:
    """Return the server-authenticated caller identity."""
    return CallerMeResponse(caller_id=caller.caller_id, role=caller.role)


@app.post("/agent/tools/{tool_name}")
def agent_execute_tool(
    tool_name: str,
    payload: ToolProxyRequest,
    caller: CallerIdentity = Depends(get_authenticated_caller),
    settings: Settings = Depends(get_settings),
) -> Any:
    """Execute one tool through the internal Tool Server using backend-authenticated identity."""
    if tool_name not in ALLOWED_TOOL_NAMES:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={
                "ok": False,
                "error": {
                    "code": "not_found",
                    "message": f"Unknown tool '{tool_name}'.",
                },
            },
        )
    if not settings.internal_service_token.strip() and settings.env not in {
        "development",
        "dev",
        "test",
    }:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "ok": False,
                "error": {
                    "code": "tool_auth_not_configured",
                    "message": "Internal service authentication is not configured.",
                },
            },
        )
    result = call_tool_server_json(tool_name, caller, payload.args, settings)
    if not result.get("ok") and result.get("error", {}).get("code") in {
        "tool_server_unavailable",
        "tool_timeout",
        "tool_auth_not_configured",
    }:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=result,
        )
    return result


@app.post("/agent/chat", response_model=ChatResponse)
def agent_chat(
    payload: ChatRequest,
    caller: CallerIdentity = Depends(get_authenticated_caller),
    settings: Settings = Depends(get_settings),
    llm: Any = Depends(get_llm),
) -> Any:
    """Process one user message through the LangChain + Groq agent."""
    history = get_history(caller, payload.conversation_id)
    result = run_agent(
        message=payload.message,
        history=history,
        caller=caller,
        llm=llm,
        settings=settings,
    )

    if not result.ok and result.error is not None:
        logger.warning(
            "Agent turn failed code=%s caller=%s conversation_id=%s",
            result.error.code,
            caller.caller_id,
            payload.conversation_id,
        )
        status_codes = {
            "tool_server_unavailable": status.HTTP_503_SERVICE_UNAVAILABLE,
            "groq_api_error": status.HTTP_502_BAD_GATEWAY,
            "llm_timeout": status.HTTP_504_GATEWAY_TIMEOUT,
            "max_tool_calls_exceeded": status.HTTP_500_INTERNAL_SERVER_ERROR,
        }
        error_body = ChatResponse(
            ok=False,
            conversation_id=payload.conversation_id,
            tool_calls=result.tool_calls,
            error=result.error,
        )
        return JSONResponse(
            status_code=status_codes.get(
                result.error.code, status.HTTP_500_INTERNAL_SERVER_ERROR
            ),
            content=error_body.model_dump(),
        )

    save_turn(caller, payload.conversation_id, result.new_messages)
    return ChatResponse(
        ok=True,
        conversation_id=payload.conversation_id,
        answer=result.answer,
        tool_calls=result.tool_calls,
    )
