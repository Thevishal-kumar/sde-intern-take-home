import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { UserRound } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { callTool } from "../services/api";
import { StatusBadge } from "../components/StatusBadge";
import { EmptyState, ErrorBanner, LoadingState } from "../components/StateNotice";

export function StudentProfilePage() {
  const { session, selectedStudent } = useAuth();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [progressCount, setProgressCount] = useState(0);
  const [latestEntry, setLatestEntry] = useState(null);
  const [sessionStats, setSessionStats] = useState({ total: 0, upcoming: 0 });

  useEffect(() => {
    if (!session || !selectedStudent) {
      setLoading(false);
      return;
    }

    let cancelled = false;
    async function load() {
      setLoading(true);
      setError("");
      const auth = session;
      const sid = selectedStudent.student_id;
      try {
        const [prog, allSess, upSess] = await Promise.all([
          callTool("get_progress", auth, { student_id: sid }),
          callTool("list_sessions", auth, { student_id: sid }),
          callTool("list_sessions", auth, { student_id: sid, status: "upcoming" }),
        ]);
        if (!cancelled) {
          const entries = prog.entries || [];
          setProgressCount(entries.length);
          setLatestEntry(entries[entries.length - 1] || null);
          setSessionStats({
            total: (allSess.sessions || []).length,
            upcoming: (upSess.sessions || []).length,
          });
        }
      } catch (err) {
        if (!cancelled) setError(err.message || "Failed to load profile.");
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
        title="No student selected"
        description="Select a student linked to your account."
      />
    );
  }

  if (loading) return <LoadingState label="Loading profile..." />;
  if (error) return <ErrorBanner message={error} />;

  const isTeen = session?.role === "teen";
  const pageTitle = isTeen
    ? "My Profile"
    : session?.role === "parent"
    ? "Child Profile"
    : "Student Profile";

  return (
    <div className="space-y-6">
      <h1 className="text-xl font-semibold text-slate-900">{pageTitle}</h1>

      <div className="rounded-xl border border-slate-200 bg-white p-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-4">
            <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
              <UserRound className="h-6 w-6" />
            </div>
            <div>
              <h2 className="text-lg font-semibold text-slate-900">
                {selectedStudent.name}
              </h2>
              <p className="text-sm text-slate-500">
                Grade {selectedStudent.grade}
              </p>
            </div>
          </div>
          <StatusBadge status={selectedStudent.status} />
        </div>

        <dl className="mt-6 grid gap-4 border-t border-slate-200 pt-5 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <dt className="text-xs font-medium text-slate-500">
              {isTeen ? "My Coach" : "Guidance Coach"}
            </dt>
            <dd className="mt-1 text-sm font-semibold text-slate-900">
              Assigned
            </dd>
          </div>
          <div>
            <dt className="text-xs font-medium text-slate-500">Program Status</dt>
            <dd className="mt-1 text-sm font-semibold capitalize text-slate-900">
              {selectedStudent.status}
            </dd>
          </div>
          <div>
            <dt className="text-xs font-medium text-slate-500">
              {isTeen ? "My Sessions" : "Sessions"}
            </dt>
            <dd className="mt-1 text-sm font-semibold text-slate-900">
              {sessionStats.upcoming} upcoming · {sessionStats.total} total
            </dd>
          </div>
          <div>
            <dt className="text-xs font-medium text-slate-500">
              {isTeen ? "My Progress" : "Progress Updates"}
            </dt>
            <dd className="mt-1 text-sm font-semibold text-slate-900">
              {progressCount} updates
            </dd>
          </div>
        </dl>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-6">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-slate-900">
            Latest Progress Note
          </h3>
          <Link
            to="/roadmap"
            className="text-xs font-medium text-indigo-600 hover:text-indigo-700"
          >
            View all progress
          </Link>
        </div>
        {latestEntry ? (
          <div className="mt-3 rounded-lg bg-slate-50 p-4 text-sm">
            <p className="text-slate-800">{latestEntry.text}</p>
            <p className="mt-1.5 text-xs text-slate-500">
              Recorded on {latestEntry.date}
            </p>
          </div>
        ) : (
          <p className="mt-3 text-sm text-slate-500">No progress updates yet.</p>
        )}
      </div>
    </div>
  );
}
