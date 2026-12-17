import { useEffect, useState } from "react";
import { Activity, AlertTriangle, ChevronDown, FileText, ShieldAlert, Users, Wrench } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { fetchAgentHealth } from "../services/api";
import { StatusBadge } from "../components/StatusBadge";
import { ErrorBanner, LoadingState } from "../components/StateNotice";

function UnavailableSectionCard({ title, detail, icon: Icon }) {
  return (
    <div className="rounded-xl border border-dashed border-slate-300 bg-white p-5">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Icon className="h-4 w-4 text-slate-500" />
          <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
        </div>
        <span className="rounded border border-slate-200 bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
          Not Connected
        </span>
      </div>
      <p className="mt-2.5 text-xs text-slate-600">{detail}</p>
    </div>
  );
}

export function AdminDashboardPage() {
  const { session } = useAuth();
  const isVerifiedAdmin =
    session?.role === "admin" && session?.adminVerified === true;

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [healthData, setHealthData] = useState(null);
  const [showDevDetails, setShowDevDetails] = useState(false);

  useEffect(() => {
    if (!isVerifiedAdmin) {
      setLoading(false);
      return;
    }

    let cancelled = false;
    async function load() {
      setLoading(true);
      setError("");
      try {
        const h = await fetchAgentHealth().catch(() => null);
        if (!cancelled) {
          setHealthData(h);
        }
      } catch (err) {
        if (!cancelled) setError(err.message || "Failed to load system status.");
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    load();
    return () => {
      cancelled = true;
    };
  }, [isVerifiedAdmin]);

  if (!isVerifiedAdmin) {
    return (
      <ErrorBanner
        title="Administrator Access Denied"
        message="Administrator access is disabled because no verified server-side admin authentication is configured."
      />
    );
  }

  if (loading) return <LoadingState label="Loading system overview..." />;
  if (error) return <ErrorBanner message={error} />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">
            System Overview
          </h1>
          <p className="text-sm text-slate-500">
            Service health and active capabilities
          </p>
        </div>

        <button
          type="button"
          onClick={() => setShowDevDetails((prev) => !prev)}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          <Wrench className="h-3.5 w-3.5" />
          <span>Developer Diagnostics</span>
          <ChevronDown
            className={`h-3.5 w-3.5 transition-transform ${
              showDevDetails ? "rotate-180" : ""
            }`}
          />
        </button>
      </div>

      {session?.backendNotice && (
        <div className="flex items-start gap-3 rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
          <p>{session.backendNotice}</p>
        </div>
      )}

      {/* Clean Service Status Summary */}
      <div className="grid gap-4 sm:grid-cols-3">
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">Student Data Service</p>
          <div className="mt-2 flex items-center justify-between">
            <span className="text-lg font-semibold text-slate-900">
              {healthData?.tool_server?.available ? "Online" : "Offline"}
            </span>
            <StatusBadge
              status={healthData?.tool_server?.available ? "success" : "error"}
            />
          </div>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">AI Assistant Service</p>
          <div className="mt-2 flex items-center justify-between">
            <span className="text-lg font-semibold text-slate-900">
              {healthData?.agent === "ready" ? "Ready" : "Offline"}
            </span>
            <StatusBadge
              status={healthData?.agent === "ready" ? "success" : "error"}
            />
          </div>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">AI Model Connection</p>
          <div className="mt-2 flex items-center justify-between">
            <span className="text-lg font-semibold text-slate-900">
              {healthData?.groq_configured ? "Connected" : "Not Configured"}
            </span>
            <StatusBadge status={healthData?.groq_configured ? "success" : "paused"} />
          </div>
        </div>
      </div>

      {/* Admin Sections Awaiting Backend Endpoints */}
      <section className="space-y-3">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">
          Administrative Modules
        </h2>
        <div className="grid gap-4 sm:grid-cols-2">
          <UnavailableSectionCard
            icon={Users}
            title="User Directory"
            detail="A global user directory endpoint is not yet implemented on the backend."
          />
          <UnavailableSectionCard
            icon={Activity}
            title="Usage Metrics"
            detail="Aggregated usage and latency telemetry are not yet exposed by the backend."
          />
          <UnavailableSectionCard
            icon={FileText}
            title="Audit Logs"
            detail="Activity logs are stored on the server, and a read endpoint is not yet available."
          />
          <UnavailableSectionCard
            icon={AlertTriangle}
            title="Data Quality Summary"
            detail="Data checks are currently shown per student on their Roadmap & Progress view."
          />
        </div>
      </section>

      {/* Collapsible Developer-Only Diagnostics (Verified Admin Only) */}
      {showDevDetails && (
        <section className="rounded-xl border border-slate-200 bg-white p-5">
          <h2 className="text-sm font-semibold text-slate-900">
            Developer Diagnostics · Assistant Health
          </h2>
          <p className="mt-2 text-xs text-slate-600">
            Tool count reported by agent health:{" "}
            {healthData?.tool_server?.tools_count ?? 0}
          </p>
        </section>
      )}
    </div>
  );
}
