import axios from "axios";

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/+$/, "");

function agentUrl(path) {
  return API_BASE ? `${API_BASE}${path}` : `/api${path}`;
}

const http = axios.create({
  timeout: 15000,
  headers: {
    "Content-Type": "application/json",
  },
});

export class BackendApiError extends Error {
  constructor(code, message, status = null, details = null) {
    super(message);
    this.name = "BackendApiError";
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

function buildAuthHeaders(auth) {
  const headers = {};
  if (auth?.bearerToken?.trim()) {
    headers.Authorization = `Bearer ${auth.bearerToken.trim()}`;
  } else if (auth?.callerId && auth?.role) {
    headers["X-Caller-Id"] = auth.callerId;
    headers["X-Caller-Role"] = auth.role;
  }
  return headers;
}

export async function fetchAuthenticatedCaller(auth) {
  const headers = buildAuthHeaders(auth);
  try {
    const response = await http.get(agentUrl("/agent/me"), { headers });
    return response.data;
  } catch (err) {
    const status = err.response?.status ?? null;
    if (status === 401 || status === 403) {
      throw new BackendApiError(
        "unauthorized",
        "Your account could not be verified. Enter a valid access token or contact an administrator.",
        status,
        err.response?.data
      );
    }
    throw new BackendApiError(
      "agent_unavailable",
      "Unable to verify your sign-in right now. Please try again in a moment.",
      status
    );
  }
}

export async function callTool(toolName, auth, args = {}) {
  const headers = buildAuthHeaders(auth);
  try {
    const response = await http.post(
      agentUrl(`/agent/tools/${toolName}`),
      { args },
      { headers }
    );
    const body = response.data;
    if (!body || body.ok !== true) {
      const code = body?.error?.code || "tool_error";
      const message = body?.error?.message || `Tool '${toolName}' failed.`;
      throw new BackendApiError(code, message, response.status, body);
    }
    return body.data;
  } catch (err) {
    if (err instanceof BackendApiError) {
      throw err;
    }
    const status = err.response?.status ?? null;
    const body = err.response?.data;
    if (status === 401) {
      throw new BackendApiError(
        "unauthorized",
        "Your session could not be verified. Please sign in again.",
        status,
        body
      );
    }
    if (body?.error?.message) {
      throw new BackendApiError(
        body.error.code || "tool_error",
        body.error.message,
        status,
        body
      );
    }
    if (err.code === "ECONNABORTED") {
      throw new BackendApiError(
        "timeout",
        "Request timed out. Please try again.",
        status
      );
    }
    throw new BackendApiError(
      "tool_server_unavailable",
      "Unable to load student information right now. Please try again in a moment.",
      status
    );
  }
}

export async function fetchAgentHealth() {
  try {
    const response = await http.get(agentUrl("/agent/health"));
    return response.data;
  } catch (err) {
    throw new BackendApiError(
      "agent_unavailable",
      "Support assistant is currently unavailable.",
      err.response?.status ?? null
    );
  }
}

export async function sendAgentChat({ conversationId, message, auth }) {
  const headers = buildAuthHeaders(auth);

  try {
    const response = await http.post(
      agentUrl("/agent/chat"),
      {
        conversation_id: conversationId,
        message,
      },
      { headers, timeout: 35000 }
    );
    return response.data;
  } catch (err) {
    const status = err.response?.status ?? null;
    const data = err.response?.data;

    if (status === 401) {
      throw new BackendApiError(
        "unauthorized",
        "Your session could not be verified. Please sign in again with a valid access code.",
        status,
        data
      );
    }

    if (data?.error?.code === "llm_not_configured" || data?.error?.code === "groq_api_error") {
      throw new BackendApiError(
        data.error.code,
        "The assistant is temporarily unavailable. Please try again shortly.",
        status,
        data
      );
    }

    if (data?.error?.message) {
      throw new BackendApiError(
        data.error.code || "agent_error",
        data.error.message,
        status,
        data
      );
    }

    if (err.code === "ECONNABORTED") {
      throw new BackendApiError(
        "timeout",
        "The assistant took too long to respond. Please try again.",
        status
      );
    }

    throw new BackendApiError(
      "agent_unavailable",
      "Unable to reach the assistant right now. Please try again shortly.",
      status
    );
  }
}
