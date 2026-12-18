# Alcovia — The Tools Behind the Assistant

LIVE LINK : https://zesty-cuchufli-2e1875.netlify.app

**Role:** SDE Intern (AI Agents & Internal Systems)

## Project Overview

Alcovia is a secure HTTP tool service for a student mentorship assistant. It exposes eight tools allowing teens, parents, and guidance coaches to retrieve authorized student data and trigger controlled operational actions. The implementation focuses on deterministic authorization, accurate handling of messy operational records, safe write validation, and model-independent execution.

## Architecture

1. **Tool Server (`127.0.0.1:8000`):** Zero-dependency Python HTTP service (`backend/server.py`, `backend/alcovia_tools/`) handling JSON loading/normalization, role-based authorization, policy enforcement, and `backend/actions_log.jsonl` action logging.
2. **Agent Server (`127.0.0.1:8001`):** FastAPI + LangChain + ChatGroq service (`backend/run_agent.py`, `backend/agent/`) managing caller auth, bounded tool calling, untrusted tool-output wrapping, conversation memory, and `/agent/tools/*` proxying.
3. **Frontend (`127.0.0.1:5173`):** React 19 + Vite application (`frontend/`) providing role-specific portals (`teen`, `parent`, `coach`) routed through the Agent Server.

*Note: The original take-home assignment required only the eight-tool HTTP service (`GET /tools`, `POST /tools/<tool_name>`, `POST /reset`). The FastAPI Agent Server and React frontend are additional application layers.*

## Eight Available Tools

`GET /tools` returns tool names, model-oriented descriptions, and JSON argument schemas:

| Tool | Purpose |
| :--- | :--- |
| `list_students` | Lists students accessible to the authenticated caller |
| `get_roadmap` | Retrieves a student's roadmap goals, milestones, and conflict warnings |
| `list_sessions` | Retrieves `upcoming`, `past`, or all sessions |
| `get_progress` | Retrieves dated progress entries within an optional inclusive date range |
| `search_faqs` | Searches relevant FAQs with policy supersession and audience filtering |
| `reschedule_session` | Reschedules a session after deterministic policy validation |
| `escalate_to_coach` | Creates a follow-up task (`T-0001`+) for the student's assigned coach |
| `log_feedback` | Records feedback or complaints (`FB-0001`+) |

## Data Findings and Decisions

All normalization runs **in memory on load/reset** (`backend/alcovia_tools/data_store.py`); original files in `data/` (including `sample_calls.json`) remain unmodified. Business logic reads `meta.json` (`now = 2026-12-21T10:00:00+05:30`, `Asia/Kolkata`) rather than the system clock.

- **Duplicates & Missing Records:** Duplicate `S057` in `sessions.json` is deduplicated (first entry kept). `ST015` has no roadmap and returns `not_found` for authorized callers (after `forbidden` ownership checks).
- **Inconsistent IDs & Names:** Lowercase IDs (`L010`: `"st003"`) and whitespace/lowercase names (`ST011`: `" aarav khanna"`) are uppercased/title-cased on load; shared first names (`Aarav`) are surfaced via `list_students` substring filtering.
- **Dates & Timezones:** UTC timestamps (`S007` at `06:00Z` -> `11:30+05:30`, `1.5h` from `now`; `S008` at `12:30Z`) normalize to `Asia/Kolkata`; `DD/MM/YYYY` progress dates (`L006`, `L023`, `L042`) convert to ISO `YYYY-MM-DD`.
- **Session Statuses & Conflicting Roadmap:** Past `S006` (`2026-12-15`, marked `scheduled`) is excluded from `upcoming` and returned under `past`; `S009` (`cancelled`), `ST013` (`paused`), and `S068` (`2027-01-03`, winter break) are blocked from rescheduling. `ST002`'s roadmap (`done` on `2026-12-01`) conflicts with newer `L057` (`2026-12-18`, pending), so `get_roadmap` attaches a `warnings` list.
- **Outdated FAQs & Sensitive Notes:** Older duplicate FAQs (`F002`, `F003`) are superseded by `F017` and `F018` (`updated_at`); internal FAQs (`F020`, `F021`) and session `internal_note` fields (confidential `S012`, prompt-injection `S010`) are restricted strictly to the student's `coach`.

## Security and Business Rules

