# Alcovia Security Remediation Report (`AUTH-05` & `FE-06`)

**Status Summary:**
- **`AUTH-05` (High — Unauthenticated Tool Server Access):** **FIXED & VERIFIED**
- **`FE-06` (Medium — Missing Admin Role Protection):** **FIXED & VERIFIED**

---

## 1. Vulnerabilities Fixed

1. **`AUTH-05` (High Severity) — Unauthenticated Direct Tool Server Access & Identity Spoofing**
   - **Previous Risk:** `backend/alcovia_tools/server.py` accepted self-asserted `caller_id` and `role` in JSON bodies on `POST /tools/{tool_name}`, exposed `GET /tools` and `POST /reset` without authentication, and `frontend/vite.config.js` proxied `/api/tools/*` and `/api/reset` directly to port `8000`, bypassing Agent Server (`8001`) Bearer authentication.
   - **Remediation:** Enforced constant-time internal shared secret authentication (`X-Internal-Service-Token` / `ALCOVIA_INTERNAL_SERVICE_TOKEN`), failed closed when the secret is missing outside development/test mode, restricted `POST /reset` to authenticated development/test environments, removed direct Vite `/api/tools/*` and `/api/reset` proxies, and routed all frontend tool/identity requests through authenticated FastAPI endpoints (`GET /agent/me` and `POST /agent/tools/{tool_name}`) on port `8001`.

2. **`FE-06` (Medium Severity) — Missing Role Guard on `/admin` & Unverified Frontend Admin Login**
   - **Previous Risk:** `frontend/src/App.jsx` protected `/admin` only with `<RequireAuth>`, `AdminDashboardPage.jsx` lacked a role check (exposing `System Overview` and `Developer Diagnostics`), and `AuthContext.jsx` / `LoginPage.jsx` allowed logging in locally as `"admin"` without server-side credential verification.
   - **Remediation:** Added `<RequireRole>` guards on `/admin` and `/coach` in `App.jsx`, added an explicit `isVerifiedAdmin` check inside `AdminDashboardPage.jsx` (preventing unauthorized rendering and `Developer Diagnostics` / tool catalog fetches), removed the unauthenticated `"admin"` login flow and `sessionStorage` admin acceptance, and removed `"Admin"` nav entries until genuine server-side admin auth exists.

---

## 2. Files Changed

