import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Database,
  KeyRound,
  Moon,
  ShieldCheck,
  Sun,
  TestTube2,
  UserRound,
  Wand2,
} from "lucide-react";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useTheme } from "../lib/theme";
import { fmtDate } from "../lib/format";
import { FingerprintPanel } from "../components/FingerprintPanel";
import {
  Badge,
  Card,
  ErrorState,
  InlineNote,
  PageHeader,
  Skeleton,
  Spinner,
} from "../components/ui";
import { useToast } from "../components/Toast";

export function SettingsPage() {
  const toast = useToast();
  const queryClient = useQueryClient();
  const { dark, toggle } = useTheme();
  const { user } = useAuth();
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings, staleTime: 60000 });
  const fingerprint = useQuery({
    queryKey: ["fingerprint"],
    queryFn: () => api.fingerprint(),
    staleTime: 60000,
    retry: 1,
  });

  const ping = useMutation({
    mutationFn: api.testConnection,
    onSuccess: (result) => {
      if (result.ok) toast.push(`Connected in ${result.latency_ms} ms`, "success");
    },
    onError: (error: Error) => toast.push(error.message, "danger"),
  });

  if (settings.isError) {
    return (
      <ErrorState
        message={(settings.error as Error).message}
        onRetry={() => settings.refetch()}
      />
    );
  }

  const data = settings.data;

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow="Configure"
        title="Settings"
        description="Read-only view of the runtime configuration. Secrets stay server-side and are never sent to the browser in clear text."
        actions={
          <button type="button" className="btn btn-secondary" onClick={toggle}>
            {dark ? <Sun size={14} /> : <Moon size={14} />}
            {dark ? "Use light theme" : "Use dark theme"}
          </button>
        }
      />

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Card className="p-4 sm:p-5">
          <div className="mb-3 flex items-center justify-between gap-3">
            <div>
              <div className="card-title flex items-center gap-2">
                <UserRound size={15} className="text-[var(--muted)]" /> Operator account
              </div>
              <div className="muted text-[11px]">Single-admin access enforced by the backend</div>
            </div>
            <Badge tone="teal">
              <ShieldCheck size={11} /> session active
            </Badge>
          </div>
          <dl className="space-y-2 text-[12px]">
            <div className="flex items-center justify-between gap-3 border-b border-[var(--border)] pb-2">
              <dt className="muted">Username</dt>
              <dd className="mono">{user?.username ?? "operator"}</dd>
            </div>
            <div className="flex items-center justify-between gap-3 border-b border-[var(--border)] pb-2">
              <dt className="muted">Role</dt>
              <dd>{user?.role ?? "Administrator"}</dd>
            </div>
            <div className="flex items-center justify-between gap-3 border-b border-[var(--border)] pb-2">
              <dt className="muted">Signed in</dt>
              <dd className="mono text-[11px]">{fmtDate(user?.session.created_at)}</dd>
            </div>
            <div className="flex items-center justify-between gap-3">
              <dt className="muted">Session expires</dt>
              <dd className="mono text-[11px]">{fmtDate(user?.session.expires_at)}</dd>
            </div>
          </dl>
          <div className="mt-3">
            <InlineNote tone="neutral">
              The password is stored as a scrypt hash in <span className="code-inline">.env</span>.
              Sign-in and sign-out are written to the signed audit trail.
            </InlineNote>
          </div>
        </Card>

        <Card className="p-4 sm:p-5">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <div className="card-title flex items-center gap-2">
                <Database size={15} className="text-[var(--muted)]" /> Database connection
              </div>
              <div className="muted text-[11px]">Pooled python-oracledb connection</div>
            </div>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => ping.mutate()}
              disabled={ping.isPending}
            >
              {ping.isPending ? <Spinner /> : <TestTube2 size={13} />} Test connection
            </button>
          </div>
          {settings.isLoading || !data ? (
            <div className="space-y-2">
              {[0, 1, 2, 3].map((item) => (
                <Skeleton key={item} className="h-7" />
              ))}
            </div>
          ) : (
            <>
              <dl className="space-y-2 text-[12px]">
                <div className="flex items-center justify-between gap-3 border-b border-[var(--border)] pb-2">
                  <dt className="muted">Endpoint</dt>
                  <dd className="mono">
                    {data.connection.host}:{data.connection.port}/{data.connection.service}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-3 border-b border-[var(--border)] pb-2">
                  <dt className="muted">Schema</dt>
                  <dd className="mono">{data.connection.schema}</dd>
                </div>
                <div className="flex items-center justify-between gap-3 border-b border-[var(--border)] pb-2">
                  <dt className="muted flex items-center gap-1.5">
                    <KeyRound size={12} /> Password
                  </dt>
                  <dd>
                    {data.connection.password_configured ? (
                      <Badge tone="success">configured in .env</Badge>
                    ) : (
                      <Badge tone="danger">missing</Badge>
                    )}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-3">
                  <dt className="muted">SQL access</dt>
                  <dd>
                    <Badge tone="teal">read-only SELECT</Badge>
                  </dd>
                </div>
              </dl>
              {ping.isSuccess ? (
                <div className="mt-3">
                  <InlineNote tone="success">
                    Connected in {ping.data.latency_ms} ms · DSN{" "}
                    <span className="mono">{ping.data.dsn}</span>
                  </InlineNote>
                </div>
              ) : null}
              {ping.isError ? (
                <div className="mt-3">
                  <InlineNote tone="danger">{(ping.error as Error).message}</InlineNote>
                </div>
              ) : null}
            </>
          )}
        </Card>

        <div className="xl:col-span-2">
          <FingerprintPanel
            data={fingerprint.data}
            loading={fingerprint.isLoading || fingerprint.isFetching}
            error={(fingerprint.error as Error)?.message ?? null}
            onRetry={() => {
              void queryClient.fetchQuery({
                queryKey: ["fingerprint"],
                queryFn: () => api.fingerprint(true),
              });
            }}
          />
        </div>

        <Card className="p-4 sm:p-5">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <div className="card-title flex items-center gap-2">
                <Wand2 size={15} className="text-[var(--muted)]" /> Appearance
              </div>
              <div className="muted text-[11px]">Light-first, with a full dark mode</div>
            </div>
            <Badge tone="accent">{dark ? "dark" : "light"}</Badge>
          </div>
          <div className="grid grid-cols-3 gap-2">
            {[
              { label: "Accent", value: "var(--accent)" },
              { label: "Success", value: "var(--success)" },
              { label: "Warning", value: "var(--warn)" },
              { label: "Danger", value: "var(--danger)" },
              { label: "Teal", value: "var(--teal)" },
              { label: "Panel", value: "var(--panel-2)" },
            ].map((swatch) => (
              <div key={swatch.label} className="rounded-lg border border-[var(--border)] p-2">
                <div
                  className="mb-1.5 h-6 rounded-md border border-[var(--border)]"
                  style={{ background: swatch.value }}
                />
                <div className="faint text-[10px]">{swatch.label}</div>
              </div>
            ))}
          </div>
          <button type="button" className="btn btn-secondary mt-3 w-full" onClick={toggle}>
            {dark ? <Sun size={14} /> : <Moon size={14} />}
            Switch to {dark ? "light" : "dark"} theme
          </button>
          <div className="faint mt-2 text-center text-[10px]">
            Preference is stored locally in your browser.
          </div>
        </Card>

        <Card className="p-4 sm:p-5">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <div className="card-title">Runtime environment</div>
              <div className="muted text-[11px]">Non-secret values from the backend process</div>
            </div>
            <span className="faint text-[10px]">{data?.environment.length ?? 0} keys</span>
          </div>
          {settings.isLoading || !data ? (
            <Skeleton className="h-40" />
          ) : (
            <div className="table-wrap max-h-[420px]">
              <table className="table">
                <thead>
                  <tr>
                    <th>Key</th>
                    <th>Value</th>
                  </tr>
                </thead>
                <tbody>
                  {data.environment.map((item) => (
                    <tr key={item.key}>
                      <td className="mono font-medium text-[var(--text)]">{item.key}</td>
                      <td className="mono faint break-all">
                        {item.value}
                        {item.secret ? <Badge className="ml-2" tone="warn">masked</Badge> : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card className="p-4 sm:p-5">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <div className="card-title">Paths</div>
              <div className="muted text-[11px]">Mounted runtime locations</div>
            </div>
          </div>
          {settings.isLoading || !data ? (
            <Skeleton className="h-40" />
          ) : (
            <div className="space-y-2">
              {Object.entries(data.paths).map(([key, value]) => (
                <div key={key} className="rounded-lg border border-[var(--border)] px-3 py-2">
                  <div className="faint text-[10px] uppercase tracking-[0.12em]">{key}</div>
                  <div className="mono mt-0.5 break-all text-[11px]">{value}</div>
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card className="p-4 sm:p-5 xl:col-span-2">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <div className="card-title flex items-center gap-2">
                <ShieldCheck size={15} className="text-[var(--muted)]" /> Safety guarantees
              </div>
              <div className="muted text-[11px]">Enforced by scripts, guards and network design</div>
            </div>
            <Badge tone="success">{data?.safety.length ?? 0} rules</Badge>
          </div>
          {settings.isLoading || !data ? (
            <Skeleton className="h-24" />
          ) : (
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {data.safety.map((rule) => (
                <div
                  key={rule}
                  className="flex items-start gap-2 rounded-lg border border-[var(--border)] px-3 py-2 text-[11.5px] leading-relaxed"
                >
                  <ShieldCheck size={13} className="mt-0.5 shrink-0 text-[var(--success)]" />
                  {rule}
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      <div className="faint text-center text-[10.5px]">
        {data ? `${data.app.name} v${data.app.version}` : "OracleDock Studio"} · local-only console ·
        no telemetry
      </div>
    </div>
  );
}
