import { useEffect, useState } from "react";
import { CalendarClock, CheckCircle2, MessageSquarePlus, ShieldAlert } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { callTool } from "../services/api";
import { StatusBadge } from "../components/StatusBadge";
import { EmptyState, ErrorBanner, LoadingState } from "../components/StateNotice";
import { formatSessionDateTime, toIstIsoDatetime } from "../utils/date";

export function SessionsPage() {
  const { session, selectedStudent, recordSessionEscalation } = useAuth();
  const [tab, setTab] = useState("upcoming");
  const [sessions, setSessions] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [editingSession, setEditingSession] = useState(null);
  const [newLocalDateTime, setNewLocalDateTime] = useState("2026-12-28T17:30");
  const [rescheduleBusy, setRescheduleBusy] = useState(false);
  const [rescheduleError, setRescheduleError] = useState("");
  const [rescheduleSuccess, setRescheduleSuccess] = useState("");

  const [feedbackText, setFeedbackText] = useState("");
  const [feedbackBusy, setFeedbackBusy] = useState(false);
  const [feedbackError, setFeedbackError] = useState("");
  const [feedbackSuccess, setFeedbackSuccess] = useState("");

  const [escReason, setEscReason] = useState("mentor_change");
  const [escSummary, setEscSummary] = useState("");
  const [escBusy, setEscBusy] = useState(false);
  const [escError, setEscError] = useState("");
  const [escSuccess, setEscSuccess] = useState("");

  const auth = session;

  const loadSessions = async (statusFilter = tab) => {
    if (!auth || !selectedStudent) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError("");
    try {
      const args = { student_id: selectedStudent.student_id };
      if (statusFilter !== "all") {
        args.status = statusFilter;
      }
      const data = await callTool("list_sessions", auth, args);
      setSessions(data.sessions || []);
    } catch (err) {
      setError(err.message || "Failed to load sessions.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadSessions(tab);
    setEditingSession(null);
    setRescheduleError("");
    setRescheduleSuccess("");
  }, [session, selectedStudent, tab]);

  const handleReschedule = async (e) => {
    e.preventDefault();
    if (!editingSession || !auth) return;
    setRescheduleBusy(true);
    setRescheduleError("");
    setRescheduleSuccess("");
    try {
      const iso = toIstIsoDatetime(newLocalDateTime);
      const data = await callTool("reschedule_session", auth, {
        session_id: editingSession.session_id,
        new_datetime: iso,
      });
      setRescheduleSuccess(
        `Your session with ${data.session.mentor_name} has been moved to ${formatSessionDateTime(
          data.session.start
        )}.`
      );
      setEditingSession(null);
      await loadSessions(tab);
    } catch (err) {
      setRescheduleError(err.message || "Unable to reschedule session.");
    } finally {
      setRescheduleBusy(false);
    }
  };

  const handleFeedback = async (e) => {
    e.preventDefault();
    if (!auth || !selectedStudent) return;
    setFeedbackBusy(true);
    setFeedbackError("");
    setFeedbackSuccess("");
    try {
      await callTool("log_feedback", auth, {
        student_id: selectedStudent.student_id,
        text: feedbackText,
      });
      setFeedbackSuccess("Thank you! Your feedback has been submitted.");
      setFeedbackText("");
    } catch (err) {
      setFeedbackError(err.message || "Failed to submit feedback.");
    } finally {
      setFeedbackBusy(false);
    }
  };

  const handleEscalate = async (e) => {
    e.preventDefault();
    if (!auth || !selectedStudent) return;
    setEscBusy(true);
    setEscError("");
    setEscSuccess("");
    try {
      const data = await callTool("escalate_to_coach", auth, {
        student_id: selectedStudent.student_id,
        reason: escReason,
        summary: escSummary,
      });
      recordSessionEscalation({
        ...data.task,
        studentName: selectedStudent.name,
        summary: escSummary,
      });
      setEscSuccess("Your request has been sent to the guidance coach.");
      setEscSummary("");
    } catch (err) {
      setEscError(err.message || "Failed to send request to coach.");
    } finally {
      setEscBusy(false);
    }
  };

  if (!selectedStudent) return <EmptyState title="No student selected" />;

  const isTeen = session?.role === "teen";

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">
            {isTeen ? "My Sessions" : "Sessions"}
          </h1>
          <p className="text-sm text-slate-500">{selectedStudent.name}</p>
        </div>

        <div className="inline-flex rounded-lg border border-slate-200 bg-white p-1 text-xs font-medium">
          {[
            { id: "upcoming", label: "Upcoming" },
            { id: "past", label: "Past" },
            { id: "all", label: "All" },
          ].map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setTab(item.id)}
              className={`rounded-md px-3 py-1.5 transition-colors ${
                tab === item.id
                  ? "bg-indigo-600 text-white"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>

      {rescheduleSuccess && (
        <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 p-3.5 text-sm text-emerald-800">
          <CheckCircle2 className="h-4 w-4 text-emerald-600" />
          <span>{rescheduleSuccess}</span>
        </div>
      )}

      {editingSession && (
        <form
          onSubmit={handleReschedule}
          className="space-y-4 rounded-xl border border-indigo-200 bg-indigo-50/40 p-5"
        >
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900">
              Reschedule session with {editingSession.mentor_name}
            </h2>
            <button
              type="button"
              onClick={() => {
                setEditingSession(null);
                setRescheduleError("");
              }}
              className="text-xs font-medium text-slate-500 hover:text-slate-800"
            >
              Cancel
            </button>
          </div>
          <p className="text-xs text-slate-600">
            Current time: {formatSessionDateTime(editingSession.start)}. Sessions
            require at least 12 hours&apos; notice (max 3 reschedules per month,
            excluding Dec 30 – Jan 3).
          </p>
          <div className="flex flex-wrap items-center gap-3">
            <input
              type="datetime-local"
              required
              value={newLocalDateTime}
              onChange={(e) => setNewLocalDateTime(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900"
            />
            <button
              type="submit"
              disabled={rescheduleBusy}
              className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              {rescheduleBusy ? "Rescheduling..." : "Confirm New Time"}
            </button>
          </div>
          <ErrorBanner title="Cannot Reschedule" message={rescheduleError} />
        </form>
      )}

      {loading ? (
        <LoadingState label="Loading sessions..." />
      ) : error ? (
        <ErrorBanner message={error} />
      ) : sessions.length === 0 ? (
        <EmptyState
          title="No sessions found"
          description={`There are no ${tab === "all" ? "" : tab} sessions to display.`}
        />
      ) : (
        <div className="space-y-3">
          {sessions.map((s) => (
            <div
              key={s.session_id}
              className="rounded-xl border border-slate-200 bg-white p-4 sm:p-5"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <p className="text-sm font-semibold text-slate-900">
                      Mentor session with {s.mentor_name}
                    </p>
                    <StatusBadge status={s.status} />
                  </div>
                  <p className="mt-1 text-xs text-slate-500">
                    {formatSessionDateTime(s.start)} IST · {s.duration_min} minutes
                  </p>
                </div>

                {s.status === "scheduled" && (
                  <button
                    type="button"
                    onClick={() => {
                      setEditingSession(s);
                      setRescheduleError("");
                      setRescheduleSuccess("");
                    }}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    <CalendarClock className="h-3.5 w-3.5" />
                    <span>Reschedule</span>
                  </button>
                )}
              </div>

              {s.summary && (
                <p className="mt-3 rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-700">
                  <span className="font-medium text-slate-900">Session Summary: </span>
                  {s.summary}
                </p>
              )}

              {session?.role === "coach" && s.internal_note && (
                <p className="mt-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                  <span className="font-medium">Coach Internal Note: </span>
                  {s.internal_note}
                </p>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Feedback & Escalation Actions */}
      <div className="grid gap-6 lg:grid-cols-2">
        <form
          onSubmit={handleFeedback}
          className="space-y-3 rounded-xl border border-slate-200 bg-white p-5"
        >
          <div className="flex items-center gap-2">
            <MessageSquarePlus className="h-4 w-4 text-indigo-600" />
            <h2 className="text-sm font-semibold text-slate-900">
              Share Feedback
            </h2>
          </div>
          <textarea
            rows={3}
            required
            value={feedbackText}
            onChange={(e) => setFeedbackText(e.target.value)}
            placeholder="Share feedback on workshops, sessions, or pacing..."
            className="w-full rounded-lg border border-slate-300 p-2.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none"
          />
          <ErrorBanner message={feedbackError} />
          {feedbackSuccess && (
            <p className="text-xs font-medium text-emerald-700">{feedbackSuccess}</p>
          )}
          <button
            type="submit"
            disabled={feedbackBusy}
            className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {feedbackBusy ? "Submitting..." : "Submit Feedback"}
          </button>
        </form>

        <form
          onSubmit={handleEscalate}
          className="space-y-3 rounded-xl border border-slate-200 bg-white p-5"
        >
          <div className="flex items-center gap-2">
            <ShieldAlert className="h-4 w-4 text-indigo-600" />
            <h2 className="text-sm font-semibold text-slate-900">
              Contact {isTeen ? "My Coach" : "Guidance Coach"}
            </h2>
          </div>
          <select
            value={escReason}
            onChange={(e) => setEscReason(e.target.value)}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-800"
          >
            <option value="mentor_change">Mentor Change</option>
            <option value="schedule_conflict">Schedule Conflict</option>
            <option value="programme_pause">Programme Pause</option>
            <option value="wellbeing_concern">Wellbeing Concern</option>
            <option value="other">Other</option>
          </select>
          <textarea
            rows={2}
            required
            value={escSummary}
            onChange={(e) => setEscSummary(e.target.value)}
            placeholder="Describe how your coach can help..."
            className="w-full rounded-lg border border-slate-300 p-2.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none"
          />
          <ErrorBanner message={escError} />
          {escSuccess && (
            <p className="text-xs font-medium text-emerald-700">{escSuccess}</p>
          )}
          <button
            type="submit"
            disabled={escBusy}
            className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            {escBusy ? "Sending..." : "Send to Coach"}
          </button>
        </form>
      </div>
    </div>
  );
}