| File | Purpose of Change | Link |
| :--- | :--- | :--- |
| Tool Server HTTP Handler | Added constant-time `X-Internal-Service-Token` validation on `/tools`, `/tools/*`, and `/reset`, fail-closed non-dev startup, `/reset` prod lockdown, and minimal `/health` | [server.py](file:///d:/alcovia/alcovia/backend/alcovia_tools/server.py) |
| Agent Config | Added `env` (`ALCOVIA_ENV`) and `internal_service_token` (`ALCOVIA_INTERNAL_SERVICE_TOKEN`, `repr=False`) | [config.py](file:///d:/alcovia/alcovia/backend/agent/config.py) |
| Agent Tool Client | Attached `X-Internal-Service-Token` to `GET /tools` and `POST /tools/{tool_name}`, failing closed if missing; extracted `call_tool_server_json` | [tools.py](file:///d:/alcovia/alcovia/backend/agent/tools.py) |
| FastAPI Gateway | Added authenticated `GET /agent/me` and `POST /agent/tools/{tool_name}` (`extra="forbid"`, identity from backend auth only) | [main.py](file:///d:/alcovia/alcovia/backend/agent/main.py) |
| Backend Env Docs & Local `.env` | Documented `ALCOVIA_ENV` and `ALCOVIA_INTERNAL_SERVICE_TOKEN`; generated untracked local dev secret in `backend/.env` | [.env.example](file:///d:/alcovia/alcovia/backend/.env.example) |
| Project README | Updated architecture proxy notes and documented internal token generation | [README.md](file:///d:/alcovia/alcovia/README.md) |
| Vite Config | Removed direct `/api/tools/*` and `/api/reset` proxies; kept `/api/agent` proxy exclusively | [vite.config.js](file:///d:/alcovia/alcovia/frontend/vite.config.js) |
| Frontend API Service | Routed `callTool` through `/api/agent/tools/{tool_name}` with auth headers, added `fetchAuthenticatedCaller`, removed `fetchToolsCatalog` | [api.js](file:///d:/alcovia/alcovia/frontend/src/services/api.js) |
| Auth Context | Removed unauthenticated `"admin"` login bypass, verified identity via `/agent/me`, cleared non-`teen`/`parent`/`coach` stored sessions | [AuthContext.jsx](file:///d:/alcovia/alcovia/frontend/src/context/AuthContext.jsx) |
| Router & Guards | Added `<RequireRole>` around `/coach` and `/admin` (`requireVerifiedAdmin`) | [App.jsx](file:///d:/alcovia/alcovia/frontend/src/App.jsx) |
| Admin Page | Added defense-in-depth `isVerifiedAdmin` check blocking render, health fetches, and Developer Diagnostics | [AdminDashboardPage.jsx](file:///d:/alcovia/alcovia/frontend/src/pages/AdminDashboardPage.jsx) |
| Login & Layout & Role Pages | Removed unverified Admin selector/nav; forwarded full `session` (including `bearerToken`) in `DashboardPage`, `StudentProfilePage`, `RoadmapProgressPage`, `SessionsPage`, and `CoachDashboardPage` | [LoginPage.jsx](file:///d:/alcovia/alcovia/frontend/src/pages/LoginPage.jsx), [Layout.jsx](file:///d:/alcovia/alcovia/frontend/src/components/Layout.jsx) |
| Regression Tests | Updated test fixtures for internal token; added `AUTH-05` & `FE-06` automated HTTP and live Chrome route tests | [test_security_remediation.py](file:///d:/alcovia/alcovia/backend/tests/test_security_remediation.py), [test_frontend_routes.py](file:///d:/alcovia/alcovia/backend/tests/test_frontend_routes.py) |

*Note: Zero files in `data/*.json` were modified.*

---

## 3. Authentication Flow: Before vs. After

### Before
```text
Browser (5173) ──(/api/tools/*)──▶ Vite Proxy ──▶ Tool Server (8000) [trusts body caller_id/role; unauthenticated]
Browser (5173) ──(/api/reset)────▶ Vite Proxy ──▶ Tool Server (8000) [unauthenticated global reset]
Browser (5173) ──(/api/agent/*)──▶ Vite Proxy ──▶ Agent Server (8001) ──▶ Tool Server (8000) [no internal header]
LoginPage ("Admin") ────────────▶ AuthContext [creates local role:"admin" session with no backend check]
```

### After
```text
Browser (5173) ──(/api/tools/* or /api/reset)──X  REMOVED (does not reach Tool Server)

Browser (5173) ──(/api/agent/me, /api/agent/tools/*, /api/agent/chat)──▶ Vite Proxy ──▶ Agent Server (8001)
   1. Agent Server resolves identity from Bearer token (or dev headers ONLY when ALLOW_DEV_HEADERS=true).
   2. Agent Server forbids caller_id/role in POST request bodies (Pydantic extra="forbid" -> HTTP 422).
   3. Agent Server attaches X-Internal-Service-Token + backend-resolved caller_id/role ──▶ Tool Server (8000).
   4. Tool Server verifies X-Internal-Service-Token via hmac.compare_digest (HTTP 401 if missing/invalid).
   5. Tool Server enforces authenticate_caller() & require_student_access() for teen/parent/coach.
```

---

## 4. Internal Service Authentication Design

- **Secret Configuration:** `ALCOVIA_INTERNAL_SERVICE_TOKEN` read from backend environment (`.env` / OS environment). Never placed in `VITE_*` variables, frontend bundles, logs, `repr(Settings)`, or error responses.
- **Constant-Time Verification:** Tool Server validates `X-Internal-Service-Token` using `hmac.compare_digest(...)` across `GET /tools`, `POST /tools/{tool_name}`, and `POST /reset`. Missing, invalid, or empty server tokens return HTTP `401` (`error.code="unauthorized"`).
- **Fail-Closed Default:** `ALCOVIA_ENV` defaults to `"production"`. When `ALCOVIA_ENV` is not in `{"development", "dev", "test"}` and `ALCOVIA_INTERNAL_SERVICE_TOKEN` is missing, `create_server()` raises `RuntimeError`, and Agent Server refuses Tool Server calls (`ToolServerUnavailableError` / HTTP `503`).
- **`/reset` Protection:** `POST /reset` requires valid `X-Internal-Service-Token` (HTTP `401` otherwise) **and** returns HTTP `403` (`forbidden`) outside `development`/`test` mode even when a valid internal token is supplied.
- **Health Endpoint:** Tool Server exposes minimal `GET /health` (`{"ok": true, "service": "alcovia-tools"}`) with zero schemas, records, or secrets; Agent Server `GET /agent/health` authenticates to `GET /tools` internally using `X-Internal-Service-Token`.

---

## 5. Admin Authorization Status

- Existing Tool Server roles remain strictly `teen`, `parent`, and `coach` (`VALID_ROLES` in `auth.py`, `RoleType` in `agent/config.py`).
- No verified server-side admin identity or token mechanism exists in the backend.
- Attempting to pass `role="admin"` via dev headers (`GET /agent/me`, `POST /agent/tools/*`) or directly to the Tool Server is rejected (`HTTP 401` / `invalid_request`).
- On the frontend, ordinary Admin login is removed from `LoginPage.jsx`, `sessionStorage` refuses non-`teen`/`parent`/`coach` roles, `<RequireRole requireVerifiedAdmin>` on `/admin` and a local guard inside `AdminDashboardPage.jsx` deny access with `"Administrator Access Denied"`, and `Developer Diagnostics` is never rendered or fetched.

---

## 6. Verification Status Matrix

| Item | Status | Evidence |
| :--- | :--- | :--- |
| `AUTH-05` Internal token required on `/tools`, `/tools/*`, `/reset` | **FIXED & VERIFIED** | `test_01`, `test_02`, `test_03`, `test_07` (`test_security_remediation.py`) |
| `AUTH-05` Agent gateway (`8001`) enforces caller identity & blocks body/header spoofing | **FIXED & VERIFIED** | `test_04`, `test_05`, `test_09`, `test_11` (`test_security_remediation.py`) |
| `AUTH-05` Fail-closed non-dev mode & `/reset` disabled in production | **FIXED & VERIFIED** | `test_06`, `test_08` (`test_security_remediation.py`) |
| `AUTH-05` Secret omitted from logs, responses, and frontend bundle | **FIXED & VERIFIED** | `test_10` (`test_security_remediation.py`) & bundle scan in `test_frontend_routes.py` |
| `AUTH-05` Frontend Vite `/api/tools/*` and `/api/reset` proxies removed | **FIXED & VERIFIED** | Live browser `fetch('/api/tools/list_students')` & `fetch('/api/reset')` in `test_frontend_routes.py` |
| `FE-06` `/admin` blocked for unauthenticated, teen, parent, coach, & tampered `sessionStorage` | **FIXED & VERIFIED** | Live Headless Chrome test `test_fe06_real_browser_route_guards_and_gateway_integration` |
| `FE-06` Existing coach guard & teen/parent/coach workflows continue working | **FIXED & VERIFIED** | Live Headless Chrome checks + all 41 original pytest tests |
| Admin access via verified backend admin credentials | **NOT VERIFIED (Intentionally Disabled)** | No backend admin credential store exists; access remains locked down by design |

---

## 7. Automated Tests & Build Results

### Full Pytest Run (`Set-Location d:\alcovia\alcovia; python -m pytest -v`)
- **Result:** **`53 passed, 8 subtests passed in 63.36s`** (0 failed, 0 skipped)
  - `backend/tests/test_tools.py`: 23 passed (with 8 subtests)
  - `backend/tests/test_agent.py`: 18 passed
  - `backend/tests/test_security_remediation.py`: 11 passed (`test_01`..`test_11`)
  - `backend/tests/test_frontend_routes.py`: 1 passed (end-to-end Headless Chrome verification covering all 8 `FE-06` scenarios, proxy removal, bundle secret absence, and Parent/Teen/Coach flows)

### Frontend Production Build (`Set-Location d:\alcovia\alcovia\frontend; npm.cmd run build`)
- **Result:** **Passed in 3.92s** (`dist/index.html` 0.47 kB, `dist/assets/index-D8RCEWeh.css` 22.83 kB, `dist/assets/index-C5uYCQ-2.js` 394.41 kB).

---

## 8. Data Integrity Verification

All 9 original JSON files in `d:\alcovia\alcovia\data\` remained byte-for-byte unchanged before and after all tests:

| File | SHA-256 |
| :--- | :--- |
| `coaches.json` | `CD23EC06C4CF029910D126307AF31F627A2F34F450FC9EF3FBEF97B66A1E8CC0` |
| `faqs.json` | `2C645C88957610E22E0C3030144AF6F411B92C9C687BB87FFDA7E8699D05E98D` |
| `meta.json` | `E96774B61CCFF3723133DB24347FE095154DFD09B12ED317AEA97CEB0D487724` |
| `parents.json` | `A91DCEE22460297A1BF2D08F407C40A1E464F8890E03FFE12A7C16BE6B4CDE9D` |
| `progress_logs.json` | `05BEB169C616028363D79A99814228D5CE4168E7968AFC61BB85DD77F4471657` |
| `roadmaps.json` | `8577F2EA5C42347E89607BF077CE5EAEDA1D08E0B52CA30FD6A24DCAF3E02D40` |
| `sample_calls.json` | `82AB5D21BFE7E4B739ABA7881BD8F482F2F558137B4FF30F70C9B6E364618DC4` |
| `sessions.json` | `A8D167A8E30DEE856E5589C66F493A63B9FF0274AD8BB055A5424BF9DE388179` |
| `students.json` | `A80559F9D9738C5CA72E5FF9900F39E23F08851DAFCCF658D9FA2B8709FA1880` |

Neither `actions_log.jsonl` nor `backend/actions_log.jsonl` was created or left behind (`Test-Path` returned `False` for both).

---

## 9. Remaining Limitations

1. **Administrator Authentication Not Implemented Backend-Side:** Admin access remains intentionally blocked (`"Administrator Access Denied"`) because the current backend (`alcovia_tools/auth.py` and `ALCOVIA_AUTH_TOKENS`) only supports `teen`, `parent`, and `coach` identities. Enabling `/admin` later requires adding real server-side admin credentials/JWT claims and returning an authenticated session from the backend.
2. **Local Demo Header Mode (`ALLOW_DEV_HEADERS`):** Local interactive development still allows optional `X-Caller-Id` / `X-Caller-Role` headers ONLY when `ALLOW_DEV_HEADERS=true` is explicitly set (it defaults to `false`). Production deployments must leave `ALLOW_DEV_HEADERS=false` and enforce Bearer/session authentication.
3. **Host-to-Host Network Layer:** Both `Agent Server` (`8001`) and `Tool Server` (`8000`) bind `127.0.0.1` locally over HTTP with `X-Internal-Service-Token`. Across multiple hosts or containers, terminate TLS (HTTPS/mTLS) between `8001` and `8000`.
