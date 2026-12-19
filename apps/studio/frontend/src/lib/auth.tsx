import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { Navigate, Outlet, useLocation } from "react-router-dom";
import { api } from "./api";
import type { AuthUser } from "./types";
import { Spinner } from "../components/ui";
import { Logo } from "../components/Logo";

interface AuthContextValue {
  user: AuthUser | null;
  loading: boolean;
  configured: boolean | null;
  configuredUsername: string;
  login: (username: string, password: string) => Promise<AuthUser>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);
  const [configured, setConfigured] = useState<boolean | null>(null);
  const [configuredUsername, setConfiguredUsername] = useState("admin");

  useEffect(() => {
    let alive = true;
    const boot = async () => {
      try {
        const status = await api.authStatus();
        if (!alive) return;
        setConfigured(status.configured);
        setConfiguredUsername(status.username);
      } catch {
        if (alive) setConfigured(null);
      }
      try {
        const me = await api.me();
        if (alive) setUser(me);
      } catch {
        if (alive) setUser(null);
      } finally {
        if (alive) setLoading(false);
      }
    };
    void boot();
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    const handler = () => setUser(null);
    window.addEventListener("studio:unauthorized", handler);
    return () => window.removeEventListener("studio:unauthorized", handler);
  }, []);

  const login = useCallback(async (username: string, password: string) => {
    const next = await api.login(username, password);
    setUser(next);
    return next;
  }, []);

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } finally {
      setUser(null);
    }
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({ user, loading, configured, configuredUsername, login, logout }),
    [user, loading, configured, configuredUsername, login, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside AuthProvider");
  return context;
}

export function AuthSplash() {
  return (
    <div className="auth-splash">
      <Logo />
      <div className="mt-6 flex items-center gap-2 text-[12px] font-medium text-[var(--muted)]">
        <Spinner />
        Restoring your secure session…
      </div>
    </div>
  );
}

export function RequireAuth() {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <AuthSplash />;
  if (!user) {
    return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  }
  return <Outlet />;
}

export function PublicOnly({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth();
  if (loading) return <AuthSplash />;
  if (user) return <Navigate to="/" replace />;
  return <>{children}</>;
}
