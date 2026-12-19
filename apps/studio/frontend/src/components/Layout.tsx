import { useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  Archive,
  ChevronDown,
  ClipboardCheck,
  Database,
  Gauge,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  ScrollText,
  Search,
  Settings,
  ShieldCheck,
  Sun,
  Table2,
  TerminalSquare,
  UserRound,
  X,
} from "lucide-react";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { fmtDuration, shortDigest, type Tone } from "../lib/format";
import { useTheme } from "../lib/theme";
import { Dot, Spinner, StatusPill } from "./ui";
import { Logo } from "./Logo";
import { CommandPalette } from "./CommandPalette";
import { SignalStrip } from "./SignalStrip";

const NAV = [
  {
    group: "Monitor",
    items: [
      { to: "/", label: "Overview", icon: LayoutDashboard },
      { to: "/observability", label: "Observability", icon: Activity },
    ],
  },
  {
    group: "Explore",
    items: [
      { to: "/schema", label: "Schema Explorer", icon: Database },
      { to: "/data", label: "Data Browser", icon: Table2 },
      { to: "/sql", label: "SQL Workbench", icon: TerminalSquare },
    ],
  },
  {
    group: "Operate",
    items: [
      { to: "/operations", label: "Operations", icon: Gauge },
      { to: "/audit", label: "Audit Trail", icon: ShieldCheck },
      { to: "/backups", label: "Backups & Restore", icon: Archive },
      { to: "/tests", label: "Test Center", icon: ClipboardCheck },
      { to: "/logs", label: "Logs", icon: ScrollText },
    ],
  },
  {
    group: "System",
    items: [{ to: "/settings", label: "Settings", icon: Settings }],
  },
];

const TITLES: Record<string, { title: string; crumb: string }> = {
  "/": { title: "Platform overview", crumb: "Monitor" },
  "/observability": { title: "Database observability", crumb: "Monitor" },
  "/schema": { title: "Schema explorer", crumb: "Explore" },
  "/data": { title: "Data browser", crumb: "Explore" },
  "/sql": { title: "SQL workbench", crumb: "Explore" },
  "/operations": { title: "Operations center", crumb: "Operate" },
  "/audit": { title: "Audit trail", crumb: "Operate" },
  "/backups": { title: "Backups & recovery", crumb: "Operate" },
  "/tests": { title: "Test center", crumb: "Operate" },
  "/logs": { title: "Logs", crumb: "Operate" },
  "/settings": { title: "Settings", crumb: "System" },
};

const MOBILE_NAV = [
  { to: "/", label: "Home", icon: LayoutDashboard, end: true },
  { to: "/schema", label: "Schema", icon: Database, end: false },
  { to: "/sql", label: "SQL", icon: TerminalSquare, end: false },
  { to: "/operations", label: "Ops", icon: Gauge, end: false },
];

