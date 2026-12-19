import { useEffect, useState, type FormEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import {
  ArrowRight,
  Database,
  Eye,
  EyeOff,
  Fingerprint,
  LockKeyhole,
  Moon,
  ShieldCheck,
  Sun,
  UserRound,
} from "lucide-react";
import { useAuth } from "../lib/auth";
import { useTheme } from "../lib/theme";
import { Logo } from "../components/Logo";
import { InlineNote } from "../components/ui";

export function Login() {
  const { login, configured, configuredUsername } = useAuth();
  const { dark, toggle } = useTheme();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from;

  const [username, setUsername] = useState(configuredUsername || "admin");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [capsLock, setCapsLock] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (configuredUsername) setUsername((current) => current || configuredUsername);
  }, [configuredUsername]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (submitting) return;
    setError(null);
    setSubmitting(true);
    try {
      await login(username.trim(), password);
      const target = from && from.startsWith("/") && !from.startsWith("//") ? from : "/";
      navigate(target, { replace: true });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to sign in.");
      setPassword("");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="auth-simple">
      <div className="auth-bg" aria-hidden="true">
        <span className="auth-orb auth-orb-a" />
        <span className="auth-orb auth-orb-b" />
        <span className="auth-grid" />
      </div>

      <header className="auth-simple-top">
        <Logo />
        <button
          type="button"
          className="btn btn-ghost btn-icon theme-toggle"
          onClick={toggle}
          aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}
          title={dark ? "Light theme" : "Dark theme"}
        >
          {dark ? <Sun size={16} /> : <Moon size={16} />}
        </button>
      </header>

      <main className="auth-simple-main">
        <div className="auth-intro rise-in">
          <div className="auth-pill">
            <Database size={12} />
            <span>Oracle 26ai Free · local operator console</span>
          </div>
          <h2 className="auth-hero-title">
            Operate with confidence.
            <span> Observe with clarity.</span>
          </h2>
          <p className="auth-hero-copy">
            A secure workspace for database operations, read-only observability, and verified
            recovery.
          </p>
        </div>

        <section className="auth-simple-card rise-in">
          <div className="auth-simple-head">
            <span className="auth-lock">
              <LockKeyhole size={18} />
            </span>
            <div>
              <div className="auth-kicker">Operator console</div>
              <h1>Welcome back</h1>
              <p>Sign in to manage the OracleDock platform.</p>
            </div>
          </div>

          {configured === false ? (
            <div className="mb-4">
              <InlineNote tone="warn">
                Sign-in is not configured. Set{" "}
                <span className="code-inline">STUDIO_ADMIN_PASSWORD_HASH</span> in{" "}
                <span className="code-inline">.env</span> and restart the console.
              </InlineNote>
            </div>
          ) : null}

          <form onSubmit={submit} className="auth-form" noValidate>
            <label className="auth-field" htmlFor="username">
              <span>Username</span>
              <div className="auth-input-wrap">
                <UserRound size={15} className="auth-input-icon" />
                <input
                  id="username"
                  name="username"
                  className="input auth-input"
                  value={username}
                  onChange={(event) => setUsername(event.target.value)}
                  autoComplete="username"
                  autoCapitalize="none"
                  spellCheck={false}
                  placeholder="admin"
                  required
                />
              </div>
            </label>

            <label className="auth-field" htmlFor="password">
              <span>Password</span>
              <div className="auth-input-wrap">
                <LockKeyhole size={15} className="auth-input-icon" />
                <input
                  id="password"
                  name="password"
                  className="input auth-input auth-input-password"
                  type={showPassword ? "text" : "password"}
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  onKeyUp={(event) => setCapsLock(event.getModifierState("CapsLock"))}
                  autoComplete="current-password"
                  placeholder="Enter your password"
                  required
                />
                <button
                  type="button"
                  className="auth-eye"
                  onClick={() => setShowPassword((current) => !current)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  tabIndex={-1}
                >
                  {showPassword ? <EyeOff size={15} /> : <Eye size={15} />}
                </button>
              </div>
            </label>

            <div className="auth-form-meta">
              <span className="auth-meta-note">
                <ShieldCheck size={12} /> Secure server-side session
              </span>
              {capsLock ? <span className="auth-caps">Caps Lock is on</span> : null}
            </div>

            {error ? (
              <div className="auth-error" role="alert" data-testid="login-error">
                <span className="auth-error-dot" />
                {error}
              </div>
            ) : null}

            <button
              type="submit"
              className="btn btn-primary auth-submit"
              disabled={submitting || !username.trim() || !password}
              data-testid="login-submit"
            >
              {submitting ? "Signing in…" : "Sign in"}
              {!submitting ? <ArrowRight size={15} /> : null}
            </button>
          </form>

          <div className="auth-card-foot">
            <span>
              <Fingerprint size={12} /> {configuredUsername || "admin"} account
            </span>
            <span className="auth-card-foot-sep" />
            <span>Single-operator workspace</span>
          </div>
        </section>

        <p className="auth-help">
          OracleDock Studio · local-first · read-only observability · audit-signed
        </p>
      </main>
    </div>
  );
}
