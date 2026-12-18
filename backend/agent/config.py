"""Configuration and authenticated caller models for the Alcovia AI agent."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field

# Load .env from backend/, repo root, or parent workspace folder.
_BACKEND_ROOT = Path(__file__).resolve().parent.parent
_REPO_ROOT = _BACKEND_ROOT.parent
for _env_file in (_BACKEND_ROOT / ".env", _REPO_ROOT / ".env", _REPO_ROOT.parent / ".env"):
    if _env_file.exists():
        load_dotenv(_env_file, override=False)
load_dotenv(override=False)

RoleType = Literal["teen", "parent", "coach"]
DEFAULT_CORS_ORIGINS = ["http://127.0.0.1:5173", "http://localhost:5173"]


def _parse_cors_origins(raw: str) -> list[str]:
    items = [part.strip().rstrip("/") for part in raw.split(",") if part.strip()]
    return items or list(DEFAULT_CORS_ORIGINS)


class CallerIdentity(BaseModel):
    """Authenticated user identity resolved by the backend."""

    caller_id: str = Field(..., min_length=1)
    role: RoleType


class Settings(BaseModel):
    """Runtime settings read from environment variables."""

    env: str = "production"
    groq_api_key: str = Field(default="", repr=False)
    groq_model: str = "openai/gpt-oss-120b"
    groq_timeout_seconds: float = 30.0
    groq_temperature: float = 0.1
    tool_server_url: str = "http://127.0.0.1:8000"
    internal_service_token: str = Field(default="", repr=False)
    tool_http_timeout_seconds: float = 10.0
    max_tool_calls_per_turn: int = 6
    auth_tokens: dict[str, CallerIdentity] = Field(default_factory=dict, repr=False)
    allow_dev_headers: bool = False
    cors_origins: list[str] = Field(default_factory=lambda: list(DEFAULT_CORS_ORIGINS))


def _parse_auth_tokens(raw_json: str) -> dict[str, CallerIdentity]:
    if not raw_json.strip():
        return {}
    parsed = json.loads(raw_json)
    if not isinstance(parsed, dict):
        raise ValueError("ALCOVIA_AUTH_TOKENS must be a JSON object.")
    return {
        str(token): CallerIdentity.model_validate(identity)
        for token, identity in parsed.items()
    }


def load_settings() -> Settings:
    """Read application settings from environment variables."""
    return Settings(
        env=os.environ.get("ALCOVIA_ENV", "production").strip().lower() or "production",
        groq_api_key=os.environ.get("GROQ_API_KEY", "").strip(),
        groq_model=os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b").strip(),
        groq_timeout_seconds=float(os.environ.get("GROQ_TIMEOUT_SECONDS", "30")),
        groq_temperature=float(os.environ.get("GROQ_TEMPERATURE", "0.1")),
        tool_server_url=os.environ.get(
            "ALCOVIA_TOOL_SERVER_URL", "http://127.0.0.1:8000"
        ).rstrip("/"),
        internal_service_token=os.environ.get(
            "ALCOVIA_INTERNAL_SERVICE_TOKEN", ""
        ).strip(),
        tool_http_timeout_seconds=float(
            os.environ.get("TOOL_HTTP_TIMEOUT_SECONDS", "10")
        ),
        max_tool_calls_per_turn=int(os.environ.get("MAX_TOOL_CALLS_PER_TURN", "6")),
        auth_tokens=_parse_auth_tokens(os.environ.get("ALCOVIA_AUTH_TOKENS", "")),
        allow_dev_headers=os.environ.get("ALLOW_DEV_HEADERS", "false").lower()
        in {"1", "true", "yes"},
        cors_origins=_parse_cors_origins(os.environ.get("ALCOVIA_CORS_ORIGINS", "")),
    )
