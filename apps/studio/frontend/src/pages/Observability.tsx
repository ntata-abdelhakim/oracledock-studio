import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Database,
  RefreshCw,
  Search,
  ShieldAlert,
} from "lucide-react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api, ApiError } from "../lib/api";
import { fmtBytes, fmtDate, fmtDuration, fmtNumber, timeAgo, type Tone } from "../lib/format";
import type {
  MonitorAlert,
  MonitorCollectionStatus,
  MonitorInvalidObject,
  MonitorLongQuery,
  MonitorOverview,
  MonitorSession,
  MonitorTablespace,
} from "../lib/types";
import {
  Badge,
  Card,
  Dot,
  EmptyState,
  ErrorState,
  InlineNote,
  PageHeader,
  Skeleton,
  Tabs,
} from "../components/ui";

const POLL = 15000;

function severityTone(severity: string | undefined): Tone {
  if (severity === "CRITICAL") return "danger";
  if (severity === "WARNING") return "warn";
  if (severity === "UNKNOWN") return "neutral";
  return "success";
}

function statusTone(status: string | undefined): Tone {
  const s = (status ?? "").toUpperCase();
  if (s === "HEALTHY" || s === "OK") return "success";
  if (s === "WARNING") return "warn";
  if (s === "CRITICAL" || s === "UNAVAILABLE") return "danger";
  return "neutral";
}

function FreshStamp({ ts, stale }: { ts: string | null | undefined; stale?: boolean }) {
  if (!ts) return <span className="faint text-[10.5px]">no data</span>;
  return (
    <span className={`text-[10.5px] ${stale ? "text-[var(--warn)]" : "faint"}`}>
      {stale ? "stale · " : ""}
      {timeAgo(ts)}
    </span>
  );
}

function MetricCard({
  label,
  value,
  unit,
  status,
  freshness,
  hint,
}: {
  label: string;
  value: string;
  unit?: string;
  status?: string;
  freshness?: { ts: string | null; stale: boolean };
  hint?: string;
}) {
  return (
    <Card soft className="p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="eyebrow">{label}</div>
        {status ? <Badge tone={statusTone(status)}>{status}</Badge> : null}
      </div>
      <div className="mt-2 flex items-baseline gap-1.5">
        <span className="text-[22px] font-bold tabular tracking-tight">{value}</span>
        {unit ? <span className="muted text-[11px]">{unit}</span> : null}
      </div>
      <div className="mt-1.5 flex items-center justify-between gap-2">
        <span className="faint truncate text-[10px]">{hint ?? ""}</span>
        {freshness ? <FreshStamp ts={freshness.ts} stale={freshness.stale} /> : null}
      </div>
    </Card>
  );
}

