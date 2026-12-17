import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  Bot,
  Calendar,
  CheckCircle2,
  ClipboardList,
  Compass,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { BackendApiError, callTool } from "../services/api";
import { StatusBadge } from "../components/StatusBadge";
import {
  EmptyState,
  ErrorBanner,
  LoadingState,
  WarningBanner,
} from "../components/StateNotice";
import { formatSessionDateTime, isMilestoneOverdue } from "../utils/date";

export function DashboardPage() {
  const { session, selectedStudent } = useAuth();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [sessions, setSessions] = useState([]);
  const [progress, setProgress] = useState([]);
  const [roadmap, setRoadmap] = useState(null);
  const [roadmapMissing, setRoadmapMissing] = useState(false);

  useEffect(() => {
    if (!session || !selectedStudent) {
      setLoading(false);
      return;
    }

    let cancelled = false;
    async function load() {
      setLoading(true);
      setError("");
      setRoadmapMissing(false);
      const auth = session;
      const sid = selectedStudent.student_id;

      try {
        const [sessData, progData] = await Promise.all([
          callTool("list_sessions", auth, { student_id: sid, status: "upcoming" }),
          callTool("get_progress", auth, { student_id: sid }),
        ]);

        let roadmapData = null;
        let missing = false;
        try {
          roadmapData = await callTool("get_roadmap", auth, { student_id: sid });
        } catch (err) {
          if (err instanceof BackendApiError && err.code === "not_found") {
            missing = true;
          } else {
            throw err;
          }
        }

        if (!cancelled) {
          setSessions(sessData.sessions || []);
          setProgress(progData.entries || []);
          setRoadmap(roadmapData);
          setRoadmapMissing(missing);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err.message || "Failed to load dashboard.");
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    load();
    return () => {
      cancelled = true;
    };
  }, [session, selectedStudent]);

  if (!selectedStudent) {
    return (
      <EmptyState
        title="No student profile linked"
        description="Please contact your guidance coach if you expect to see a student profile here."
      />
    );
  }

  if (loading) return <LoadingState label="Loading overview..." />;
  if (error) return <ErrorBanner message={error} />;

  const isTeen = session?.role === "teen";
  const allMilestones =
    roadmap?.goals?.flatMap((g) =>
      (g.milestones || []).map((m) => ({ ...m, goalTitle: g.title }))
    ) || [];
  const pendingMilestones = allMilestones.filter((m) => m.status !== "done");
  const overdueCount = pendingMilestones.filter(isMilestoneOverdue).length;
  const recentProgress = [...progress].reverse().slice(0, 5);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">
            {isTeen ? `Welcome, ${selectedStudent.name}` : selectedStudent.name}
          </h1>
          <p className="mt-0.5 text-sm text-slate-500">
            Grade {selectedStudent.grade} · Alcovia Mentorship Program
          </p>
        </div>
        <div className="flex items-center gap-2.5">
          <StatusBadge status={selectedStudent.status} />
          <Link
            to="/assistant"
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-indigo-700"
          >
            <Bot className="h-4 w-4" />
            <span>Ask AI Assistant</span>
          </Link>
        </div>
      </div>

      <WarningBanner
        title="Needs Coach Review"
        items={roadmap?.warnings || []}
      />

      {/* Summary metrics */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <div className="flex items-center justify-between text-xs font-medium text-slate-500">
            <span>{isTeen ? "My Sessions" : "Upcoming Sessions"}</span>
            <Calendar className="h-4 w-4 text-indigo-600" />
          </div>
          <p className="mt-2 text-2xl font-semibold text-slate-900">
            {sessions.length}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            {sessions[0]
              ? `Next: ${formatSessionDateTime(sessions[0].start)}`
              : "No sessions scheduled"}
          </p>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <div className="flex items-center justify-between text-xs font-medium text-slate-500">
            <span>Pending Milestones</span>
            <Compass className="h-4 w-4 text-indigo-600" />
          </div>
          <p className="mt-2 text-2xl font-semibold text-slate-900">
            {roadmapMissing ? "—" : pendingMilestones.length}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            {roadmapMissing
              ? "Roadmap being prepared"
              : overdueCount > 0
              ? `${overdueCount} overdue`
              : "On track"}
          </p>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <div className="flex items-center justify-between text-xs font-medium text-slate-500">
            <span>Completed Milestones</span>
            <CheckCircle2 className="h-4 w-4 text-emerald-600" />
          </div>
          <p className="mt-2 text-2xl font-semibold text-slate-900">
            {roadmapMissing
              ? "—"
              : allMilestones.length - pendingMilestones.length}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            {roadmapMissing
              ? "Pending onboarding"
              : `Out of ${allMilestones.length} total`}
          </p>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <div className="flex items-center justify-between text-xs font-medium text-slate-500">
            <span>{isTeen ? "My Progress" : "Progress Updates"}</span>
            <ClipboardList className="h-4 w-4 text-indigo-600" />
          </div>
          <p className="mt-2 text-2xl font-semibold text-slate-900">
            {progress.length}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            {recentProgress[0]
              ? `Latest: ${recentProgress[0].date}`
              : "No updates yet"}
          </p>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Upcoming sessions */}
        <section className="rounded-xl border border-slate-200 bg-white p-5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900">
              {isTeen ? "My Upcoming Sessions" : "Upcoming Sessions"}
            </h2>
            <Link
              to="/sessions"
              className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:text-indigo-700"
            >
              <span>Manage</span>
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
          {sessions.length === 0 ? (
            <p className="mt-4 text-sm text-slate-500">
              No upcoming sessions scheduled.
            </p>
          ) : (
            <ul className="mt-4 divide-y divide-slate-100">
              {sessions.map((s) => (
                <li
                  key={s.session_id}
                  className="flex items-center justify-between py-3 text-sm"
                >
                  <div>
                    <p className="font-medium text-slate-900">
                      Mentor session with {s.mentor_name}
                    </p>
                    <p className="text-xs text-slate-500">
                      {formatSessionDateTime(s.start)} ({s.duration_min} min)
                    </p>
                  </div>
                  <StatusBadge status={s.status} />
                </li>
              ))}
            </ul>
          )}
        </section>

        {/* Pending roadmap milestones */}
        <section className="rounded-xl border border-slate-200 bg-white p-5">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900">
              Pending Milestones
            </h2>
            <Link
              to="/roadmap"
              className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:text-indigo-700"
            >
              <span>View roadmap</span>
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
          {roadmapMissing ? (
            <p className="mt-4 text-sm text-slate-500">
              Your personal roadmap is being prepared and will appear here soon.
            </p>
          ) : pendingMilestones.length === 0 ? (
            <p className="mt-4 text-sm text-slate-500">
              All roadmap milestones are complete.
            </p>
          ) : (
            <ul className="mt-4 divide-y divide-slate-100">
              {pendingMilestones.slice(0, 5).map((m) => (
                <li
                  key={m.milestone_id}
                  className="flex items-center justify-between gap-2 py-3 text-sm"
                >
                  <div className="min-w-0">
                    <p className="truncate font-medium text-slate-900">{m.title}</p>
                    <p className="text-xs text-slate-500">
                      {m.goalTitle} · Due {m.due_date}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5">
                    {isMilestoneOverdue(m) && <StatusBadge status="overdue" />}
                    <StatusBadge status={m.status} />
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      {/* Recent progress */}
      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-900">
            Recent Progress Activity
          </h2>
          <Link
            to="/roadmap"
            className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:text-indigo-700"
          >
            <span>Full history</span>
            <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
        {recentProgress.length === 0 ? (
          <p className="mt-4 text-sm text-slate-500">No progress updates yet.</p>
        ) : (
          <ul className="mt-4 divide-y divide-slate-100">
            {recentProgress.map((entry) => (
              <li
                key={entry.log_id}
                className="flex flex-col gap-1 py-3 text-sm sm:flex-row sm:items-center sm:justify-between"
              >
                <p className="text-slate-800">{entry.text}</p>
                <span className="shrink-0 text-xs text-slate-500">
                  {entry.date}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
