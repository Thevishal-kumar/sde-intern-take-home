import { useEffect, useState } from "react";
import { Filter, RotateCcw } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { BackendApiError, callTool } from "../services/api";
import { StatusBadge } from "../components/StatusBadge";
import {
  EmptyState,
  ErrorBanner,
  LoadingState,
  WarningBanner,
} from "../components/StateNotice";
import { isMilestoneOverdue } from "../utils/date";

export function RoadmapProgressPage() {
  const { session, selectedStudent } = useAuth();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [roadmap, setRoadmap] = useState(null);
  const [roadmapMissing, setRoadmapMissing] = useState(false);

  const [progress, setProgress] = useState([]);
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");
  const [progressError, setProgressError] = useState("");
  const [filtering, setFiltering] = useState(false);

  const auth = session;

  useEffect(() => {
    if (!auth || !selectedStudent) {
      setLoading(false);
      return;
    }

    let cancelled = false;
    async function load() {
      setLoading(true);
      setError("");
      setProgressError("");
      setRoadmapMissing(false);
      const sid = selectedStudent.student_id;

      try {
        const progData = await callTool("get_progress", auth, { student_id: sid });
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
          setProgress(progData.entries || []);
          setRoadmap(roadmapData);
          setRoadmapMissing(missing);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err.message || "Failed to load roadmap and progress.");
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

  const applyDateFilter = async (e) => {
    e.preventDefault();
    if (!auth || !selectedStudent) return;
    setFiltering(true);
    setProgressError("");
    try {
      const args = { student_id: selectedStudent.student_id };
      if (fromDate) args.from = fromDate;
      if (toDate) args.to = toDate;
      const data = await callTool("get_progress", auth, args);
      setProgress(data.entries || []);
    } catch (err) {
      setProgressError(err.message || "Please choose a valid date range.");
    } finally {
      setFiltering(false);
    }
  };

  const resetFilter = async () => {
    setFromDate("");
    setToDate("");
    setProgressError("");
    if (!auth || !selectedStudent) return;
    setFiltering(true);
    try {
      const data = await callTool("get_progress", auth, {
        student_id: selectedStudent.student_id,
      });
      setProgress(data.entries || []);
    } catch (err) {
      setProgressError(err.message);
    } finally {
      setFiltering(false);
    }
  };

  if (!selectedStudent) {
    return <EmptyState title="No student selected" />;
  }
  if (loading) return <LoadingState label="Loading roadmap and progress..." />;
  if (error) return <ErrorBanner message={error} />;

  const isTeen = session?.role === "teen";

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">
          {isTeen ? "My Progress & Roadmap" : "Roadmap & Progress"}
        </h1>
        <p className="text-sm text-slate-500">
          {selectedStudent.name}
          {roadmap?.updated_at && ` · Last updated ${roadmap.updated_at}`}
        </p>
      </div>

      <WarningBanner
        title="Progress Update Notice"
        items={roadmap?.warnings || []}
      />

      {/* Roadmap goals */}
      <section className="space-y-4">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
          Goals & Milestones
        </h2>
        {roadmapMissing ? (
          <EmptyState
            title="Roadmap coming soon"
            description="Your personal roadmap is being prepared and will appear here once finalized with your coach."
          />
        ) : (
          <div className="grid gap-4 lg:grid-cols-2">
            {(roadmap?.goals || []).map((goal) => (
              <div
                key={goal.goal_id}
                className="rounded-xl border border-slate-200 bg-white p-5"
              >
                <h3 className="text-base font-semibold text-slate-900">
                  {goal.title}
                </h3>
                <ul className="mt-4 divide-y divide-slate-100">
                  {(goal.milestones || []).map((m) => (
                    <li
                      key={m.milestone_id}
                      className="flex items-center justify-between gap-3 py-3 text-sm"
                    >
                      <div className="min-w-0">
                        <p className="font-medium text-slate-800">{m.title}</p>
                        <p className="text-xs text-slate-500">Due {m.due_date}</p>
                      </div>
                      <div className="flex shrink-0 items-center gap-1.5">
                        {isMilestoneOverdue(m) && <StatusBadge status="overdue" />}
                        <StatusBadge status={m.status} />
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Progress history */}
      <section className="space-y-4 rounded-xl border border-slate-200 bg-white p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-sm font-semibold text-slate-900">
            {isTeen ? "My Progress History" : "Progress History"} ({progress.length})
          </h2>

          <form
            onSubmit={applyDateFilter}
            className="flex flex-wrap items-center gap-2 text-xs"
          >
            <label className="text-slate-500">From</label>
            <input
              type="date"
              value={fromDate}
              onChange={(e) => setFromDate(e.target.value)}
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-slate-800"
            />
            <label className="text-slate-500">To</label>
            <input
              type="date"
              value={toDate}
              onChange={(e) => setToDate(e.target.value)}
              className="rounded-lg border border-slate-300 px-2.5 py-1.5 text-slate-800"
            />
            <button
              type="submit"
              disabled={filtering}
              className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-3 py-1.5 font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              <Filter className="h-3.5 w-3.5" />
              <span>Filter</span>
            </button>
            {(fromDate || toDate) && (
              <button
                type="button"
                onClick={resetFilter}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-2.5 py-1.5 font-medium text-slate-600 hover:bg-slate-50"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                <span>Clear</span>
              </button>
            )}
          </form>
        </div>

        <ErrorBanner title="Invalid Date Range" message={progressError} />

        {progress.length === 0 ? (
          <EmptyState
            title="No progress entries in this range"
            description="Adjust your date filter or check back after the next coach check-in."
          />
        ) : (
          <ul className="divide-y divide-slate-100">
            {progress.map((entry) => (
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
