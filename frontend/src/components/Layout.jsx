import { useState } from "react";
import { NavLink, Outlet } from "react-router-dom";
import {
  Bot,
  Calendar,
  Compass,
  LayoutDashboard,
  LogOut,
  Menu,
  UserCheck,
  UserRound,
  X,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";

function buildNavItems(role) {
  if (role === "teen") {
    return [
      { to: "/dashboard", label: "Overview", icon: LayoutDashboard },
      { to: "/assistant", label: "AI Assistant", icon: Bot },
      { to: "/student", label: "My Profile", icon: UserRound },
      { to: "/roadmap", label: "My Progress", icon: Compass },
      { to: "/sessions", label: "My Sessions", icon: Calendar },
    ];
  }

  const base = [
    { to: "/dashboard", label: "Overview", icon: LayoutDashboard },
    { to: "/assistant", label: "AI Assistant", icon: Bot },
    { to: "/student", label: "Student Profile", icon: UserRound },
    { to: "/roadmap", label: "Roadmap & Progress", icon: Compass },
    { to: "/sessions", label: "Sessions", icon: Calendar },
  ];

  if (role === "coach") {
    base.splice(1, 0, { to: "/coach", label: "Coach Desk", icon: UserCheck });
  }

  return base;
}

const ROLE_LABELS = {
  parent: "Parent Account",
  teen: "Student Account",
  coach: "Guidance Coach",
};

export function Layout() {
  const { session, health, selectedStudent, selectStudent, logout } = useAuth();
  const [mobileOpen, setMobileOpen] = useState(false);

  const navItems = buildNavItems(session?.role);
  const accountTitle =
    session?.role === "teen" && selectedStudent?.name
      ? selectedStudent.name
      : ROLE_LABELS[session?.role] || "Alcovia Member";

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between border-r border-slate-200 bg-white px-4 py-5">
      <div>
        <div className="flex items-center justify-between px-2">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-sm font-semibold text-white">
              A
            </div>
            <div>
              <p className="text-sm font-semibold text-slate-900">Alcovia</p>
              <p className="text-[11px] text-slate-500">Student Support</p>
            </div>
          </div>
          <button
            type="button"
            className="rounded-md p-1 text-slate-500 hover:bg-slate-100 lg:hidden"
            onClick={() => setMobileOpen(false)}
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="mt-6 space-y-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                onClick={() => setMobileOpen(false)}
                className={({ isActive }) =>
                  `flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                    isActive
                      ? "bg-indigo-50 text-indigo-700"
                      : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                  }`
                }
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>
      </div>

      <div className="space-y-3 border-t border-slate-200 pt-4">
        <div className="rounded-lg bg-slate-50 px-3 py-2.5">
          <p className="truncate text-sm font-medium text-slate-800">
            {accountTitle}
          </p>
          <p className="mt-0.5 text-xs capitalize text-slate-500">
            {session?.role === "teen" ? "Student" : session?.role}
          </p>
        </div>

        <button
          type="button"
          onClick={logout}
          className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium text-slate-600 hover:bg-rose-50 hover:text-rose-700"
        >
          <LogOut className="h-4 w-4" />
          <span>Sign out</span>
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-slate-50">
      <aside className="hidden w-64 shrink-0 lg:block">{sidebarContent}</aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div
            className="fixed inset-0 bg-slate-900/40"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative z-50 w-64">{sidebarContent}</aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="rounded-lg border border-slate-200 p-1.5 text-slate-600 hover:bg-slate-50 lg:hidden"
              aria-label="Open navigation"
            >
              <Menu className="h-5 w-5" />
            </button>
            {session?.students?.length > 0 && (
              <div className="flex items-center gap-2">
                <span className="text-xs font-medium text-slate-500">
                  {session.role === "parent" ? "Child:" : "Student:"}
                </span>
                {session.students.length > 1 ? (
                  <select
                    value={selectedStudent?.student_id || ""}
                    onChange={(e) => selectStudent(e.target.value)}
                    className="rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-sm font-medium text-slate-800 focus:border-indigo-500 focus:outline-none"
                  >
                    {session.students.map((s) => (
                      <option key={s.student_id} value={s.student_id}>
                        {s.name} (Grade {s.grade})
                      </option>
                    ))}
                  </select>
                ) : (
                  <span className="text-sm font-medium text-slate-900">
                    {selectedStudent?.name}
                  </span>
                )}
              </div>
            )}
          </div>

          {health && !health.ok && (
            <div className="flex items-center gap-2 rounded-full border border-amber-200 bg-amber-50 px-3 py-1 text-xs text-amber-800">
              <span className="h-2 w-2 rounded-full bg-amber-500" />
              <span>Service connecting...</span>
            </div>
          )}
        </header>

        <main className="flex-1 p-4 sm:p-6">
          <div className="mx-auto max-w-6xl">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
