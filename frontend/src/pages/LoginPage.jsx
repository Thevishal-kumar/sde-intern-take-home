import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ChevronDown, KeyRound, Loader2, UserCheck } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { ErrorBanner } from "../components/StateNotice";

const DEMO_PRESETS = {
  parent: [
    { id: "P001", label: "Sunita Verma (Parent of Ishaan)" },
    { id: "P002", label: "Rajeev Kapoor (Parent of Diya)" },
    { id: "P004", label: "Manish Sethi (Parent of Kabir & Anaya)" },
    { id: "P015", label: "Mou Banerjee (Parent of Neil)" },
  ],
  teen: [
    { id: "ST001", label: "Ishaan Verma (Grade 8)" },
    { id: "ST003", label: "Aarav Mehta (Grade 9)" },
    { id: "ST013", label: "Arjun Malhotra (Paused)" },
    { id: "ST015", label: "Neil Banerjee (Grade 7)" },
  ],
  coach: [
    { id: "C01", label: "Ritu Saxena (Guidance Coach)" },
    { id: "C02", label: "Dev Arora (Guidance Coach)" },
    { id: "C03", label: "Pallavi Joshi (Guidance Coach)" },
  ],
};

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();

  const [role, setRole] = useState("parent");
  const [callerId, setCallerId] = useState("P001");
  const [customMode, setCustomMode] = useState(false);
  const [showAccessCode, setShowAccessCode] = useState(false);
  const [bearerToken, setBearerToken] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const handleRoleChange = (nextRole) => {
    setRole(nextRole);
    setCallerId(DEMO_PRESETS[nextRole][0].id);
    setCustomMode(false);
    setError("");
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const session = await login({ callerId, role, bearerToken });
      if (session.role === "coach") {
        navigate("/coach");
      } else {
        navigate("/dashboard");
      }
    } catch (err) {
      setError(err.message || "Unable to sign in. Please check your details.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4 py-10">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-600 text-base font-semibold text-white">
            A
          </div>
          <div>
            <h1 className="text-lg font-semibold text-slate-900">Alcovia</h1>
            <p className="text-xs text-slate-500">
              Sign in to access your mentorship portal
            </p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="mt-6 space-y-5">
          <div>
            <label className="block text-xs font-medium uppercase tracking-wide text-slate-500">
              I am a
            </label>
            <div className="mt-2 grid grid-cols-3 gap-2">
              {[
                { id: "parent", label: "Parent" },
                { id: "teen", label: "Teen" },
                { id: "coach", label: "Coach" },
              ].map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => handleRoleChange(item.id)}
                  className={`rounded-lg border px-2.5 py-2 text-xs font-medium transition-colors ${
                    role === item.id
                      ? "border-indigo-600 bg-indigo-50 text-indigo-700"
                      : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                  }`}
                >
                  {item.label}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700">
              Account
            </label>
            <select
              value={
                customMode
                  ? "__custom__"
                  : DEMO_PRESETS[role].some((p) => p.id === callerId)
                  ? callerId
                  : "__custom__"
              }
              onChange={(e) => {
                if (e.target.value === "__custom__") {
                  setCustomMode(true);
                  setCallerId("");
                } else {
                  setCustomMode(false);
                  setCallerId(e.target.value);
                }
              }}
              className="mt-1.5 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-800 focus:border-indigo-500 focus:outline-none"
            >
              {DEMO_PRESETS[role].map((preset) => (
                <option key={preset.id} value={preset.id}>
                  {preset.label}
                </option>
              ))}
              <option value="__custom__">Enter another account ID...</option>
            </select>
          </div>

          {customMode && (
            <div>
              <label className="block text-xs font-medium text-slate-700">
                Account ID
              </label>
              <div className="relative mt-1.5">
                <UserCheck className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                <input
                  type="text"
                  required
                  value={callerId}
                  onChange={(e) => setCallerId(e.target.value)}
                  placeholder="Enter your account ID"
                  className="w-full rounded-lg border border-slate-300 py-2 pl-9 pr-3 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none"
                />
              </div>
            </div>
          )}

          <div>
            <button
              type="button"
                onClick={() => setShowAccessCode((prev) => !prev)}
                className="inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-slate-800"
              >
                <ChevronDown
                  className={`h-3.5 w-3.5 transition-transform ${
                    showAccessCode ? "rotate-180" : ""
                  }`}
                />
                <span>Have an access token?</span>
              </button>

              {showAccessCode && (
                <div className="relative mt-2">
                  <KeyRound className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                  <input
                    type="password"
                    value={bearerToken}
                    onChange={(e) => setBearerToken(e.target.value)}
                    placeholder="Enter access token"
                    className="w-full rounded-lg border border-slate-300 py-2 pl-9 pr-3 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none"
                  />
                </div>
              )}
          </div>

          <ErrorBanner title="Sign in unsuccessful" message={error} />

          <button
            type="submit"
            disabled={loading}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-indigo-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-60"
          >
            {loading && <Loader2 className="h-4 w-4 animate-spin" />}
            <span>{loading ? "Signing in..." : "Sign in"}</span>
          </button>
        </form>
      </div>
    </div>
  );
}
