import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AlertTriangle, BookLock, Info, Users } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { callTool } from "../services/api";
import { StatusBadge } from "../components/StatusBadge";
import { EmptyState, ErrorBanner, LoadingState } from "../components/StateNotice";
import { formatSessionDateTime } from "../utils/date";

export function CoachDashboardPage() {
  const { session, selectStudent, sessionEscalations } = useAuth();
  const navigate = useNavigate();

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [internalNotes, setInternalNotes] = useState([]);
  const [internalFaqs, setInternalFaqs] = useState([]);

  useEffect(() => {
    if (!session || session.role !== "coach") {
      setLoading(false);
      return;
    }

    let cancelled = false;
    async function load() {
      setLoading(true);
      setError("");
      const auth = session;
      try {
        const studentList = session.students || [];
        const sessionResults = await Promise.all(
          studentList.map((st) =>
            callTool("list_sessions", auth, { student_id: st.student_id }).then(
              (d) => ({ student: st, sessions: d.sessions || [] })
            )
          )
        );

        const notes = [];
        for (const group of sessionResults) {
          for (const s of group.sessions) {
            if (s.internal_note) {
              notes.push({
                ...s,
                studentName: group.student.name,
              });
            }
          }
        }

        const [retFaq, slaFaq] = await Promise.all([
          callTool("search_faqs", auth, { query: "retention discount" }),
          callTool("search_faqs", auth, { query: "escalation SLA" }),
        ]);

        const faqMap = new Map();
        for (const r of [...(retFaq.results || []), ...(slaFaq.results || [])]) {
          faqMap.set(r.faq_id, r);
        }

        if (!cancelled) {
          setInternalNotes(notes);
          setInternalFaqs(Array.from(faqMap.values()));
        }
      } catch (err) {
        if (!cancelled) setError(err.message || "Failed to load coach desk.");
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    load();
    return () => {
      cancelled = true;
    };
  }, [session]);

  if (session?.role !== "coach") {
    return (
      <ErrorBanner
        title="Coach Access Only"
        message="This view is restricted to guidance coaches."
      />
    );
  }

  if (loading) return <LoadingState label="Loading coach desk..." />;
  if (error) return <ErrorBanner message={error} />;

  const students = session.students || [];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">Coach Desk</h1>
        <p className="text-sm text-slate-500">
          {students.length} assigned students
        </p>
      </div>

      {/* Assigned Students */}
      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <div className="flex items-center gap-2">
          <Users className="h-4 w-4 text-indigo-600" />
          <h2 className="text-sm font-semibold text-slate-900">Assigned Students</h2>
        </div>
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-slate-200 text-xs text-slate-500">
                <th className="pb-2 font-medium">Student</th>
                <th className="pb-2 font-medium">Grade</th>
                <th className="pb-2 font-medium">Status</th>
                <th className="pb-2 font-medium text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {students.map((st) => (
                <tr key={st.student_id}>
                  <td className="py-2.5 font-medium text-slate-900">{st.name}</td>
                  <td className="py-2.5 text-slate-600">Grade {st.grade}</td>
                  <td className="py-2.5">
                    <StatusBadge status={st.status} />
                  </td>
                  <td className="py-2.5 text-right">
                    <button
                      type="button"
                      onClick={() => {
                        selectStudent(st.student_id);
                        navigate("/dashboard");
                      }}
                      className="text-xs font-medium text-indigo-600 hover:text-indigo-700"
                    >
                      View Overview
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Internal Session Notes (Coach-Only) */}
        <section className="rounded-xl border border-slate-200 bg-white p-5">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 text-amber-600" />
            <h2 className="text-sm font-semibold text-slate-900">
              Internal Session Notes ({internalNotes.length})
            </h2>
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Confidential guidance notes visible only to coaches.
          </p>
          {internalNotes.length === 0 ? (
            <div className="mt-4">
              <EmptyState title="No internal notes" />
            </div>
          ) : (
            <ul className="mt-4 max-h-80 space-y-2.5 overflow-y-auto pr-1">
              {internalNotes.map((s) => (
                <li
                  key={s.session_id}
                  className="rounded-lg border border-amber-200 bg-amber-50/70 p-3 text-xs"
                >
                  <div className="flex items-center justify-between font-medium text-slate-800">
                    <span>{s.studentName}</span>
                    <span className="text-slate-500">
                      {formatSessionDateTime(s.start)}
                    </span>
                  </div>
                  <p className="mt-1 text-slate-700">{s.internal_note}</p>
                </li>
              ))}
            </ul>
          )}
        </section>

        {/* Internal Policies + Escalated Tasks */}
        <div className="space-y-6">
          <section className="rounded-xl border border-slate-200 bg-white p-5">
            <div className="flex items-center gap-2">
              <BookLock className="h-4 w-4 text-indigo-600" />
              <h2 className="text-sm font-semibold text-slate-900">
                Coach Guidelines
              </h2>
            </div>
            <ul className="mt-3 space-y-2.5">
              {internalFaqs.map((faq) => (
                <li key={faq.faq_id} className="rounded-lg bg-slate-50 p-3 text-xs">
                  <p className="font-semibold text-slate-900">{faq.question}</p>
                  <p className="mt-1 text-slate-700">{faq.answer}</p>
                </li>
              ))}
            </ul>
          </section>

          <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-5">
            <h2 className="text-sm font-semibold text-slate-900">
              Recent Escalations
            </h2>
            {sessionEscalations.length === 0 ? (
              <div className="flex items-start gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
                <Info className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" />
                <p>New escalations created during this session will appear here.</p>
              </div>
            ) : (
              <ul className="space-y-2">
                {sessionEscalations.map((t) => (
                  <li
                    key={t.task_id}
                    className="rounded-lg border border-slate-200 p-3 text-xs"
                  >
                    <p className="font-semibold text-slate-900">
                      {t.studentName || t.student_id} ·{" "}
                      <span className="capitalize">
                        {String(t.reason || "").replace(/_/g, " ")}
                      </span>
                    </p>
                    <p className="mt-1 text-slate-700">{t.summary}</p>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
