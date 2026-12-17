"""Single-command entrypoint for the Alcovia FastAPI + LangChain + Groq agent."""

from __future__ import annotations

import os
import uvicorn

from agent.main import app


def main() -> None:
    host = os.environ.get("AGENT_HOST", "127.0.0.1")
    port = int(os.environ.get("AGENT_PORT", "8001"))
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
