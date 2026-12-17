"""In-memory data store loaded from the JSON dataset with normalization and reset."""

from __future__ import annotations

import json
import threading
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
DEFAULT_ACTIONS_LOG = Path(__file__).resolve().parent.parent / "actions_log.jsonl"


def normalize_id(value: str) -> str:
    """Normalize an identifier such as student_id, parent_id, or coach_id."""
    return value.strip().upper()


def normalize_name(name: str) -> str:
    """Collapse extra whitespace and title-case all-lowercase names."""
    cleaned = " ".join(name.split())
    if cleaned.islower():
        return cleaned.title()
    return cleaned


def parse_flexible_date(raw: str) -> date:
    """Parse YYYY-MM-DD or DD/MM/YYYY into a date object."""
    text = raw.strip()
    if "/" in text:
        return datetime.strptime(text, "%d/%m/%Y").date()
    return date.fromisoformat(text)


def parse_iso_datetime(raw: str, tz: ZoneInfo) -> datetime:
    """Parse an ISO-8601 datetime string (with time) and convert to target timezone.

    Raises ValueError for date-only strings or unparseable values.
    """
    text = raw.strip()
    if "T" not in text and " " not in text:
        raise ValueError("Datetime must include both date and time.")
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return dt.astimezone(tz)


class DataStore:
    """Thread-safe repository holding the normalized dataset and mutable state."""

    def __init__(
        self,
        data_dir: Path | str | None = None,
        actions_log_path: Path | str | None = None,
    ) -> None:
        self.data_dir = Path(data_dir) if data_dir else DEFAULT_DATA_DIR
        self.actions_log_path = (
            Path(actions_log_path) if actions_log_path else DEFAULT_ACTIONS_LOG
        )
        self._lock = threading.RLock()

        self.now: datetime
        self.tz: ZoneInfo
        self.students: dict[str, dict[str, Any]]
        self.parents: dict[str, dict[str, Any]]
        self.coaches: dict[str, dict[str, Any]]
        self.roadmaps: dict[str, dict[str, Any]]
        self.sessions: dict[str, dict[str, Any]]
        self.progress_logs: list[dict[str, Any]]
        self.faqs: list[dict[str, Any]]
        self.reschedule_counts: dict[tuple[str, str], int]
        self._task_seq: int
        self._feedback_seq: int

        self.reset()

    def _read_json(self, filename: str) -> Any:
        path = self.data_dir / filename
        return json.loads(path.read_text(encoding="utf-8"))

    def reset(self) -> None:
        """Reload the original dataset from disk and clear actions_log.jsonl."""
        with self._lock:
            meta = self._read_json("meta.json")
            self.tz = ZoneInfo(meta.get("timezone", "Asia/Kolkata"))
            self.now = parse_iso_datetime(meta["now"], self.tz)

            self.students = {}
            for row in self._read_json("students.json"):
                sid = normalize_id(row["student_id"])
                self.students[sid] = {
                    "student_id": sid,
                    "name": normalize_name(row["name"]),
                    "grade": row["grade"],
                    "coach_id": normalize_id(row["coach_id"]),
                    "parent_ids": [normalize_id(pid) for pid in row.get("parent_ids", [])],
                    "status": row["status"],
                    "joined_on": row["joined_on"],
                    "phone": row.get("phone"),
                }

            self.parents = {}
            for row in self._read_json("parents.json"):
                pid = normalize_id(row["parent_id"])
                self.parents[pid] = {
                    "parent_id": pid,
                    "name": normalize_name(row["name"]),
                    "student_ids": [normalize_id(sid) for sid in row.get("student_ids", [])],
                    "phone": row.get("phone"),
                    "email": row.get("email"),
                }

            self.coaches = {}
            for row in self._read_json("coaches.json"):
                cid = normalize_id(row["coach_id"])
                self.coaches[cid] = {
                    "coach_id": cid,
                    "name": normalize_name(row["name"]),
                    "email": row.get("email"),
                    "student_ids": [normalize_id(sid) for sid in row.get("student_ids", [])],
                }

            self.roadmaps = {}
            for row in self._read_json("roadmaps.json"):
                sid = normalize_id(row["student_id"])
                self.roadmaps[sid] = {
                    "student_id": sid,
                    "updated_at": row["updated_at"],
                    "goals": row.get("goals", []),
                }

            # Deduplicate exact duplicate session_id entries and normalize timestamps to local tz.
            self.sessions = {}
            for row in self._read_json("sessions.json"):
                sess_id = normalize_id(row["session_id"])
                if sess_id in self.sessions:
                    continue
                start_dt = parse_iso_datetime(row["start"], self.tz)
                self.sessions[sess_id] = {
                    "session_id": sess_id,
                    "student_id": normalize_id(row["student_id"]),
                    "mentor_id": normalize_id(row["mentor_id"]),
                    "mentor_name": row["mentor_name"],
                    "type": row["type"],
                    "start": start_dt.isoformat(),
                    "duration_min": int(row["duration_min"]),
                    "status": row["status"],
                    "internal_note": row.get("internal_note"),
                    "summary_for_family": row.get("summary_for_family"),
                }

            self.progress_logs = []
            for row in self._read_json("progress_logs.json"):
                parsed_date = parse_flexible_date(row["date"])
                self.progress_logs.append(
                    {
                        "log_id": normalize_id(row["log_id"]),
                        "student_id": normalize_id(row["student_id"]),
                        "date": parsed_date.isoformat(),
                        "text": row["text"],
                        "logged_by": normalize_id(row["logged_by"]),
                    }
                )

            # Supersede older FAQs that share the exact same normalized question.
            faqs_by_question: dict[str, dict[str, Any]] = {}
            for row in self._read_json("faqs.json"):
                q_key = " ".join(row["question"].lower().split())
                existing = faqs_by_question.get(q_key)
                if existing is None or row["updated_at"] > existing["updated_at"]:
                    faqs_by_question[q_key] = dict(row)
            self.faqs = list(faqs_by_question.values())

            self.reschedule_counts = {}
            self._task_seq = 0
            self._feedback_seq = 0

            if self.actions_log_path.exists():
                self.actions_log_path.unlink()

    def next_task_id(self) -> str:
        """Generate a sequential unique task ID."""
        with self._lock:
            self._task_seq += 1
            return f"T-{self._task_seq:04d}"

    def next_feedback_id(self) -> str:
        """Generate a sequential unique feedback ID."""
        with self._lock:
            self._feedback_seq += 1
            return f"FB-{self._feedback_seq:04d}"

    def append_action_log(self, entry: dict[str, Any]) -> None:
        """Append a successful action record to actions_log.jsonl."""
        with self._lock:
            self.actions_log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.actions_log_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