function SectionTitle({ title, sub }: { title: string; sub?: string }) {
  return (
    <div className="mb-3">
      <div className="card-title">{title}</div>
      {sub ? <div className="muted mt-0.5 text-[11px]">{sub}</div> : null}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Overview tab
// ---------------------------------------------------------------------------
function OverviewTab({ overview }: { overview: MonitorOverview }) {
  const health = overview.health.data ?? {};
  const sessions = overview.sessions;
  const ts = overview.tablespaces;
  const res = overview.resources;
  const uptimeSnap = useQuery({
    queryKey: ["monitor-uptime-snap"],
    queryFn: () => api.monitorHistory("uptime", undefined, undefined, 5),
    refetchInterval: POLL,
    staleTime: 10000,
  });
  const uptimeData = uptimeSnap.data?.points?.at(-1)?.data as
    | { instance_uptime_seconds?: number | null; startup_time?: string | null }
    | undefined;

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-6">
        <MetricCard
          label="Database health"
          value={overview.status}
          status={overview.status}
          freshness={{ ts: overview.health.collected_at, stale: overview.health.stale }}
          hint={health.open_mode ? `${health.open_mode} · ${health.database_role ?? ""}` : "awaiting first collection"}
        />
        <MetricCard
          label="Active sessions"
          value={fmtNumber(sessions.active)}
          unit={`/ ${fmtNumber(sessions.total)} total`}
          freshness={{ ts: sessions.collected_at, stale: sessions.stale }}
          hint={`${fmtNumber(sessions.blocked)} blocked · ${fmtNumber(sessions.long_running)} long-running`}
        />
        <MetricCard
          label="Tablespace peak"
          value={ts.max_usage_pct !== null && ts.max_usage_pct !== undefined ? `${ts.max_usage_pct}%` : "n/a"}
          freshness={{ ts: ts.collected_at, stale: ts.stale }}
          hint={ts.warning_count ? `${ts.warning_count} over warning threshold` : "all below warning"}
        />
        <MetricCard
          label="Oracle DB CPU"
          value={res.oracle_db_cpu_pct !== null && res.oracle_db_cpu_pct !== undefined ? `${res.oracle_db_cpu_pct}%` : "n/a"}
          unit="of one core"
          freshness={{ ts: res.collected_at, stale: res.stale }}
          hint="V$SYS_TIME_MODEL delta"
        />
        <MetricCard
          label="Container memory"
          value={res.container_mem_pct !== null && res.container_mem_pct !== undefined ? `${res.container_mem_pct}%` : "n/a"}
          freshness={{ ts: res.collected_at, stale: res.stale }}
          hint="docker stats vs limit"
        />
        <MetricCard
          label="Open alerts"
          value={fmtNumber(overview.alerts.open)}
          freshness={{ ts: overview.collection.last_success_at, stale: false }}
          hint={`${overview.alerts.critical} critical · ${overview.alerts.warning} warning`}
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="p-4 sm:p-5 lg:col-span-2">
          <SectionTitle
            title="Instance"
            sub="Identity, open mode and uptime — Oracle-side, distinct from container uptime"
          />
          {overview.health.status === "ok" ? (
            <div className="grid gap-x-6 gap-y-3 sm:grid-cols-2">
              {[
                ["Instance", health.instance_name],
                ["Host", health.host_name],
                ["Status", health.instance_status],
                ["Open mode", health.open_mode],
                ["Role", health.database_role],
                ["Log mode", health.log_mode],
                ["Version", health.version],
                ["Startup", fmtDate(health.startup_time)],
                ["Instance uptime", fmtDuration(uptimeData?.instance_uptime_seconds)],
                ["Probe latency", health.latency_ms !== null && health.latency_ms !== undefined ? `${health.latency_ms} ms` : "n/a"],
              ].map(([k, v]) => (
                <div key={k} className="flex items-center justify-between gap-3 border-b border-[var(--border)] pb-2">
                  <span className="muted text-[11.5px]">{k}</span>
                  <span className="mono truncate text-[11.5px] font-semibold">{v ?? "n/a"}</span>
                </div>
              ))}
            </div>
          ) : (
            <EmptyState
              icon={<Database size={22} />}
              title="Oracle metrics unavailable"
              description={overview.health.error ?? "The monitoring connection has not collected health data yet."}
            />
          )}
        </Card>

        <Card className="p-4 sm:p-5">
          <SectionTitle title="Trends" sub="Stored samples — not live queries" />
          <TrendMini metric="active_sessions" label="Active sessions" color="var(--accent)" />
          <TrendMini metric="container_mem_pct" label="Container memory %" color="var(--warn)" />
          <TrendMini metric="oracle_db_cpu_pct" label="Oracle DB CPU %" color="var(--teal, #0d9488)" />
        </Card>
      </div>

      {overview.collection.module_errors && Object.keys(overview.collection.module_errors).length > 0 ? (
        <InlineNote tone="warn">
          Some monitoring modules reported errors:{" "}
          {Object.entries(overview.collection.module_errors)
            .map(([m, e]) => `${m}: ${e}`)
            .join(" · ")}
        </InlineNote>
      ) : null}
    </div>
  );
}

function TrendMini({ metric, label, color }: { metric: string; label: string; color: string }) {
  const since = useMemo(() => new Date(Date.now() - 6 * 3600 * 1000).toISOString(), []);
  const q = useQuery({
    queryKey: ["monitor-trend", metric, since],
    queryFn: () => api.monitorHistory("resources", metric, since, 500),
    refetchInterval: POLL,
    staleTime: 10000,
  });
  const points = (q.data?.points ?? [])
    .filter((p) => p.value !== null && p.value !== undefined)
    .map((p) => ({ t: new Date(p.ts).getTime(), v: p.value as number }));
  const last = points.at(-1)?.v;
  return (
    <div className="mb-4 last:mb-0">
      <div className="mb-1 flex items-center justify-between">
        <span className="muted text-[11px]">{label}</span>
        <span className="mono text-[11px] font-semibold tabular">{last !== undefined ? `${last}` : "n/a"}</span>
      </div>
      <div className="h-[56px]">
        {points.length > 1 ? (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={points} margin={{ top: 2, right: 2, bottom: 0, left: 2 }}>
              <Line type="monotone" dataKey="v" stroke={color} strokeWidth={1.6} dot={false} isAnimationActive={false} />
              <Tooltip
                contentStyle={{ background: "var(--panel)", border: "1px solid var(--border)", borderRadius: 8, fontSize: 11 }}
                labelFormatter={(t) => fmtDate(new Date(Number(t)).toISOString())}
              />
            </LineChart>
          </ResponsiveContainer>
        ) : (
          <div className="flex h-full items-center justify-center faint text-[10.5px]">
            collecting…
          </div>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Sessions tab
// ---------------------------------------------------------------------------
function SessionsTab() {
  const [filters, setFilters] = useState({ q: "", status: "", type: "", blocked_only: false, long_only: false });
  const [offset, setOffset] = useState(0);
  const [expanded, setExpanded] = useState<number | null>(null);
  const params = useMemo(() => ({
    q: filters.q || undefined,
    status: filters.status || undefined,
    type: filters.type || undefined,
    blocked_only: filters.blocked_only || undefined,
    long_only: filters.long_only || undefined,
    limit: 100,
    offset,
  }), [filters, offset]);
  const q = useQuery({
    queryKey: ["monitor-sessions", params],
    queryFn: () => api.monitorSessions(params),
    refetchInterval: POLL,
    staleTime: 8000,
  });
  const data = q.data;
  const counts = data?.counts ?? {};

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {[
          ["Total", counts.total],
          ["User", counts.user_sessions],
          ["Active", counts.active],
          ["Blocked", counts.blocked],
          ["Inactive", counts.inactive],
          ["Background", counts.background],
          ["Long-running", counts.long_running],
        ].map(([label, value]) => (
          <Card key={label as string} soft className="p-3.5">
            <div className="eyebrow">{label}</div>
            <div className="mt-1 text-[18px] font-bold tabular">{fmtNumber(value as number | undefined)}</div>
          </Card>
        ))}
      </div>

      <Card className="p-4">
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <div className="relative min-w-[220px] flex-1">
            <Search size={13} className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--faint)]" />
            <input
              className="input pl-8"
              placeholder="Filter by user, machine, program, SQL ID…"
              value={filters.q}
              onChange={(e) => { setFilters({ ...filters, q: e.target.value }); setOffset(0); }}
            />
          </div>
          <select className="input w-auto" value={filters.status} onChange={(e) => { setFilters({ ...filters, status: e.target.value }); setOffset(0); }}>
            <option value="">Any status</option>
            <option value="ACTIVE">Active</option>
            <option value="INACTIVE">Inactive</option>
          </select>
          <select className="input w-auto" value={filters.type} onChange={(e) => { setFilters({ ...filters, type: e.target.value }); setOffset(0); }}>
            <option value="">Any type</option>
            <option value="USER">User</option>
            <option value="BACKGROUND">Background</option>
          </select>
          <label className="flex items-center gap-1.5 text-[11.5px]">
            <input type="checkbox" checked={filters.blocked_only} onChange={(e) => { setFilters({ ...filters, blocked_only: e.target.checked }); setOffset(0); }} />
            Blocked
          </label>
          <label className="flex items-center gap-1.5 text-[11.5px]">
            <input type="checkbox" checked={filters.long_only} onChange={(e) => { setFilters({ ...filters, long_only: e.target.checked }); setOffset(0); }} />
            Long-running
          </label>
          <FreshStamp ts={data?.collected_at} stale={data?.stale} />
        </div>

        {q.isLoading ? (
          <div className="space-y-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-9" />)}</div>
        ) : q.isError ? (
          <ErrorState message={(q.error as Error).message} onRetry={() => q.refetch()} />
        ) : !data?.rows?.length ? (
          <EmptyState title="No sessions in snapshot" description="The collector has not captured session rows yet, or filters exclude everything." />
        ) : (
          <div className="scroll-thin overflow-x-auto">
            <table className="data-table">
              <thead>
                <tr>
                  <th>SID</th><th>User</th><th>Status</th><th>Type</th><th>Machine</th>
                  <th>Program</th><th>SQL ID</th><th>Last call</th><th>Wait event</th><th>Blocking</th>
                </tr>
              </thead>
              <tbody>
                {data.rows.map((s: MonitorSession) => (
                  <SessionRow key={`${s.sid}-${s.serial}`} s={s} expanded={expanded === s.sid} onToggle={() => setExpanded(expanded === s.sid ? null : s.sid)} />
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data && data.total > data.limit ? (
          <div className="mt-3 flex items-center justify-between text-[11px]">
            <span className="faint">{fmtNumber(data.total)} sessions · page {Math.floor(offset / data.limit) + 1}</span>
            <div className="flex gap-2">
              <button className="btn btn-secondary btn-sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - data.limit))}>Prev</button>
              <button className="btn btn-secondary btn-sm" disabled={offset + data.limit >= data.total} onClick={() => setOffset(offset + data.limit)}>Next</button>
            </div>
          </div>
        ) : null}
      </Card>
      <InlineNote tone="neutral">
        Read-only session explorer. The observability center never kills, disconnects or alters sessions.
      </InlineNote>
    </div>
  );
}

function SessionRow({ s, expanded, onToggle }: { s: MonitorSession; expanded: boolean; onToggle: () => void }) {
  const blocked = s.blocking_session != null;
  const long = (s.last_call_et ?? 0) >= 300;
  return (
    <>
      <tr className="cursor-pointer" onClick={onToggle}>
        <td className="mono">{s.sid}<span className="faint">/{s.serial}</span></td>
        <td className="font-semibold">{s.username ?? "—"}</td>
        <td>
          <Badge tone={s.status === "ACTIVE" ? "teal" : "neutral"}>{s.status ?? "?"}</Badge>
          {blocked ? <Badge tone="danger" className="ml-1">blocked</Badge> : null}
          {long ? <Badge tone="warn" className="ml-1">long</Badge> : null}
        </td>
        <td className="muted">{s.type ?? "—"}</td>
        <td className="muted max-w-[140px] truncate">{s.machine ?? "—"}</td>
        <td className="muted max-w-[160px] truncate">{s.program ?? "—"}</td>
        <td className="mono text-[10.5px]">{s.sql_id ?? "—"}</td>
        <td className="tabular">{fmtDuration(s.last_call_et ?? undefined)}</td>
        <td className="muted max-w-[120px] truncate">{s.event ?? "—"}</td>
        <td className="mono">{s.blocking_session ?? "—"}</td>
      </tr>
      {expanded ? (
        <tr>
          <td colSpan={10} className="bg-[var(--panel-soft,#00000008)]">
            <div className="grid gap-x-6 gap-y-1.5 py-2 text-[11.5px] sm:grid-cols-3">
              <div><span className="muted">Logon:</span> <span className="mono">{fmtDate(s.logon_time)}</span></div>
              <div><span className="muted">SQL ID:</span> <span className="mono">{s.sql_id ?? "—"}</span></div>
              <div><span className="muted">Last call (s):</span> <span className="tabular">{s.last_call_et ?? "—"}</span></div>
              <div className="sm:col-span-3">
                <span className="muted">Blocking session:</span>{" "}
                <span className="mono">{s.blocking_session ?? "none detected"}</span>
              </div>
            </div>
          </td>
        </tr>
      ) : null}
    </>
  );
}

// ---------------------------------------------------------------------------
// Tablespaces tab
// ---------------------------------------------------------------------------
function TablespacesTab() {
  const q = useQuery({
    queryKey: ["monitor-tablespaces"],
    queryFn: api.monitorTablespaces,
    refetchInterval: POLL,
    staleTime: 10000,
  });
  const data = q.data;
  const [range, setRange] = useState<"1h" | "6h" | "24h" | "7d">("6h");
  const since = useMemo(() => {
    const hours = { "1h": 1, "6h": 6, "24h": 24, "7d": 168 }[range];
    return new Date(Date.now() - hours * 3600 * 1000).toISOString();
  }, [range]);
  const history = useQuery({
    queryKey: ["monitor-ts-history", since],
    queryFn: () => api.monitorHistory("tablespaces", "tablespace_usage_pct", since, 5000),
    refetchInterval: POLL,
    staleTime: 10000,
  });

  const chartData = useMemo(() => {
    const byTs = new Map<string, { t: number; [k: string]: number | string }>();
    for (const p of history.data?.points ?? []) {
      const name = String(p.dims?.tablespace ?? "?");
      const t = new Date(p.ts).getTime();
      const entry = byTs.get(`${t}`) ?? { t };
      entry[name] = p.value ?? 0;
      byTs.set(`${t}`, entry);
    }
    return [...byTs.values()].sort((a, b) => a.t - b.t);
  }, [history.data]);
  const tsNames = useMemo(() => {
    const names = new Set<string>();
    for (const p of history.data?.points ?? []) names.add(String(p.dims?.tablespace ?? "?"));
    return [...names].slice(0, 6);
  }, [history.data]);

  const renderTable = (title: string, rows: MonitorTablespace[] | undefined, contents: string) => (
    <Card className="p-4">
      <SectionTitle title={title} sub={contents === "TEMPORARY" ? "Temporary tablespace free space semantics differ; usage is indicative" : "Permanent tablespaces — allocated vs used vs free"} />
      {!rows?.length ? (
        <EmptyState title="No tablespace data" description="Waiting for the first tablespace collection or missing privileges." />
      ) : (
        <div className="scroll-thin overflow-x-auto">
          <table className="data-table">
            <thead>
              <tr>
                <th>Tablespace</th><th>Status</th><th>Allocated</th><th>Used</th><th>Free</th>
                <th>Max possible</th><th>Usage of max</th><th>Autoextend</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((t) => {
                const risk = t.risk_pct ?? t.usage_pct;
                const mb = (v: number | null | undefined) =>
                  v === null || v === undefined ? "n/a" : fmtBytes(v * 1048576);
                const riskLabel = risk === null ? "n/a"
                  : risk > 0 && risk < 0.1 ? "<0.1%" : `${risk}%`;
                return (
                <tr key={t.tablespace_name}>
                  <td className="font-semibold">{t.tablespace_name}</td>
                  <td><Badge tone={t.status_level === "CRITICAL" ? "danger" : t.status_level === "WARNING" ? "warn" : t.status_level === "OK" ? "success" : "neutral"}>{t.status_level ?? t.status ?? "?"}</Badge></td>
                  <td className="tabular">{mb(t.allocated_mb)}</td>
                  <td className="tabular">{mb(t.used_mb)}</td>
                  <td className="tabular">{mb(t.free_mb)}</td>
                  <td className="tabular muted">{t.max_possible_mb ? mb(t.max_possible_mb) : "—"}</td>
                  <td>
                    <div className="flex items-center gap-2" title={t.usage_pct !== null ? `${t.usage_pct}% of the current allocation is used` : undefined}>
                      <div className="h-1.5 w-20 overflow-hidden rounded-full bg-[var(--border)]">
                        <div
                          className="h-full rounded-full"
                          style={{
                            width: `${Math.min(risk ?? 0, 100)}%`,
                            background: (risk ?? 0) >= 90 ? "var(--danger)" : (risk ?? 0) >= 75 ? "var(--warn)" : "var(--success)",
                          }}
                        />
                      </div>
                      <div className="leading-tight">
                        <span className="tabular text-[11px] font-semibold">{riskLabel}</span>
                        {t.usage_pct !== null && t.risk_pct !== null && t.usage_pct !== t.risk_pct ? (
                          <div className="faint text-[10px] tabular">alloc {t.usage_pct}%</div>
                        ) : null}
                      </div>
                    </div>
                  </td>
                  <td className="muted text-[11px]">{t.autoext_count ? `${t.autoext_count} file(s)` : "—"}</td>
                </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );

  return (
    <div className="space-y-4">
      <Card className="p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <SectionTitle title="Usage trend" sub="Tablespace usage % over time (stored samples)" />
          <div className="flex gap-1">
            {(["1h", "6h", "24h", "7d"] as const).map((r) => (
              <button key={r} className={`tab ${range === r ? "tab-active" : ""}`} onClick={() => setRange(r)}>{r}</button>
            ))}
          </div>
        </div>
        {chartData.length > 1 && tsNames.length ? (
          <div className="h-[220px]">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={chartData} margin={{ top: 8, right: 8, bottom: 0, left: -14 }}>
                <CartesianGrid stroke="var(--border)" strokeDasharray="3 4" vertical={false} />
                <XAxis dataKey="t" tickFormatter={(t) => new Date(Number(t)).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })} tick={{ fill: "var(--faint)", fontSize: 9.5 }} axisLine={{ stroke: "var(--border)" }} tickLine={false} minTickGap={40} />
                <YAxis domain={[0, 100]} tick={{ fill: "var(--faint)", fontSize: 10 }} axisLine={false} tickLine={false} unit="%" />
                <Tooltip contentStyle={{ background: "var(--panel)", border: "1px solid var(--border)", borderRadius: 8, fontSize: 11 }} labelFormatter={(t) => fmtDate(new Date(Number(t)).toISOString())} />
                {tsNames.map((name, i) => (
                  <Line key={name} type="monotone" dataKey={name} stroke={["var(--accent)", "var(--warn)", "var(--danger)", "var(--teal, #0d9488)", "var(--faint)", "var(--accent)"][i % 6]} strokeWidth={1.5} dot={false} isAnimationActive={false} connectNulls />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <div className="flex h-[120px] items-center justify-center faint text-[11px]">No tablespace history for this range yet.</div>
        )}
      </Card>

      {renderTable("Permanent tablespaces", data?.permanent, "PERMANENT")}
      {renderTable("Temporary tablespaces", data?.temporary, "TEMPORARY")}
      <FreshStamp ts={data?.collected_at} stale={data?.stale} />
    </div>
  );
}

// ---------------------------------------------------------------------------
// Resources tab
// ---------------------------------------------------------------------------
function ResourcesTab() {
  const [range, setRange] = useState<"1h" | "6h" | "24h" | "7d">("6h");
  const since = useMemo(() => {
    const hours = { "1h": 1, "6h": 6, "24h": 24, "7d": 168 }[range];
    return new Date(Date.now() - hours * 3600 * 1000).toISOString();
  }, [range]);
  const res = useQuery({ queryKey: ["monitor-resources"], queryFn: api.monitorResources, refetchInterval: POLL, staleTime: 10000 });
  const cpu = useQuery({ queryKey: ["monitor-h-cpu", since], queryFn: () => api.monitorHistory("resources", "oracle_db_cpu_pct", since, 5000), refetchInterval: POLL, staleTime: 10000 });
  const mem = useQuery({ queryKey: ["monitor-h-mem", since], queryFn: () => api.monitorHistory("resources", "container_mem_pct", since, 5000), refetchInterval: POLL, staleTime: 10000 });
  const sess = useQuery({ queryKey: ["monitor-h-sess", since], queryFn: () => api.monitorHistory("sessions", "active_sessions", since, 5000), refetchInterval: POLL, staleTime: 10000 });

  const toPoints = (q: typeof cpu) =>
    (q.data?.points ?? []).filter((p) => p.value !== null && p.value !== undefined)
      .map((p) => ({ t: new Date(p.ts).getTime(), v: p.value as number }));

  const data = res.data;
  const oracle = data?.oracle ?? {};
  const host = data?.host ?? {};

  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-2">
        <Card className="p-4">
          <SectionTitle title="Oracle CPU" sub={oracle.db_cpu_pct_source ?? "V$SYS_TIME_MODEL DB CPU delta — percent of one core, can exceed 100"} />
          <Stat label="DB CPU total" value={oracle.db_cpu_seconds_total !== null && oracle.db_cpu_seconds_total !== undefined ? `${fmtNumber(Math.round(oracle.db_cpu_seconds_total))} s` : "n/a"} />
          <Stat label="DB CPU now" value={oracle.db_cpu_pct !== null && oracle.db_cpu_pct !== undefined ? `${oracle.db_cpu_pct}%` : "n/a"} />
          <Stat label="SGA max" value={oracle.sga_max_mb ? `${fmtNumber(Math.round(oracle.sga_max_mb))} MB` : "n/a"} />
          <Stat label="PGA in use" value={oracle.pga_inuse_mb ? `${fmtNumber(Math.round(oracle.pga_inuse_mb))} MB` : "n/a"} />
          {oracle.resource_limits ? (
            <div className="mt-3 border-t border-[var(--border)] pt-3">
              <div className="eyebrow mb-2">Resource limits</div>
              {Object.entries(oracle.resource_limits).map(([name, l]) => (
                <div key={name} className="mb-1.5 flex justify-between text-[11.5px]">
                  <span className="muted">{name}</span>
                  <span className="mono tabular">{l.current_utilization ?? "n/a"} / {l.limit_value ?? "n/a"}</span>
                </div>
              ))}
            </div>
          ) : null}
        </Card>

        <Card className="p-4">
          <SectionTitle title="Container / host" sub={host.cpu_percent_source ?? "docker stats --no-stream + inspect"} />
          {host.available === false ? (
            <EmptyState title="Container metrics unavailable" description={host.error ?? "docker stats did not return data."} />
          ) : (
            <>
              <Stat label="CPU" value={host.cpu_percent !== null && host.cpu_percent !== undefined ? `${host.cpu_percent}%` : "n/a"} />
              <Stat label="Memory" value={host.mem_percent !== null && host.mem_percent !== undefined ? `${host.mem_percent}%` : "n/a"} />
              <Stat label="Memory used / limit" value={host.mem_usage && host.mem_limit ? `${host.mem_usage} / ${host.mem_limit}` : "n/a"} />
              <Stat label="Container uptime" value={fmtDuration(host.container_uptime_seconds ?? undefined)} />
              <Stat label="Restart count" value={fmtNumber(host.restart_count ?? undefined)} />
            </>
          )}
        </Card>
      </div>

      <Card className="p-4">
        <div className="mb-3 flex items-center justify-between">
          <SectionTitle title="Trends" sub="Oracle CPU % · container memory % · active sessions" />
          <div className="flex gap-1">
            {(["1h", "6h", "24h", "7d"] as const).map((r) => (
              <button key={r} className={`tab ${range === r ? "tab-active" : ""}`} onClick={() => setRange(r)}>{r}</button>
            ))}
          </div>
        </div>
        <div className="grid gap-4 lg:grid-cols-3">
          <TrendChart title="Oracle DB CPU %" points={toPoints(cpu)} color="var(--teal, #0d9488)" />
          <TrendChart title="Container memory %" points={toPoints(mem)} color="var(--warn)" />
          <TrendChart title="Active sessions" points={toPoints(sess)} color="var(--accent)" />
        </div>
      </Card>
      <FreshStamp ts={data?.collected_at} stale={data?.stale} />
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="mb-1.5 flex items-center justify-between text-[12px]">
      <span className="muted">{label}</span>
      <span className="mono font-semibold tabular">{value}</span>
    </div>
  );
}

function TrendChart({ title, points, color }: { title: string; points: { t: number; v: number }[]; color: string }) {
  return (
    <div>
      <div className="eyebrow mb-1">{title}</div>
      <div className="h-[140px]">
        {points.length > 1 ? (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={points} margin={{ top: 4, right: 4, bottom: 0, left: -18 }}>
              <CartesianGrid stroke="var(--border)" strokeDasharray="3 4" vertical={false} />
              <XAxis dataKey="t" tickFormatter={(t) => new Date(Number(t)).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })} tick={{ fill: "var(--faint)", fontSize: 9 }} axisLine={{ stroke: "var(--border)" }} tickLine={false} minTickGap={48} />
              <YAxis tick={{ fill: "var(--faint)", fontSize: 9 }} axisLine={false} tickLine={false} width={36} />
              <Tooltip contentStyle={{ background: "var(--panel)", border: "1px solid var(--border)", borderRadius: 8, fontSize: 11 }} labelFormatter={(t) => fmtDate(new Date(Number(t)).toISOString())} />
              <Line type="monotone" dataKey="v" stroke={color} strokeWidth={1.6} dot={false} isAnimationActive={false} connectNulls />
            </LineChart>
          </ResponsiveContainer>
        ) : (
          <div className="flex h-full items-center justify-center faint text-[10.5px]">collecting…</div>
        )}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Long queries tab
// ---------------------------------------------------------------------------
function LongQueriesTab() {
  const [minSeconds, setMinSeconds] = useState<string>("");
  const q = useQuery({
    queryKey: ["monitor-longq", minSeconds],
    queryFn: () => api.monitorLongQueries({ min_seconds: minSeconds ? Number(minSeconds) : undefined, limit: 300 }),
    refetchInterval: POLL,
    staleTime: 8000,
  });
  const [open, setOpen] = useState<number | null>(null);
  const data = q.data;
  return (
    <Card className="p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <SectionTitle title="Long-running queries" sub={`Active sessions over ${data?.warn_seconds ?? 60}s (warning) / ${data?.crit_seconds ?? 300}s (critical)`} />
        <div className="flex items-center gap-2">
          <input className="input w-32" type="number" min={0} placeholder="Min seconds" value={minSeconds} onChange={(e) => setMinSeconds(e.target.value)} />
          <FreshStamp ts={data?.collected_at} stale={data?.stale} />
        </div>
      </div>
      {q.isLoading ? <div className="space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-9" />)}</div>
        : !data?.rows?.length ? (
          <EmptyState icon={<CheckCircle2 size={22} />} title="No long-running queries" description="No active session exceeds the configured threshold right now." />
        ) : (
          <div className="space-y-2">
            {data.rows.map((r: MonitorLongQuery, i: number) => (
              <div key={`${r.sid}-${r.sql_id ?? i}`} className="panel-soft p-3">
                <button className="flex w-full flex-wrap items-center gap-2 text-left" onClick={() => setOpen(open === i ? null : i)}>
                  {open === i ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
                  <Badge tone={r.severity === "CRITICAL" ? "danger" : "warn"}>{fmtDuration(r.last_call_et ?? undefined)}</Badge>
                  <span className="mono text-[11px]">sid {r.sid}/{r.serial}</span>
                  <span className="font-semibold text-[12px]">{r.username ?? "—"}</span>
                  <span className="muted max-w-[180px] truncate text-[11px]">{r.machine ?? ""}</span>
                  <span className="muted ml-auto text-[10.5px]">{r.event ?? ""}</span>
                </button>
                {open === i ? (
                  <div className="mt-2">
                    <div className="muted mb-1 text-[10.5px]">SQL ID: <span className="mono">{r.sql_id ?? "—"}</span> · program: {r.program ?? "—"}</div>
                    <pre className="code-block max-h-40 overflow-auto whitespace-pre-wrap text-[10.5px]">{r.sql_text_snippet || "(no SQL text available)"}</pre>
                  </div>
                ) : null}
              </div>
            ))}
          </div>
        )}
      <div className="muted mt-3 text-[10.5px]">{data?.note}</div>
    </Card>
  );
}

// ---------------------------------------------------------------------------
// Invalid objects tab
// ---------------------------------------------------------------------------
function ObjectsTab() {
  const [owner, setOwner] = useState("");
  const [type, setType] = useState("");
  const [q, setQ] = useState("");
  const query = useQuery({
    queryKey: ["monitor-objects", owner, type, q],
    queryFn: () => api.monitorInvalidObjects({ owner: owner || undefined, object_type: type || undefined, q: q || undefined, limit: 500 }),
    refetchInterval: 60000,
    staleTime: 30000,
  });
  const data = query.data;
  const owners = useMemo(() => [...new Set((data?.rows ?? []).map((r) => r.owner))], [data]);
  const types = useMemo(() => [...new Set((data?.rows ?? []).map((r) => r.object_type))], [data]);
  return (
    <div className="space-y-4">
      <InlineNote tone="warn">
        Invalid objects can fail at runtime or signal broken dependencies after schema changes.
        The observability center never compiles or modifies objects — inspect, then act deliberately.
      </InlineNote>
      <Card className="p-4">
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <select className="input w-auto" value={owner} onChange={(e) => setOwner(e.target.value)}>
            <option value="">All owners</option>
            {owners.map((o) => <option key={o} value={o}>{o}</option>)}
          </select>
          <select className="input w-auto" value={type} onChange={(e) => setType(e.target.value)}>
            <option value="">All types</option>
            {types.map((t) => <option key={t} value={t}>{t}</option>)}
          </select>
          <input className="input min-w-[180px] flex-1" placeholder="Filter by object name…" value={q} onChange={(e) => setQ(e.target.value)} />
          <FreshStamp ts={data?.collected_at} stale={data?.stale} />
        </div>
        {query.isLoading ? <div className="space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-9" />)}</div>
          : !data?.rows?.length ? (
            <EmptyState icon={<CheckCircle2 size={22} />} title="No invalid objects" description="All monitored objects are valid, or the collector lacks DBA_OBJECTS privileges." />
          ) : (
            <div className="scroll-thin overflow-x-auto">
              <table className="data-table">
                <thead><tr><th>Owner</th><th>Object</th><th>Type</th><th>Status</th><th>Last DDL</th></tr></thead>
                <tbody>
                  {data.rows.map((r: MonitorInvalidObject, i: number) => (
                    <tr key={`${r.owner}-${r.object_name}-${r.object_type}-${i}`}>
                      <td className="font-semibold">{r.owner}</td>
                      <td className="mono text-[11px]">{r.object_name}</td>
                      <td className="muted">{r.object_type}</td>
                      <td><Badge tone="warn">{r.status}</Badge></td>
                      <td className="muted text-[11px]">{fmtDate(r.last_ddl_time)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        <div className="muted mt-2 text-[10.5px]">{data?.total ?? 0} invalid object(s) in latest snapshot</div>
      </Card>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Alerts tab
// ---------------------------------------------------------------------------
function AlertsTab() {
  const qc = useQueryClient();
  const [state, setState] = useState("");
  const [severity, setSeverity] = useState("");
  const [openAlert, setOpenAlert] = useState<MonitorAlert | null>(null);
  const q = useQuery({
    queryKey: ["monitor-alerts", state, severity],
    queryFn: () => api.monitorAlerts({ state: state || undefined, severity: severity || undefined, limit: 300 }),
    refetchInterval: POLL,
    staleTime: 8000,
  });
  const ack = useMutation({
    mutationFn: (id: number) => api.monitorAcknowledgeAlert(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["monitor-alerts"] }),
  });
  const detail = useQuery({
    queryKey: ["monitor-alert", openAlert?.id],
    queryFn: () => api.monitorAlert(openAlert!.id),
    enabled: !!openAlert,
  });
  const shown = detail.data ?? openAlert;

  return (
    <div className="space-y-4">
      <Card className="p-4">
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <select className="input w-auto" value={state} onChange={(e) => setState(e.target.value)}>
            <option value="">All states</option>
            <option value="OPEN">Open</option>
            <option value="ACKNOWLEDGED">Acknowledged</option>
            <option value="RESOLVED">Resolved</option>
          </select>
          <select className="input w-auto" value={severity} onChange={(e) => setSeverity(e.target.value)}>
            <option value="">All severities</option>
            <option value="CRITICAL">Critical</option>
            <option value="WARNING">Warning</option>
            <option value="UNKNOWN">Unknown</option>
          </select>
          <span className="faint ml-auto text-[11px]">{q.data?.open_total ?? 0} open</span>
        </div>
        {q.isLoading ? <div className="space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-14" />)}</div>
          : !q.data?.alerts?.length ? (
            <EmptyState icon={<ShieldAlert size={22} />} title="No alerts" description="No abnormal conditions detected. Alerts appear here when thresholds are crossed." />
          ) : (
            <div className="space-y-2">
              {q.data.alerts.map((a) => (
                <button key={a.id} className="panel-soft flex w-full flex-wrap items-center gap-2 p-3 text-left" onClick={() => setOpenAlert(a)}>
                  <Badge tone={severityTone(a.severity)}>{a.severity}</Badge>
                  <span className="min-w-0 flex-1 truncate text-[12.5px] font-semibold">{a.title}</span>
                  <Badge tone={a.state === "OPEN" ? "danger" : a.state === "ACKNOWLEDGED" ? "warn" : "neutral"}>{a.state}</Badge>
                  <span className="faint text-[10.5px]">first {timeAgo(a.first_seen)} · last {timeAgo(a.last_seen)}</span>
                  {a.state === "OPEN" ? (
                    <span
                      className="btn btn-secondary btn-sm"
                      onClick={(e) => { e.stopPropagation(); ack.mutate(a.id); }}
                    >Acknowledge</span>
                  ) : null}
                </button>
              ))}
            </div>
          )}
      </Card>

      {shown ? (
        <Card className="p-4 sm:p-5">
          <div className="mb-3 flex items-start justify-between gap-3">
            <div>
              <div className="flex items-center gap-2">
                <Badge tone={severityTone(shown.severity)}>{shown.severity}</Badge>
                <span className="text-[14px] font-bold">{shown.title}</span>
              </div>
              <div className="muted mt-1 text-[11px]">
                rule <span className="mono">{shown.rule}</span> · subject <span className="mono">{shown.subject || "—"}</span> · state <span className="font-semibold">{shown.state}</span>
              </div>
            </div>
            <button className="btn btn-ghost btn-sm" onClick={() => setOpenAlert(null)}>Close</button>
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <div>
              <div className="eyebrow mb-1.5">What happened</div>
              <p className="text-[12px] leading-relaxed">{shown.diagnostics?.what}</p>
              <div className="eyebrow mb-1.5 mt-3">Why it matters</div>
              <p className="text-[12px] leading-relaxed">{shown.diagnostics?.why}</p>
            </div>
            <div>
              <div className="eyebrow mb-1.5">Potential causes <span className="faint normal-case">(hypotheses, not confirmed)</span></div>
              <ul className="list-disc space-y-1 pl-4 text-[12px]">
                {(shown.diagnostics?.causes ?? []).map((c) => <li key={c}>{c}</li>)}
              </ul>
              <div className="eyebrow mb-1.5 mt-3">Investigate</div>
              <ul className="list-disc space-y-1 pl-4 text-[12px]">
                {(shown.diagnostics?.investigate ?? []).map((c) => <li key={c}>{c}</li>)}
              </ul>
            </div>
          </div>
          <div className="mt-3 grid gap-3 border-t border-[var(--border)] pt-3 sm:grid-cols-4">
            <div><div className="faint text-[10px]">First seen</div><div className="mono text-[11px]">{fmtDate(shown.first_seen)}</div></div>
            <div><div className="faint text-[10px]">Last seen</div><div className="mono text-[11px]">{fmtDate(shown.last_seen)}</div></div>
            <div><div className="faint text-[10px]">Duration</div><div className="mono text-[11px] tabular">{fmtDuration(shown.duration_seconds ?? undefined)}</div></div>
            <div><div className="faint text-[10px]">Measurement</div><div className="mono truncate text-[10.5px]">{JSON.stringify(shown.measurement)}</div></div>
          </div>
          {shown.events?.length ? (
            <div className="mt-3">
              <div className="eyebrow mb-1.5">Lifecycle</div>
              {shown.events.map((e, i) => (
                <div key={i} className="muted flex gap-2 text-[10.5px]"><span className="mono">{fmtDate(e.ts)}</span><span className="font-semibold">{e.event}</span></div>
              ))}
            </div>
          ) : null}
        </Card>
      ) : null}
      {ack.isError ? <InlineNote tone="danger">{(ack.error as ApiError).message}</InlineNote> : null}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Collection health tab
// ---------------------------------------------------------------------------
function CollectionTab({ status }: { status: MonitorCollectionStatus | undefined }) {
  if (!status) return <div className="space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-16" />)}</div>;
  const c = status.collector;
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard label="Collector" value={c.running ? "RUNNING" : "STOPPED"} status={c.running ? "HEALTHY" : "CRITICAL"} freshness={{ ts: c.last_tick_at, stale: false }} />
        <MetricCard label="Last success" value={timeAgo(c.last_success_at)} freshness={{ ts: c.last_success_at, stale: false }} />
        <MetricCard label="Collections" value={fmtNumber(c.collection_count)} freshness={{ ts: c.last_tick_at, stale: false }} />
        <MetricCard label="Monitor user" value={status.monitor_configured ? status.monitor_user ?? "configured" : "not configured"} freshness={{ ts: null, stale: false }} hint={status.monitor_configured ? "least-privilege SELECT grants" : "set MONITOR_SCHEMA_PASSWORD in .env"} />
      </div>
      <Card className="p-4">
        <SectionTitle title="Per-module status" sub="Each module collects independently; failures never block others" />
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {Object.entries(status.modules).map(([name, m]) => (
            <div key={name} className="panel-soft flex items-center justify-between gap-2 p-3">
              <div className="min-w-0">
                <div className="text-[12px] font-semibold">{name.replace(/_/g, " ")}</div>
                <div className="faint truncate text-[10px]">{m.error ?? `collected ${timeAgo(m.collected_at)}`}</div>
              </div>
              <Badge tone={m.status === "ok" ? "success" : m.status === "degraded" ? "warn" : "danger"}>{m.status}</Badge>
            </div>
          ))}
        </div>
      </Card>
      <Card className="p-4">
        <SectionTitle title="Connection health (24h)" sub="Monitoring-connection checks recorded by the collector" />
        <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {[
            ["Checks", fmtNumber(status.connection.total_checks)],
            ["Successful", fmtNumber(status.connection.successful)],
            ["Failed", fmtNumber(status.connection.failed)],
            ["Consecutive fails", fmtNumber(status.connection.consecutive_failures)],
            ["Last success", timeAgo(status.connection.last_success_at)],
            ["Last failure", status.connection.last_failure_classification ?? "none"],
          ].map(([k, v]) => (
            <div key={k} className="panel-soft p-3">
              <div className="faint text-[10px]">{k}</div>
              <div className="mt-0.5 truncate text-[13px] font-bold tabular">{v}</div>
            </div>
          ))}
        </div>
      </Card>
      <Card className="p-4">
        <SectionTitle title="Collection intervals" sub="Seconds between collections per module — configurable via PATCH /api/monitoring/settings" />
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {Object.entries(c.intervals).map(([k, v]) => (
            <div key={k} className="flex justify-between text-[11.5px]"><span className="muted">{k.replace("interval_", "").replace(/_/g, " ")}</span><span className="mono tabular">{v}s</span></div>
          ))}
        </div>
      </Card>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------
export function Observability() {
  const [tab, setTab] = useState("overview");
  const qc = useQueryClient();
  const overview = useQuery({ queryKey: ["monitor-overview"], queryFn: api.monitorOverview, refetchInterval: POLL, staleTime: 8000 });
  const status = useQuery({ queryKey: ["monitor-collection"], queryFn: api.monitorCollectionStatus, refetchInterval: POLL, staleTime: 8000 });

  const tabs = [
    { id: "overview", label: "Overview" },
    { id: "sessions", label: "Sessions" },
    { id: "tablespaces", label: "Tablespaces" },
    { id: "resources", label: "Resources" },
    { id: "queries", label: "Long queries" },
    { id: "objects", label: "Objects" },
    { id: "alerts", label: "Alerts", count: overview.data?.alerts.open },
    { id: "collection", label: "Collection" },
  ];

  return (
    <div>
      <PageHeader
        eyebrow="Monitor"
        title="Database Observability"
        description="Continuous read-only monitoring of the Oracle instance: health, sessions, tablespace capacity, resources, invalid objects, long-running queries and explainable alerts. All metrics are measured — nothing is simulated."
        actions={
          <button className="btn btn-secondary btn-sm" onClick={() => { qc.invalidateQueries({ queryKey: ["monitor-overview"] }); qc.invalidateQueries({ queryKey: ["monitor-collection"] }); }}>
            <RefreshCw size={13} /> Refresh
          </button>
        }
      />

      {overview.isError ? (
        <ErrorState message={(overview.error as Error).message} onRetry={() => overview.refetch()} />
      ) : overview.isLoading ? (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-6">
            {[0, 1, 2, 3, 4, 5].map((i) => <Skeleton key={i} className="h-28" />)}
          </div>
          <Skeleton className="h-64" />
        </div>
      ) : overview.data ? (
        <>
          <div className="mb-5 flex flex-wrap items-center gap-3">
            <Badge tone={statusTone(overview.data.status)} className="px-3 py-1.5 text-[12px]">
              <Dot tone={statusTone(overview.data.status)} pulse />
              {overview.data.status}
            </Badge>
            <span className="faint text-[11px]">
              last successful collection <span className="mono">{timeAgo(overview.data.collection.last_success_at)}</span>
              {" · "}collector {overview.data.collection.running ? "running" : "stopped"}
            </span>
          </div>
          <Tabs tabs={tabs} value={tab} onChange={setTab} />
          <div className="mt-5">
            {tab === "overview" ? <OverviewTab overview={overview.data} /> : null}
            {tab === "sessions" ? <SessionsTab /> : null}
            {tab === "tablespaces" ? <TablespacesTab /> : null}
            {tab === "resources" ? <ResourcesTab /> : null}
            {tab === "queries" ? <LongQueriesTab /> : null}
            {tab === "objects" ? <ObjectsTab /> : null}
            {tab === "alerts" ? <AlertsTab /> : null}
            {tab === "collection" ? <CollectionTab status={status.data} /> : null}
          </div>
        </>
      ) : null}
    </div>
  );
}