export function Layout() {
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { dark, toggle } = useTheme();
  const { user, logout } = useAuth();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [userOpen, setUserOpen] = useState(false);
  const userRef = useRef<HTMLDivElement>(null);

  const status = useQuery({
    queryKey: ["status"],
    queryFn: api.status,
    refetchInterval: 20000,
    staleTime: 10000,
    retry: 1,
  });

  useEffect(() => {
    setMobileOpen(false);
    setUserOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen(true);
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, []);

  useEffect(() => {
    if (!userOpen) return;
    const handler = (event: MouseEvent) => {
      if (userRef.current && !userRef.current.contains(event.target as Node)) {
        setUserOpen(false);
      }
    };
    window.addEventListener("mousedown", handler);
    return () => window.removeEventListener("mousedown", handler);
  }, [userOpen]);

  const health = status.data?.container.health;
  const signal = status.data
    ? status.data.database.connected
      ? health
      : "degraded"
    : undefined;
  const healthTone: Tone =
    signal === "healthy"
      ? "success"
      : signal === "starting" ||
          signal === "unhealthy" ||
          signal === "restarting" ||
          signal === "degraded"
        ? "warn"
        : signal
          ? "danger"
          : "neutral";
  const page = TITLES[location.pathname] ?? { title: "OracleDock Studio", crumb: "Workspace" };
  const displayName = user?.username ?? "operator";
  const initials = displayName.slice(0, 2).toUpperCase();

  const signOut = async () => {
    setUserOpen(false);
    await logout();
    queryClient.clear();
    navigate("/login", { replace: true });
  };

  return (
    <div className="min-h-screen">
      {mobileOpen ? (
        <div
          className="fixed inset-0 z-40 bg-slate-950/40 backdrop-blur-[2px] lg:hidden"
          onClick={() => setMobileOpen(false)}
        />
      ) : null}

      <aside
        className={`app-sidebar fixed inset-y-0 left-0 z-50 flex w-[268px] flex-col transition-transform duration-200 lg:translate-x-0 ${
          mobileOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="sidebar-brand flex items-center justify-between px-5 pb-6 pt-6">
          <Logo />
          <button
            type="button"
            className="btn btn-ghost btn-icon lg:hidden"
            onClick={() => setMobileOpen(false)}
            aria-label="Close navigation"
          >
            <X size={16} />
          </button>
        </div>

        <nav className="sidebar-nav scroll-thin flex-1 space-y-6 overflow-y-auto px-3 pb-4">
          {NAV.map((group) => (
            <div key={group.group}>
              <div className="mb-2 flex items-center gap-2 px-2.5">
                <span className="eyebrow">{group.group}</span>
                <span className="h-px flex-1 bg-[var(--border)]" />
              </div>
              <div className="space-y-0.5">
                {group.items.map((item) => (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.to === "/"}
                    className={({ isActive }) => `nav-link ${isActive ? "active" : ""}`}
                  >
                    <item.icon size={16} strokeWidth={1.85} />
                    <span>{item.label}</span>
                  </NavLink>
                ))}
              </div>
            </div>
          ))}
        </nav>

        <div className="sidebar-foot space-y-2 border-t border-[var(--border)] p-3">
          <div className="status-panel">
            <div className="status-panel-head">
              <div>
                <div className="eyebrow">Platform</div>
                <div className="mt-1 flex items-center gap-1.5 text-[11px] font-semibold">
                  <Dot tone={healthTone} pulse />
                  Local workspace
                </div>
              </div>
              {status.isLoading ? (
                <Spinner className="text-[var(--muted)]" />
              ) : (
                <StatusPill health={signal} />
              )}
            </div>
            <div className="mt-2.5 space-y-1.5 text-[10.5px]">
              <div className="flex items-center justify-between gap-2">
                <span className="muted">Database</span>
                <span
                  className={`truncate font-semibold ${
                    status.data && !status.data.database.connected ? "text-[var(--warn)]" : ""
                  }`}
                  title={status.data?.database.version ?? ""}
                >
                  {status.data?.database.connected
                    ? status.data.database.version ?? "connected"
                    : status.data
                      ? "reconnecting"
                      : "not connected"}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="muted">Uptime</span>
                <span className="font-semibold tabular">
                  {fmtDuration(status.data?.container.uptime_seconds)}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="muted">Endpoint</span>
                <span className="mono text-[9.5px]">
                  {status.data
                    ? `${status.data.endpoint.port}/${status.data.endpoint.service}`
                    : "1521/FREEPDB1"}
                </span>
              </div>
            </div>
            <div className="muted mt-2.5 border-t border-[var(--border)] pt-2 text-[9.5px]">
              v{status.data?.app.version ?? "1.0.0"} · loopback only
            </div>
          </div>

          <div className="user-strip">
            <span className="user-avatar user-avatar-sm">{initials}</span>
            <div className="min-w-0 flex-1">
              <div className="truncate text-[11px] font-semibold">{displayName}</div>
              <div className="faint truncate text-[9.5px]">{user?.role ?? "Operator"}</div>
            </div>
            <button
              type="button"
              className="btn btn-ghost btn-icon btn-icon-sm"
              onClick={() => void signOut()}
              aria-label="Sign out"
              title="Sign out"
            >
              <LogOut size={14} />
            </button>
          </div>
        </div>
      </aside>

      <div className="lg:pl-[268px]">
        <header className="app-header">
          <div className="mx-auto flex h-[66px] max-w-[1440px] items-center gap-3 px-4 sm:px-6 lg:px-10">
            <button
              type="button"
              className="btn btn-ghost btn-icon lg:hidden"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation"
            >
              <Menu size={18} />
            </button>
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-1.5 text-[9.5px] font-semibold uppercase tracking-[0.12em] text-[var(--faint)]">
                <span>{page.crumb}</span>
                <span className="opacity-50">/</span>
                <span className="text-[var(--muted)]">Workspace</span>
              </div>
              <div className="app-header-title mt-0.5 truncate text-[14.5px]">
                {page.title}
              </div>
            </div>
            <span className="hidden items-center gap-2 md:inline-flex">
              <Dot tone={healthTone} pulse={signal === "healthy"} />
              <span className="mono text-[10px] font-medium text-[var(--muted)]">
                {signal ?? "connecting"}
              </span>
            </span>
            <span className="hidden h-4 w-px bg-[var(--border)] md:block" />
            <button
              type="button"
              className="command-trigger hidden xl:flex"
              onClick={() => setPaletteOpen(true)}
              aria-label="Search the console"
            >
              <Search size={14} />
              <span className="flex-1 text-left">Search console</span>
              <span className="kbd">Ctrl K</span>
            </button>
            <button
              type="button"
              className="btn btn-ghost btn-icon theme-toggle"
              onClick={toggle}
              aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}
              title={dark ? "Light theme" : "Dark theme"}
            >
              {dark ? <Sun size={16} /> : <Moon size={16} />}
            </button>
            <div className="relative" ref={userRef}>
              <button
                type="button"
                className="user-chip"
                onClick={() => setUserOpen((current) => !current)}
                aria-haspopup="menu"
                aria-expanded={userOpen}
                aria-label="Account menu"
                data-testid="user-menu-trigger"
              >
                <span className="user-avatar">{initials}</span>
                <span className="hidden text-left sm:block">
                  <span className="block text-[11px] font-semibold leading-tight">
                    {displayName}
                  </span>
                  <span className="faint block text-[9px] leading-tight">
                    {user?.role ?? "Operator"}
                  </span>
                </span>
                <ChevronDown
                  size={13}
                  className={`text-[var(--faint)] transition-transform ${
                    userOpen ? "rotate-180" : ""
                  }`}
                />
              </button>
              {userOpen ? (
                <div className="user-menu rise-in" role="menu">
                  <div className="user-menu-head">
                    <span className="user-avatar">{initials}</span>
                    <div className="min-w-0">
                      <div className="truncate text-[12px] font-semibold">{displayName}</div>
                      <div className="faint truncate text-[10px]">
                        {user?.session.expires_at
                          ? `Session expires ${new Date(user.session.expires_at).toLocaleString()}`
                          : user?.role ?? "Operator"}
                      </div>
                    </div>
                  </div>
                  <button
                    type="button"
                    className="user-menu-item"
                    role="menuitem"
                    onClick={() => {
                      setUserOpen(false);
                      navigate("/settings");
                    }}
                  >
                    <UserRound size={14} /> Account settings
                  </button>
                  <button
                    type="button"
                    className="user-menu-item user-menu-item-danger"
                    role="menuitem"
                    onClick={() => void signOut()}
                  >
                    <LogOut size={14} /> Sign out
                  </button>
                </div>
              ) : null}
            </div>
          </div>
        </header>

        <SignalStrip
          health={signal}
          connected={status.data?.database.connected ?? false}
          service={
            status.data
              ? `${status.data.endpoint.host}:${status.data.endpoint.port}/${status.data.endpoint.service}`
              : undefined
          }
          digest={status.data?.container.image ? shortDigest(status.data.container.image) : undefined}
          version={status.data?.app.version}
        />

        <main className="mx-auto w-full max-w-[1440px] px-4 pb-28 pt-7 sm:px-6 lg:px-10 lg:pb-7">
          <div key={location.pathname} className="page-enter">
            <Outlet />
          </div>
          <footer className="mt-12 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border)] pt-4 text-[10px] text-[var(--faint)]">
            <span>OracleDock Studio Console — local operator surface</span>
            <span className="mono">read-only SQL — secrets stay in .env</span>
          </footer>
        </main>
      </div>

      <nav className="mobile-nav lg:hidden" aria-label="Primary navigation">
        {MOBILE_NAV.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            className={({ isActive }) => `mobile-nav-item ${isActive ? "active" : ""}`}
          >
            <item.icon size={18} strokeWidth={1.9} />
            <span>{item.label}</span>
          </NavLink>
        ))}
        <button type="button" className="mobile-nav-item" onClick={() => setMobileOpen(true)}>
          <Menu size={18} strokeWidth={1.9} />
          <span>More</span>
        </button>
      </nav>

      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} />
    </div>
  );
}