- **Tool Server Authorization (`auth.py`):** Enforced in Python, never delegated to the LLM. Teens access only themselves; parents access only bidirectionally linked children (`needs_clarification` if `student_id` is omitted with multiple children); coaches access only assigned students. `list_students` omits `phone` and `parent_ids`, and `internal_note` / `audience != "all"` FAQs are filtered out for non-coaches.
- **Rescheduling Policies (`tools.py`):** Refuses non-`scheduled`/past sessions, `paused` students, `<12h` notice before current or new start times, no-op moves, winter break slots (`2026-12-30` to `2027-01-03` inclusive), `>3` reschedules per student per calendar month, and student or mentor time overlaps. Successful mutations update in-memory state (visible to subsequent reads) and append to `backend/actions_log.jsonl`.
- **Additional Layer Internal Auth (Distinct from Assignment Caller Contract):** While tools receive `{"caller_id", "role", "args"}` per the assignment specification, direct HTTP calls to the Tool Server (`/tools`, `/tools/*`, `/reset`) additionally require `X-Internal-Service-Token` (`ALCOVIA_INTERNAL_SERVICE_TOKEN`, validated with `hmac.compare_digest`). The Agent Server (`8001`) authenticates external users via `ALCOVIA_AUTH_TOKENS` Bearer tokens (or opt-in `ALLOW_DEV_HEADERS`) and forwards backend-resolved identities to `:8000` internally; Vite proxies only `/api/agent/*`.

## How to Run (Windows PowerShell)

```powershell
# 1. Install backend dependencies & create backend\.env from backend\.env.example
cd d:\alcovia\alcovia
python -m pip install -r backend\requirements.txt
Copy-Item backend\.env.example backend\.env

# 2. Generate a random ALCOVIA_INTERNAL_SERVICE_TOKEN and set ALCOVIA_ENV=development in backend\.env
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Edit `backend\.env` (never commit real secrets) with `ALCOVIA_ENV=development`, `ALCOVIA_INTERNAL_SERVICE_TOKEN=<generated-token>`, plus `GROQ_API_KEY=<key>` (and `ALLOW_DEV_HEADERS=true` for local demo headers, or `ALCOVIA_AUTH_TOKENS` for Bearer tokens).

```powershell
# Terminal 1 — Tool Server (8000; single command; /reset requires internal token and development/test mode)
cd d:\alcovia\alcovia
python backend\server.py

# Terminal 2 — Optional Agent Server (8001)
cd d:\alcovia\alcovia
python backend\run_agent.py

# Terminal 3 — Optional React Frontend (5173)
cd d:\alcovia\alcovia\frontend
npm.cmd install
npm.cmd run dev
```

## API Example (Original Tool Contract)

Request (`POST /tools/list_students` with `Content-Type: application/json` and internal service header):

```json
{
  "caller_id": "P007",
  "role": "parent",
  "args": {}
}
```

Response (`200 OK`):

```json
{
  "ok": true,
  "data": {
    "students": [
      {
        "student_id": "ST008",
        "name": "Tara Nair",
        "grade": 9,
        "coach_id": "C01",
        "status": "active"
      }
    ]
  }
}
```

Error codes returned inside `{"ok": false, "error": {"code": ..., "message": ...}}`: `forbidden` (unauthorized caller/role/student access), `not_found` (unknown student/session/tool or missing roadmap), `invalid_request` (bad arguments or violated rescheduling/policy rules), and `needs_clarification` (missing `student_id` for multi-child parents or missing/ambiguous reschedule datetime).

## Tests

Run `python -m pytest -v` from `d:\alcovia\alcovia` (latest executed run: **`53 passed, 8 subtests passed in 88.84s`**):

- **Original Tool Server suite (`backend/tests/test_tools.py`):** 23 tests (8 subtests) — contract checks (`sample_calls.json`), role isolation, normalization, privacy filtering, and rescheduling rules.
- **Agent integration suite (`backend/tests/test_agent.py`):** 18 tests — mocked LangChain/Groq tool selection, follow-up isolation, untrusted output wrapping, write retry vs. duplicate blocking, and error handling.
- **Security remediation suite (`backend/tests/test_security_remediation.py`):** 11 tests — internal token enforcement (`401`), fail-closed `production` defaults, `/reset` lockdown (`403`), spoofing blocks, and non-disclosure in logs/responses.
- **Frontend route/proxy suite (`backend/tests/test_frontend_routes.py`):** 1 live Headless Chrome CDP test (requires Google Chrome and `websockets` installed locally) verifying `/admin` denial across roles and removed Vite `/api/tools/*` and `/api/reset` proxies.

In earlier manual live-LLM audit checks, external Groq rate limits (`RateLimitError`) blocked three live-chat probes (`PRIV-05`, `PRIV-06`, `FE-04` live reply), while Tool Server enforcement passed directly. Passing tests verify the covered cases and do not certify production security.

## Assumptions and Limitations

- **Synthetic & Volatile Data:** Datasets in `data/` are synthetic; mutations exist only in memory plus append-only `backend/actions_log.jsonl`, and conversation history in `backend/agent/conversation.py` resets on restart.
- **Admin Portal Disabled:** `/admin` and admin login remain intentionally disabled until verified server-side admin credentials exist.
- **Prototype Scope:** Escalation/feedback tools log locally without sending emails/notifications; production use would require a persistent database, HTTPS/TLS, rate limiting, and deployment hardening.
