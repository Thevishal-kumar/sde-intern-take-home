import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./context/AuthContext";
import { Layout } from "./components/Layout";
import { ErrorBanner } from "./components/StateNotice";
import { LoginPage } from "./pages/LoginPage";
import { DashboardPage } from "./pages/DashboardPage";
import { AssistantPage } from "./pages/AssistantPage";
import { StudentProfilePage } from "./pages/StudentProfilePage";
import { RoadmapProgressPage } from "./pages/RoadmapProgressPage";
import { SessionsPage } from "./pages/SessionsPage";
import { CoachDashboardPage } from "./pages/CoachDashboardPage";
import { AdminDashboardPage } from "./pages/AdminDashboardPage";

function RequireAuth({ children }) {
  const { session } = useAuth();
  if (!session) {
    return <Navigate to="/login" replace />;
  }
  return children;
}

function RequireRole({
  allowedRoles,
  requireVerifiedAdmin = false,
  fallbackTitle = "Access Denied",
  fallbackMessage = "You do not have permission to view this page.",
  children,
}) {
  const { session } = useAuth();
  if (!session) {
    return <Navigate to="/login" replace />;
  }
  const roleAllowed = allowedRoles.includes(session.role);
  const adminAllowed = !requireVerifiedAdmin || session.adminVerified === true;
  if (!roleAllowed || !adminAllowed) {
    return <ErrorBanner title={fallbackTitle} message={fallbackMessage} />;
  }
  return children;
}

function DefaultRedirect() {
  const { session } = useAuth();
  if (!session) return <Navigate to="/login" replace />;
  if (session.role === "coach") return <Navigate to="/coach" replace />;
  if (session.role === "teen" || session.role === "parent") {
    return <Navigate to="/dashboard" replace />;
  }
  return <Navigate to="/login" replace />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        element={
          <RequireAuth>
            <Layout />
          </RequireAuth>
        }
      >
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="/assistant" element={<AssistantPage />} />
        <Route path="/student" element={<StudentProfilePage />} />
        <Route path="/roadmap" element={<RoadmapProgressPage />} />
        <Route path="/sessions" element={<SessionsPage />} />
        <Route
          path="/coach"
          element={
            <RequireRole
              allowedRoles={["coach"]}
              fallbackTitle="Coach Access Only"
              fallbackMessage="This view is restricted to guidance coaches."
            >
              <CoachDashboardPage />
            </RequireRole>
          }
        />
        <Route
          path="/admin"
          element={
            <RequireRole
              allowedRoles={["admin"]}
              requireVerifiedAdmin
              fallbackTitle="Administrator Access Denied"
              fallbackMessage="Administrator access is disabled because no verified server-side admin authentication is configured."
            >
              <AdminDashboardPage />
            </RequireRole>
          }
        />
      </Route>
      <Route path="*" element={<DefaultRedirect />} />
    </Routes>
  );
}
