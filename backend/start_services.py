"""Start both the internal Tool Server (127.0.0.1) and public FastAPI Agent Server for Render."""

from __future__ import annotations

import os
import threading

import uvicorn

from alcovia_tools.server import _load_env_files, create_server


def main() -> None:
    _load_env_files()

    tool_port = int(os.environ.get("TOOL_SERVER_PORT", "8000"))
    agent_host = os.environ.get("AGENT_HOST", "0.0.0.0")
    agent_port = int(os.environ.get("PORT", os.environ.get("AGENT_PORT", "8001")))

    os.environ.setdefault("ALCOVIA_TOOL_SERVER_URL", f"http://127.0.0.1:{tool_port}")

    # Bind Tool Server strictly to loopback so it is never exposed publicly.
    tool_server = create_server(host="127.0.0.1", port=tool_port)
    tool_thread = threading.Thread(target=tool_server.serve_forever, daemon=True)
    tool_thread.start()
    print(f"Internal Tool Server listening on http://127.0.0.1:{tool_port}")

    try:
        uvicorn.run("agent.main:app", host=agent_host, port=agent_port)
    finally:
        tool_server.shutdown()
        tool_server.server_close()
        tool_thread.join(timeout=2)


if __name__ == "__main__":
    main()
