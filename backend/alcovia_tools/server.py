"""HTTP server exposing GET /tools, POST /tools/<tool_name>, and POST /reset."""

from __future__ import annotations

import argparse
import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .data_store import DataStore
from .tools import TOOL_DEFINITIONS, TOOL_NAMES, execute_tool

INTERNAL_TOKEN_HEADER = "X-Internal-Service-Token"
_DEV_TEST_ENVS = frozenset({"development", "dev", "test"})


def _load_env_files() -> None:
    """Load simple KEY=VALUE entries from .env files without overwriting existing env."""
    backend_root = Path(__file__).resolve().parent.parent
    repo_root = backend_root.parent
    for env_path in (backend_root / ".env", repo_root / ".env", repo_root.parent / ".env"):
        if not env_path.is_file():
            continue
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in {"'", '"'}:
                val = val[1:-1]
            if key:
                os.environ.setdefault(key, val)


def make_handler(
    store: DataStore,
    quiet: bool = False,
    *,
    internal_service_token: str = "",
    allow_reset: bool = False,
) -> type[BaseHTTPRequestHandler]:
    """Create a request handler bound to a DataStore instance."""

    class AlcoviaRequestHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def address_string(self) -> str:
            # Avoid slow reverse-DNS lookups on every local request.
            return self.client_address[0]

        def log_message(self, format: str, *args: Any) -> None:
            if not quiet:
                super().log_message(format, *args)

        def _send_json(self, status_code: int, body: dict[str, Any]) -> None:
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _read_json_body(self) -> Any:
            length_header = self.headers.get("Content-Length")
            if length_header is None:
                return {}
            try:
                length = int(length_header)
            except ValueError as exc:
                raise ValueError("Invalid Content-Length header.") from exc
            if length < 0:
                raise ValueError("Negative Content-Length header.")
            raw = self.rfile.read(length)
            if not raw.strip():
                return {}
            try:
                return json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("Request body must be valid JSON.") from exc

        def _is_internal_authorized(self) -> bool:
            if not internal_service_token:
                return False
            provided = self.headers.get(INTERNAL_TOKEN_HEADER, "").strip()
            if not provided:
                return False
            return hmac.compare_digest(
                provided.encode("utf-8"),
                internal_service_token.encode("utf-8"),
            )

        def _reject_unauthorized(self) -> None:
            self._send_json(
                401,
                {
                    "ok": False,
                    "error": {
                        "code": "unauthorized",
                        "message": "Invalid or missing internal service token.",
                    },
                },
            )

        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if path == "/health":
                self._send_json(200, {"ok": True, "service": "alcovia-tools"})
                return
            if path == "/tools":
                if not self._is_internal_authorized():
                    self._reject_unauthorized()
                    return
                self._send_json(200, {"tools": TOOL_DEFINITIONS})
                return
            self._send_json(
                404,
                {
                    "ok": False,
                    "error": {
                        "code": "not_found",
                        "message": f"Unknown endpoint '{path}'.",
                    },
                },
            )

        def do_POST(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if path == "/reset":
                if not self._is_internal_authorized():
                    self._reject_unauthorized()
                    return
                if not allow_reset:
                    self._send_json(
                        403,
                        {
                            "ok": False,
                            "error": {
                                "code": "forbidden",
                                "message": "Reset endpoint is disabled outside development/test mode.",
                            },
                        },
                    )
                    return
                # Drain any body if sent.
                try:
                    self._read_json_body()
                except ValueError:
                    pass
                store.reset()
                self._send_json(200, {"ok": True, "data": {"reset": True}})
                return

            if path.startswith("/tools/"):
                if not self._is_internal_authorized():
                    self._reject_unauthorized()
                    return
                tool_name = path[len("/tools/") :].strip("/")
                if "/" in tool_name or not tool_name:
                    self._send_json(
                        404,
                        {
                            "ok": False,
                            "error": {
                                "code": "not_found",
                                "message": f"Unknown endpoint '{path}'.",
                            },
                        },
                    )
                    return

                if tool_name not in TOOL_NAMES:
                    self._send_json(
                        404,
                        execute_tool(store, tool_name, {}),
                    )
                    return

                try:
                    payload = self._read_json_body()
                except ValueError as exc:
                    self._send_json(
                        400,
                        {
                            "ok": False,
                            "error": {
                                "code": "invalid_request",
                                "message": str(exc),
                            },
                        },
                    )
                    return

                result = execute_tool(store, tool_name, payload)
                self._send_json(200, result)
                return

            self._send_json(
                404,
                {
                    "ok": False,
                    "error": {
                        "code": "not_found",
                        "message": f"Unknown endpoint '{path}'.",
                    },
                },
            )

    return AlcoviaRequestHandler


def create_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    store: DataStore | None = None,
    quiet: bool = False,
    internal_service_token: str | None = None,
    env: str | None = None,
    allow_reset: bool | None = None,
) -> ThreadingHTTPServer:
    """Instantiate the HTTP server without starting the blocking loop."""
    active_env = (
        env if env is not None else os.environ.get("ALCOVIA_ENV", "production")
    ).strip().lower()
    token = (
        internal_service_token
        if internal_service_token is not None
        else os.environ.get("ALCOVIA_INTERNAL_SERVICE_TOKEN", "")
    ).strip()
    is_dev_or_test = active_env in _DEV_TEST_ENVS
    if not token and not is_dev_or_test:
        raise RuntimeError(
            "ALCOVIA_INTERNAL_SERVICE_TOKEN must be set when ALCOVIA_ENV is not 'development' or 'test'."
        )
    reset_enabled = (
        is_dev_or_test if allow_reset is None else (bool(allow_reset) and is_dev_or_test)
    )
    active_store = store or DataStore()
    handler_cls = make_handler(
        active_store,
        quiet=quiet,
        internal_service_token=token,
        allow_reset=reset_enabled,
    )
    return ThreadingHTTPServer((host, port), handler_cls)


def main(argv: list[str] | None = None) -> None:
    _load_env_files()
    parser = argparse.ArgumentParser(description="Alcovia AI Assistant tool service")
    parser.add_argument(
        "--host",
        default=os.environ.get("HOST", "127.0.0.1"),
        help="Bind host (default: 127.0.0.1)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("PORT", "8000")),
        help="Bind port (default: 8000)",
    )
    args = parser.parse_args(argv)

    server = create_server(host=args.host, port=args.port)
    print(f"Alcovia tool service listening on http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
