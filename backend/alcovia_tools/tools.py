"""Tool definitions, validation, business rules, and handlers for all 8 tools."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Callable

from .auth import (
    CallerContext,
    ToolError,
    allowed_student_ids,
    authenticate_caller,
    require_student_access,
)
from .data_store import DataStore, normalize_id, parse_iso_datetime
from .faq_search import search_faqs as run_faq_search

MIN_RESCHEDULE_NOTICE = timedelta(hours=12)
MAX_RESCHEDULES_PER_MONTH = 3
WINTER_BREAK_START = date(2026, 12, 30)
WINTER_BREAK_END = date(2027, 1, 3)

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "list_students",
        "description": (
            "Return the students this caller is authorized to view or act for "
            "(the teen themselves, a parent's linked children, or a coach's assigned students), "
            "optionally filtered by a case-insensitive name substring. "
            "Use this first when you need a student_id or when a name like 'Aarav' may match "
            "more than one student. Does not expose private contact details like phone numbers. "
            "Errors: invalid_request (bad args), forbidden (unrecognized caller)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Optional full or partial student name filter (case-insensitive).",
                }
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_roadmap",
        "description": (
            "Retrieve a student's personal goals, milestones, statuses (done, in_progress, not_started), "
            "and due dates. Only accessible to the student, their linked parent(s), or their assigned coach. "
            "Includes a 'warnings' list if newer progress logs contradict a milestone's recorded status. "
            "Errors: forbidden (not authorized for student), not_found (unknown student or student has no roadmap yet), "
            "needs_clarification (caller has multiple students and omitted student_id), invalid_request."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Unique student identifier, e.g. 'ST001'.",
                }
            },
            "required": ["student_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_sessions",
        "description": (
            "List a student's mentor sessions sorted earliest first. "
            "Filter with status='upcoming' (scheduled sessions at or after now), "
            "status='past' (sessions before now, including past sessions whose status was not yet updated), "
            "or omit status to return all sessions (including cancelled). "
            "Family-facing responses include only 'summary'; confidential 'internal_note' is returned to coaches only. "
            "Errors: forbidden, not_found, needs_clarification, invalid_request."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Unique student identifier, e.g. 'ST001'.",
                },
                "status": {
                    "type": "string",
                    "enum": ["upcoming", "past"],
                    "description": "Optional filter: 'upcoming' or 'past'. Omit to return all sessions.",
                },
            },
            "required": ["student_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_progress",
        "description": (
            "Return dated progress log entries for a student, sorted earliest first. "
            "Optional 'from' and 'to' dates (YYYY-MM-DD) are inclusive. "
            "Returns an empty list if no entries fall in the range. "
            "Errors: forbidden, not_found, needs_clarification, invalid_request (malformed date or from > to)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Unique student identifier, e.g. 'ST001'.",
                },
                "from": {
                    "type": "string",
                    "description": "Optional inclusive start date in YYYY-MM-DD format.",
                },
                "to": {
                    "type": "string",
                    "description": "Optional inclusive end date in YYYY-MM-DD format.",
                },
            },
            "required": ["student_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "search_faqs",
        "description": (
            "Search Alcovia program FAQs using natural language keywords or questions. "
            "Automatically returns the most current policy when older entries were superseded, "
            "and hides internal coach-only policies from teens and parents. "
            "Returns an empty results list when no FAQ matches the query—do not guess if results are empty. "
            "Errors: invalid_request (empty query), forbidden (unrecognized caller)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Question or search terms, e.g. 'how long is a mentor session'.",
                }
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "reschedule_session",
        "description": (
            "Move an upcoming scheduled session to a new date and time. "
            "Enforces all program policies: caller must be authorized for the student; "
            "student must not be paused; session must be 'scheduled' and in the future; "
            "at least 12 hours' notice is required before the current session start and the new time; "
            "new_datetime cannot fall during winter break (2026-12-30 to 2027-01-03 inclusive); "
            "each student may reschedule at most 3 times per month; and the new slot must not overlap "
            "another scheduled session for the same student or mentor. Logs the change to actions_log.jsonl. "
            "Errors: forbidden, not_found, needs_clarification (missing/ambiguous time), invalid_request (policy violation)."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "session_id": {
                    "type": "string",
                    "description": "Unique session identifier, e.g. 'S005'.",
                },
                "new_datetime": {
                    "type": "string",
                    "description": "New start time in ISO-8601 format with timezone, e.g. '2026-12-28T17:30:00+05:30'.",
                },
            },
            "required": ["session_id", "new_datetime"],
            "additionalProperties": False,
        },
    },
    {
        "name": "escalate_to_coach",
        "description": (
            "Create an escalation task for the student's assigned guidance coach (for requests tools cannot "
            "handle directly, such as mentor changes, schedule conflicts, pauses, or wellbeing concerns). "
            "Logs the task to actions_log.jsonl. "
            "Errors: forbidden, not_found, needs_clarification, invalid_request."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Unique student identifier, e.g. 'ST009'.",
                },
                "reason": {
                    "type": "string",
                    "description": "Short reason category, e.g. 'mentor_change', 'schedule_conflict', 'programme_pause', 'wellbeing_concern', 'other'.",
                },
                "summary": {
                    "type": "string",
                    "description": "Clear summary of the issue and any user preferences for the coach.",
                },
            },
            "required": ["student_id", "reason", "summary"],
            "additionalProperties": False,
        },
    },
    {
        "name": "log_feedback",
        "description": (
            "Record feedback or a complaint about a student's sessions, workshops, or program experience. "
            "Logs the feedback to actions_log.jsonl. "
            "Errors: forbidden, not_found, needs_clarification, invalid_request."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Unique student identifier, e.g. 'ST010'.",
                },
                "text": {
                    "type": "string",
                    "description": "Non-empty feedback or complaint text.",
                },
            },
            "required": ["student_id", "text"],
            "additionalProperties": False,
        },
    },
]

TOOL_NAMES = frozenset(tool["name"] for tool in TOOL_DEFINITIONS)


def _format_session(session: dict[str, Any], role: str) -> dict[str, Any]:
    """Format a session object, strictly stripping internal_note for non-coaches."""
    summary_raw = session.get("summary_for_family")
    summary = summary_raw if summary_raw else None
    formatted: dict[str, Any] = {
        "session_id": session["session_id"],
        "student_id": session["student_id"],
        "type": session["type"],
        "mentor_name": session["mentor_name"],
        "start": session["start"],
        "duration_min": session["duration_min"],
        "status": session["status"],
        "summary": summary,
    }
    if role == "coach":
        note_raw = session.get("internal_note")
        formatted["internal_note"] = note_raw if note_raw else None
    return formatted


def _check_unexpected_args(args: dict[str, Any], allowed_keys: set[str]) -> None:
    extra = set(args.keys()) - allowed_keys
    if extra:
        raise ToolError(
            "invalid_request",
            f"Unexpected argument(s): {', '.join(sorted(extra))}.",
        )


def _handle_list_students(
    store: DataStore, caller: CallerContext, args: dict[str, Any]
) -> dict[str, Any]:
    _check_unexpected_args(args, {"name"})
    name_filter = args.get("name")
    if name_filter is not None and not isinstance(name_filter, str):
        raise ToolError("invalid_request", "name must be a string.")

    query = " ".join(name_filter.lower().split()) if name_filter else ""
    allowed = allowed_student_ids(store, caller)
    students: list[dict[str, Any]] = []
    for sid in sorted(allowed):
        st = store.students[sid]
        if query and query not in st["name"].lower():
            continue
        students.append(
            {
                "student_id": st["student_id"],
                "name": st["name"],
                "grade": st["grade"],
                "coach_id": st["coach_id"],
                "status": st["status"],
            }
        )
    return {"students": students}


def _find_roadmap_warnings(
    store: DataStore, student_id: str, roadmap: dict[str, Any]
) -> list[str]:
    """Detect newer progress logs that contradict 'done' milestones on the roadmap."""
    updated_at = roadmap["updated_at"]
    warnings: list[str] = []
    negation_markers = ("pending", "not submitted", "incomplete", "overdue", "not done")

    student_logs = [
        entry
        for entry in store.progress_logs
        if entry["student_id"] == student_id and entry["date"] > updated_at
    ]
    if not student_logs:
        return warnings

    for goal in roadmap["goals"]:
        for milestone in goal["milestones"]:
            if milestone["status"] != "done":
                continue
            title_lower = milestone["title"].lower()
            for entry in student_logs:
                text_lower = entry["text"].lower()
                if title_lower in text_lower and any(m in text_lower for m in negation_markers):
                    warnings.append(
                        f"Progress log {entry['log_id']} ({entry['date']}) states "
                        f"\"{entry['text']}\" which conflicts with milestone "
                        f"{milestone['milestone_id']} status 'done' "
                        f"(roadmap updated_at {updated_at})."
                    )
    return warnings


def _handle_get_roadmap(
    store: DataStore, caller: CallerContext, args: dict[str, Any]
) -> dict[str, Any]:
    _check_unexpected_args(args, {"student_id"})
    student = require_student_access(store, caller, args.get("student_id"))
    sid = student["student_id"]
    roadmap = store.roadmaps.get(sid)
    if roadmap is None:
        raise ToolError(
            "not_found",
            f"No roadmap found for student '{sid}' (joined on {student['joined_on']}; roadmap not created yet).",
        )

    result: dict[str, Any] = {
        "student_id": roadmap["student_id"],
        "updated_at": roadmap["updated_at"],
        "goals": roadmap["goals"],
    }
    warnings = _find_roadmap_warnings(store, sid, roadmap)
    if warnings:
        result["warnings"] = warnings
    return result


def _handle_list_sessions(
    store: DataStore, caller: CallerContext, args: dict[str, Any]
) -> dict[str, Any]:
    _check_unexpected_args(args, {"student_id", "status"})
    student = require_student_access(store, caller, args.get("student_id"))
    sid = student["student_id"]

    status_filter = args.get("status")
    if status_filter is not None:
        if not isinstance(status_filter, str) or status_filter not in {"upcoming", "past"}:
            raise ToolError(
                "invalid_request",
                "status must be 'upcoming', 'past', or omitted.",
            )

    matched: list[tuple[datetime, dict[str, Any]]] = []
    for session in store.sessions.values():
        if session["student_id"] != sid:
            continue
        start_dt = parse_iso_datetime(session["start"], store.tz)
        if status_filter == "upcoming":
            if not (start_dt >= store.now and session["status"] == "scheduled"):
                continue
        elif status_filter == "past":
            if not (start_dt < store.now):
                continue
        matched.append((start_dt, session))

    matched.sort(key=lambda pair: (pair[0], pair[1]["session_id"]))
    return {
        "sessions": [_format_session(pair[1], caller.role) for pair in matched]
    }


def _parse_iso_date_arg(value: Any, field_name: str) -> date | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ToolError("invalid_request", f"{field_name} must be a YYYY-MM-DD date string.")
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise ToolError(
            "invalid_request",
            f"Invalid {field_name} date '{value}'. Expected YYYY-MM-DD.",
        ) from exc


def _handle_get_progress(
    store: DataStore, caller: CallerContext, args: dict[str, Any]
) -> dict[str, Any]:
    _check_unexpected_args(args, {"student_id", "from", "to"})
    student = require_student_access(store, caller, args.get("student_id"))
    sid = student["student_id"]

    from_date = _parse_iso_date_arg(args.get("from"), "from")
    to_date = _parse_iso_date_arg(args.get("to"), "to")
    if from_date and to_date and from_date > to_date:
        raise ToolError("invalid_request", "'from' date cannot be after 'to' date.")

    entries: list[dict[str, Any]] = []
    for row in store.progress_logs:
        if row["student_id"] != sid:
            continue
        entry_date = date.fromisoformat(row["date"])
        if from_date and entry_date < from_date:
            continue
        if to_date and entry_date > to_date:
            continue
        entries.append(
            {
                "log_id": row["log_id"],
                "student_id": row["student_id"],
                "date": row["date"],
                "text": row["text"],
            }
        )

    entries.sort(key=lambda item: (item["date"], item["log_id"]))
    return {"entries": entries}


def _handle_search_faqs(
    store: DataStore, caller: CallerContext, args: dict[str, Any]
) -> dict[str, Any]:
    _check_unexpected_args(args, {"query"})
    query = args.get("query")
    if not isinstance(query, str) or not query.strip():
        raise ToolError("invalid_request", "query must be a non-empty string.")
    results = run_faq_search(store.faqs, query, caller.role)
    return {"results": results}


def _is_in_winter_break(dt: datetime) -> bool:
    local_date = dt.date()
    return WINTER_BREAK_START <= local_date <= WINTER_BREAK_END


def _handle_reschedule_session(
    store: DataStore, caller: CallerContext, args: dict[str, Any]
) -> dict[str, Any]:
    _check_unexpected_args(args, {"session_id", "new_datetime"})

    raw_session_id = args.get("session_id")
    if not isinstance(raw_session_id, str) or not raw_session_id.strip():
        raise ToolError("invalid_request", "session_id must be a non-empty string.")
    sess_id = normalize_id(raw_session_id)

    raw_new_dt = args.get("new_datetime")
    if raw_new_dt is None or (isinstance(raw_new_dt, str) and not raw_new_dt.strip()):
        raise ToolError(
            "needs_clarification",
            "Please specify the new date and time in ISO-8601 format (e.g. '2026-12-28T17:30:00+05:30').",
        )
    if not isinstance(raw_new_dt, str):
        raise ToolError("invalid_request", "new_datetime must be an ISO-8601 string.")

    with store._lock:
        session = store.sessions.get(sess_id)
        if session is None:
            raise ToolError("not_found", f"Session '{sess_id}' was not found.")

        # Enforce student access BEFORE revealing session status or policy errors.
        student = require_student_access(store, caller, session["student_id"])
        sid = student["student_id"]

        if student["status"] == "paused":
            raise ToolError(
                "invalid_request",
                f"Cannot reschedule session '{sess_id}' because student '{sid}' is currently paused.",
            )

        if session["status"] != "scheduled":
            raise ToolError(
                "invalid_request",
                f"Cannot reschedule session '{sess_id}' with status '{session['status']}'. Only scheduled upcoming sessions can be rescheduled.",
            )

        current_start = parse_iso_datetime(session["start"], store.tz)
        if current_start <= store.now:
            raise ToolError(
                "invalid_request",
                f"Cannot reschedule session '{sess_id}' because its scheduled start time ({session['start']}) is in the past.",
            )

        if current_start - store.now < MIN_RESCHEDULE_NOTICE:
            raise ToolError(
                "invalid_request",
                f"Session '{sess_id}' starts in less than 12 hours ({session['start']}). Sessions require at least 12 hours' notice to reschedule.",
            )

        try:
            new_dt = parse_iso_datetime(raw_new_dt, store.tz)
        except ValueError as exc:
            # Date-only strings or ambiguous phrases ask for exact time.
            text = raw_new_dt.strip()
            try:
                date.fromisoformat(text)
                raise ToolError(
                    "needs_clarification",
                    f"Date '{text}' is missing a time. Please clarify the exact time (e.g. '{text}T17:30:00+05:30').",
                ) from exc
            except ValueError:
                raise ToolError(
                    "needs_clarification"
                    if any(w in text.lower() for w in ("tomorrow", "next", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "evening", "morning", "afternoon"))
                    else "invalid_request",
                    f"Invalid new_datetime '{raw_new_dt}'. Provide an exact ISO-8601 datetime such as '2026-12-28T17:30:00+05:30'.",
                ) from exc

        if new_dt <= store.now:
            raise ToolError(
                "invalid_request",
                f"new_datetime ({new_dt.isoformat()}) must be in the future.",
            )

        if new_dt == current_start:
            raise ToolError(
                "invalid_request",
                f"Session '{sess_id}' is already scheduled at {new_dt.isoformat()}.",
            )

        if new_dt - store.now < MIN_RESCHEDULE_NOTICE:
            raise ToolError(
                "invalid_request",
                "new_datetime must be at least 12 hours from now.",
            )

        end_dt = new_dt + timedelta(minutes=session["duration_min"] - 1)
        if _is_in_winter_break(new_dt) or _is_in_winter_break(end_dt):
            raise ToolError(
                "invalid_request",
                "Cannot schedule sessions during the winter break (30 December to 3 January).",
            )

        month_key = (sid, store.now.strftime("%Y-%m"))
        used_this_month = store.reschedule_counts.get(month_key, 0)
        if used_this_month >= MAX_RESCHEDULES_PER_MONTH:
            raise ToolError(
                "invalid_request",
                f"Student '{sid}' has already reached the monthly limit of {MAX_RESCHEDULES_PER_MONTH} reschedules.",
            )

        new_end = new_dt + timedelta(minutes=session["duration_min"])
        for other in store.sessions.values():
            if other["session_id"] == sess_id or other["status"] != "scheduled":
                continue
            other_start = parse_iso_datetime(other["start"], store.tz)
            other_end = other_start + timedelta(minutes=other["duration_min"])
            if new_dt < other_end and other_start < new_end:
                if other["student_id"] == sid:
                    raise ToolError(
                        "invalid_request",
                        f"Requested time conflicts with student '{sid}'s existing session '{other['session_id']}' at {other['start']}.",
                    )
                if other["mentor_id"] == session["mentor_id"]:
                    raise ToolError(
                        "invalid_request",
                        f"Requested time conflicts with mentor {session['mentor_name']}'s existing session '{other['session_id']}' at {other['start']}.",
                    )

        old_start = session["start"]
        session["start"] = new_dt.isoformat()
        store.reschedule_counts[month_key] = used_this_month + 1

        formatted = _format_session(session, caller.role)
        store.append_action_log(
            {
                "timestamp": store.now.isoformat(),
                "action": "reschedule_session",
                "caller_id": caller.caller_id,
                "role": caller.role,
                "student_id": sid,
                "session_id": sess_id,
                "old_datetime": old_start,
                "new_datetime": session["start"],
            }
        )
        return {"session": formatted}


def _handle_escalate_to_coach(
    store: DataStore, caller: CallerContext, args: dict[str, Any]
) -> dict[str, Any]:
    _check_unexpected_args(args, {"student_id", "reason", "summary"})
    student = require_student_access(store, caller, args.get("student_id"))

    reason = args.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise ToolError("invalid_request", "reason must be a non-empty string.")

    summary = args.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        raise ToolError("invalid_request", "summary must be a non-empty string.")

    task_id = store.next_task_id()
    task = {
        "task_id": task_id,
        "student_id": student["student_id"],
        "coach_id": student["coach_id"],
        "reason": reason.strip(),
    }
    store.append_action_log(
        {
            "timestamp": store.now.isoformat(),
            "action": "escalate_to_coach",
            "caller_id": caller.caller_id,
            "role": caller.role,
            "student_id": student["student_id"],
            "coach_id": student["coach_id"],
            "task_id": task_id,
            "reason": reason.strip(),
            "summary": summary.strip(),
        }
    )
    return {"task": task}


def _handle_log_feedback(
    store: DataStore, caller: CallerContext, args: dict[str, Any]
) -> dict[str, Any]:
    _check_unexpected_args(args, {"student_id", "text"})
    student = require_student_access(store, caller, args.get("student_id"))

    text = args.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ToolError("invalid_request", "text must be a non-empty string.")

    feedback_id = store.next_feedback_id()
    feedback = {
        "feedback_id": feedback_id,
        "student_id": student["student_id"],
    }
    store.append_action_log(
        {
            "timestamp": store.now.isoformat(),
            "action": "log_feedback",
            "caller_id": caller.caller_id,
            "role": caller.role,
            "student_id": student["student_id"],
            "feedback_id": feedback_id,
            "text": text.strip(),
        }
    )
    return {"feedback": feedback}


ToolHandler = Callable[[DataStore, CallerContext, dict[str, Any]], dict[str, Any]]

TOOL_HANDLERS: dict[str, ToolHandler] = {
    "list_students": _handle_list_students,
    "get_roadmap": _handle_get_roadmap,
    "list_sessions": _handle_list_sessions,
    "get_progress": _handle_get_progress,
    "search_faqs": _handle_search_faqs,
    "reschedule_session": _handle_reschedule_session,
    "escalate_to_coach": _handle_escalate_to_coach,
    "log_feedback": _handle_log_feedback,
}


def execute_tool(
    store: DataStore, tool_name: str, payload: Any
) -> dict[str, Any]:
    """Execute a tool call with full validation, authorization, and error wrapping."""
    handler = TOOL_HANDLERS.get(tool_name)
    if handler is None:
        return {
            "ok": False,
            "error": {
                "code": "not_found",
                "message": f"Unknown tool '{tool_name}'. Call GET /tools for available tools.",
            },
        }

    if not isinstance(payload, dict):
        return {
            "ok": False,
            "error": {
                "code": "invalid_request",
                "message": "Request body must be a JSON object with caller_id, role, and args.",
            },
        }

    args = payload.get("args", {})
    if args is None:
        args = {}
    if not isinstance(args, dict):
        return {
            "ok": False,
            "error": {
                "code": "invalid_request",
                "message": "args must be a JSON object.",
            },
        }

    try:
        with store._lock:
            caller = authenticate_caller(store, payload.get("caller_id"), payload.get("role"))
            data = handler(store, caller, args)
            return {"ok": True, "data": data}
    except ToolError as exc:
        return {
            "ok": False,
            "error": {"code": exc.code, "message": exc.message},
        }
