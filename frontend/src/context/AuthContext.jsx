import { createContext, useContext, useEffect, useState } from "react";
import {
  BackendApiError,
  callTool,
  fetchAgentHealth,
  fetchAuthenticatedCaller,
} from "../services/api";

const STORAGE_KEY = "alcovia_auth_session_v1";
const SUPPORTED_ROLES = new Set(["teen", "parent", "coach"]);

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [session, setSession] = useState(() => {
    try {
      const raw = sessionStorage.getItem(STORAGE_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (!parsed || !SUPPORTED_ROLES.has(parsed.role) || !parsed.callerId) {
        return null;
      }
      return parsed;
    } catch {
      return null;
    }
  });
  const [health, setHealth] = useState(null);
  const [sessionEscalations, setSessionEscalations] = useState([]);

  useEffect(() => {
    if (session) {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(session));
    } else {
      sessionStorage.removeItem(STORAGE_KEY);
    }
  }, [session]);

  const refreshHealth = async () => {
    try {
      const data = await fetchAgentHealth();
      setHealth(data);
      return data;
    } catch {
      setHealth({
        ok: false,
        agent: "unreachable",
        groq_configured: false,
        tool_server: { available: false, tools_count: 0 },
      });
      return null;
    }
  };

  useEffect(() => {
    refreshHealth();
  }, []);

  const login = async ({ callerId, role, bearerToken = "" }) => {
    const cleanId = callerId.trim().toUpperCase();
    const cleanRole = role.trim().toLowerCase();
    const cleanToken = bearerToken.trim();

    if (!SUPPORTED_ROLES.has(cleanRole)) {
      throw new BackendApiError(
        "forbidden",
        "That role cannot be selected without a verified server-side credential.",
        403
      );
    }

    const verified = await fetchAuthenticatedCaller({
      callerId: cleanId,
      role: cleanRole,
      bearerToken: cleanToken,
    });
    const verifiedAuth = {
      callerId: verified.caller_id,
      role: verified.role,
      bearerToken: cleanToken,
    };

    const data = await callTool("list_students", verifiedAuth, {});
    const students = data?.students || [];
    const next = {
      callerId: verified.caller_id,
      role: verified.role,
      bearerToken: cleanToken,
      students,
      selectedStudentId: students[0]?.student_id || null,
      backendNotice: null,
    };
    setSession(next);
    return next;
  };

  const logout = () => {
    setSession(null);
    setSessionEscalations([]);
  };

  const selectStudent = (studentId) => {
    setSession((prev) =>
      prev ? { ...prev, selectedStudentId: studentId } : prev
    );
  };

  const recordSessionEscalation = (task) => {
    setSessionEscalations((prev) => [
      { ...task, createdAt: new Date().toISOString() },
      ...prev,
    ]);
  };

  const selectedStudent =
    session?.students?.find((s) => s.student_id === session.selectedStudentId) ||
    session?.students?.[0] ||
    null;

  return (
    <AuthContext.Provider
      value={{
        session,
        health,
        selectedStudent,
        sessionEscalations,
        login,
        logout,
        selectStudent,
        refreshHealth,
        recordSessionEscalation,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider.");
  }
  return ctx;
}
