import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { Activity, Bell, Boxes, FileText, LayoutDashboard, LogOut, Menu, Moon, Rocket, Settings, ShieldCheck, Sun, Terminal, Waypoints, X } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { useTheme } from "../../context/ThemeContext";
import { notificationsApi } from "../../services/endpoints";
import { cx } from "../common/ui";

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/applications", label: "Applications", icon: Boxes },
  { to: "/development", label: "Development Environment", icon: Terminal },
  { to: "/deployments", label: "Deployments", icon: Rocket },
  { to: "/monitoring", label: "Monitoring", icon: Activity },
  { to: "/api-health", label: "API Health", icon: Waypoints },
  { to: "/logs", label: "Logs", icon: FileText },
  { to: "/security", label: "Security", icon: ShieldCheck },
  { to: "/notifications", label: "Notifications", icon: Bell },
  { to: "/settings", label: "Settings", icon: Settings },
];

export default function AppLayout() {
  const { user, logout } = useAuth();
  const { theme, toggle } = useTheme();
  const nav = useNavigate();
  const loc = useLocation();
  const [open, setOpen] = useState(false);
  const [unread, setUnread] = useState(0);

  useEffect(() => setOpen(false), [loc.pathname]);
  useEffect(() => { notificationsApi.list({ unread_only: true, limit: 1 }).then((p) => setUnread(p.total)).catch(() => setUnread(0)); }, [loc.pathname]);

  const sidebar = (
    <nav className="flex h-full flex-col" aria-label="Main navigation">
      <Link to="/" className="flex h-16 items-center gap-2 px-5 text-lg font-semibold">
        <img src="/favicon.svg" alt="" className="h-7 w-7" />DeployFlow
      </Link>
      <ul className="flex-1 space-y-1 px-3 py-2">
        {NAV.map(({ to, label, icon: Icon, end }) => (
          <li key={to}>
            <NavLink to={to} end={end} className={({ isActive }) => cx("flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium", isActive ? "bg-indigo-50 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300" : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800")}>
              <Icon className="h-4 w-4" />{label}
              {to === "/notifications" && unread > 0 && <span className="ml-auto rounded-full bg-indigo-600 px-2 text-xs text-white">{unread}</span>}
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  );

  return (
    <div className="min-h-screen lg:pl-60">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 border-r border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900 lg:block">{sidebar}</aside>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-slate-900/50" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-64 bg-white dark:bg-slate-900">
            <button className="btn-ghost absolute right-2 top-3" onClick={() => setOpen(false)} aria-label="Close menu"><X className="h-5 w-5" /></button>{sidebar}
          </aside>
        </div>
      )}
      <header className="sticky top-0 z-20 flex h-16 items-center gap-3 border-b border-slate-200 bg-white/90 px-4 backdrop-blur dark:border-slate-800 dark:bg-slate-900/90 sm:px-6">
        <button className="btn-ghost lg:hidden" onClick={() => setOpen(true)} aria-label="Open menu"><Menu className="h-5 w-5" /></button>
        <div className="flex-1" />
        <button className="btn-ghost" onClick={toggle} aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}>{theme === "dark" ? <Sun className="h-5 w-5" /> : <Moon className="h-5 w-5" />}</button>
        <Link to="/settings" className="hidden text-right text-sm sm:block"><div className="font-medium leading-tight">{user?.full_name}</div><div className="text-xs text-slate-500">{user?.email}</div></Link>
        <button className="btn-secondary" onClick={async () => { await logout(); nav("/login"); }}><LogOut className="h-4 w-4" /><span className="hidden sm:inline">Sign out</span></button>
      </header>
      <main className="mx-auto max-w-7xl p-4 sm:p-6"><Outlet /></main>
    </div>
  );
}
