"""Centralized caller authentication and student-level authorization."""

from __future__ import annotations

from dataclasses import dataclass

from .data_store import DataStore, normalize_id

VALID_ROLES = frozenset({"teen", "parent", "coach"})


class ToolError(Exception):
    """Structured error returned as {"ok": false, "error": {"code": ..., "message": ...}}."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class CallerContext:
    """Verified caller identity."""

    caller_id: str
    role: str


def authenticate_caller(store: DataStore, caller_id: Any, role: Any) -> CallerContext:
    """Validate that caller_id and role form a known authenticated user."""
    if not isinstance(caller_id, str) or not caller_id.strip():
        raise ToolError("invalid_request", "caller_id must be a non-empty string.")
    if not isinstance(role, str) or role not in VALID_ROLES:
        raise ToolError(
            "invalid_request",
            "role must be one of 'teen', 'parent', or 'coach'.",
        )

    cid = normalize_id(caller_id)
    if role == "teen":
        if cid not in store.students:
            raise ToolError("forbidden", f"Unknown teen caller '{cid}'.")
    elif role == "parent":
        if cid not in store.parents:
            raise ToolError("forbidden", f"Unknown parent caller '{cid}'.")
    elif role == "coach":
        if cid not in store.coaches:
            raise ToolError("forbidden", f"Unknown coach caller '{cid}'.")

    return CallerContext(caller_id=cid, role=role)


def allowed_student_ids(store: DataStore, caller: CallerContext) -> set[str]:
    """Return the exact set of student IDs this caller is permitted to access."""
    if caller.role == "teen":
        return {caller.caller_id} if caller.caller_id in store.students else set()
    if caller.role == "parent":
        parent = store.parents.get(caller.caller_id)
        if not parent:
            return set()
        return {
            sid
            for sid in parent["student_ids"]
            if sid in store.students and caller.caller_id in store.students[sid]["parent_ids"]
        }
    if caller.role == "coach":
        coach = store.coaches.get(caller.caller_id)
        if not coach:
            return set()
        return {
            sid
            for sid in coach["student_ids"]
            if sid in store.students and store.students[sid]["coach_id"] == caller.caller_id
        }
    return set()


def require_student_access(
    store: DataStore, caller: CallerContext, raw_student_id: Any
) -> dict:
    """Resolve student_id and enforce that caller has access to that student.

    Raises needs_clarification if omitted when caller manages multiple students,
    invalid_request if missing/non-string, not_found if student does not exist,
    or forbidden if caller is not linked to that student.
    """
    allowed = allowed_student_ids(store, caller)

    if raw_student_id is None or (isinstance(raw_student_id, str) and not raw_student_id.strip()):
        if len(allowed) > 1:
            raise ToolError(
                "needs_clarification",
                "Multiple students are linked to this account; specify student_id (call list_students to see options).",
            )
        raise ToolError("invalid_request", "student_id is required.")

    if not isinstance(raw_student_id, str):
        raise ToolError("invalid_request", "student_id must be a string.")

    sid = normalize_id(raw_student_id)
    if sid not in store.students:
        raise ToolError("not_found", f"Student '{sid}' was not found.")

    if sid not in allowed:
        raise ToolError(
            "forbidden",
            f"Caller '{caller.caller_id}' ({caller.role}) is not authorized to access student '{sid}'.",
        )

    return store.students[sid]
