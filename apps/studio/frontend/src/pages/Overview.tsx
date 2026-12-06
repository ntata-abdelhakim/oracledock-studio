import { Link, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  Archive,
  ArrowRight,
  ArrowUpRight,
  CheckCircle2,
  CircleDashed,
  Database,
  HardDrive,
  Layers,
  Server,
  ShieldCheck,
  Table2,
  TerminalSquare,
  XCircle,
} from "lucide-react";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../lib/api";
import { useTheme } from "../lib/theme";
import {
  fmtBytes,
  fmtDuration,
  fmtNumber,
  shortDigest,
  timeAgo,
} from "../lib/format";
import type { MonitorOverview, TableInfo } from "../lib/types";
import { GuaranteeRibbon } from "../components/GuaranteeRibbon";
import { HealthPanel } from "../components/HealthPanel";
import {
  Badge,
  Card,
  ErrorState,
  InlineNote,
  PageSkeleton,
  Skeleton,
  StatusPill,
} from "../components/ui";

function RowsTooltip({
  active,
  payload,
}: {
  active?: boolean;
  payload?: Array<{ payload: TableInfo }>;
}) {
  if (!active || !payload?.length) return null;
  const table = payload[0].payload;
  return (
    <div className="panel-flat px-3 py-2 text-[11.5px]">
      <div className="font-semibold">{table.name}</div>
      <div className="muted mt-0.5">
        {fmtNumber(table.rows)} rows · {fmtBytes(table.size_bytes)}
      </div>
    </div>
  );
}

function Stat({
  icon: Icon,
  label,
  value,
  hint,
  to,
}: {
  icon: typeof Database;
  label: string;
  value: string;
  hint: string;
  to: string;
}) {
  return (
    <Link to={to} className="metric-cell group">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="stat-label">{label}</div>
          <div className="stat-value mt-2">{value}</div>
        </div>
        <span className="icon-tile">
          <Icon size={15} />
        </span>
      </div>
      <div className="mt-3 flex items-end justify-between gap-2 border-t border-[var(--border)] pt-2.5">
        <div className="faint text-[11px] leading-relaxed">{hint}</div>
        <ArrowUpRight
          size={14}
          className="shrink-0 text-[var(--faint)] transition group-hover:text-[var(--accent)]"
        />
      </div>
    </Link>
  );
}

export function Overview() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { dark } = useTheme();
  const status = useQuery({
    queryKey: ["status"],
    queryFn: api.status,
    refetchInterval: 20000,
    staleTime: 10000,
    retry: 1,
  });
  const acceptance = useQuery({
    queryKey: ["acceptance"],
    queryFn: api.acceptance,
    refetchInterval: 60000,
  });
  const health = useQuery({
    queryKey: ["health"],
    queryFn: () => api.health(),
    refetchInterval: 20000,
    staleTime: 10000,
    retry: 1,
  });
  const audit = useQuery({
    queryKey: ["audit", 8],
    queryFn: () => api.audit(8),
    refetchInterval: 30000,
  });
  const monitor = useQuery({
    queryKey: ["monitor-overview"],
    queryFn: api.monitorOverview,
    refetchInterval: 30000,
    staleTime: 15000,
    retry: 1,
  });

  if (status.isLoading) return <PageSkeleton />;
  if (status.isError || !status.data) {
    return (
      <ErrorState
        message={(status.error as Error)?.message ?? "The platform status endpoint is unavailable."}
        onRetry={() => status.refetch()}
      />
    );
  }

  const data = status.data;
  const { container, database, disk, volume, endpoint } = data;
  const containerHealthy = container.health === "healthy";
  const dbConnected = database.connected;
  const operational = containerHealthy && dbConnected;
  const items = acceptance.data?.items ?? [];
  const passed = acceptance.data?.summary.passed ?? 0;
  const total = acceptance.data?.summary.total ?? 6;
  const acceptanceLoading = acceptance.isLoading && !acceptance.data;
  const chartData = [...database.tables].sort((a, b) => (b.rows ?? 0) - (a.rows ?? 0));
  const chartFrom = dark ? "#ff8a64" : "#ff6b45";
  const chartTo = dark ? "#ff5c35" : "#e24a24";

  return (
    <div className="space-y-4">
      <Card className="hero-panel p-0">
        <div className="hero-mark" aria-hidden="true">
          26ai
        </div>
        <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1.42fr)_minmax(0,1fr)]">
          <div className="p-6 sm:p-8 lg:p-10">
            <div className="flex flex-wrap items-center gap-2.5">
              <Badge tone="accent">Live platform</Badge>
              <StatusPill health={container.health} />
              <Badge tone={dbConnected ? "success" : "warn"}>
                {dbConnected ? "DB connected" : "DB reconnecting"}
              </Badge>
              <span className="text-[10.5px] font-medium text-[var(--faint)]">
                up {fmtDuration(container.uptime_seconds)}
              </span>
            </div>
            <div className="eyebrow mt-7">Live container</div>
            <h1 className="mt-2 text-[38px] font-semibold leading-[1.02] tracking-[-0.06em] sm:text-[50px]">
              Live database.
              <br />
              <span className="text-[var(--accent)]">Proven guarantees.</span>
            </h1>
            <p className="muted mt-4 max-w-xl text-[12.5px] leading-relaxed">
              Operate the container, inspect the live schema, run guarded SQL, and verify
              persistence and recovery from one deliberately narrow console.
            </p>
            <div className="mt-6 flex flex-wrap gap-2">
              <Link to="/sql" className="btn btn-primary">
                <TerminalSquare size={15} /> Open workbench
              </Link>
              <Link to="/tests" className="btn btn-secondary">
                <ShieldCheck size={15} /> Run acceptance
              </Link>
              <Link to="/backups" className="btn btn-ghost">
                View backups <ArrowRight size={14} />
              </Link>
            </div>
            <div className="mt-8 flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-[var(--border)] pt-4 text-[10.5px] font-medium text-[var(--muted)]">
              <span className="flex items-center gap-1.5">
                {acceptanceLoading ? (
                  <CircleDashed size={12} className="text-[var(--warn)]" />
                ) : (
                  <CheckCircle2 size={12} className="text-[var(--success)]" />
                )}
                {acceptanceLoading ? "checking acceptance" : `${passed}/${total} acceptance`}
              </span>
              <span className="hidden h-3 w-px bg-[var(--border)] sm:block" />
              <span>
                {dbConnected
                  ? `${database.tables.length} tables · ${fmtNumber(database.total_rows)} rows`
                  : "schema counts paused"}
              </span>
              <span className="hidden h-3 w-px bg-[var(--border)] sm:block" />
              <span className="normal-case tracking-normal">Loopback only · no telemetry</span>
            </div>
          </div>

          <div className="runtime-panel p-5 sm:p-6 lg:p-7">
            <div className="flex items-center justify-between gap-3">
              <div>
                <div className="eyebrow">Runtime snapshot</div>
                <div className="mt-1 text-[11px] font-semibold text-[var(--text-soft)]">
                  {operational ? "All systems nominal" : "Attention required"}
                </div>
              </div>
              <span className="flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--panel)] px-2.5 py-1 text-[10px] font-semibold text-[var(--muted)]">
                <span className={`dot ${operational ? "dot-success dot-pulse" : "dot-warn"}`} />
                {operational ? "live" : "degraded"}
              </span>
            </div>
            <div className="mt-3">
              {[
                {
                  icon: Server,
                  label: "Endpoint",
                  value: `${endpoint.port}/${endpoint.service}`,
                  sub: endpoint.host,
                },
                {
                  icon: Database,
                  label: "Database",
                  value: database.connected ? "READ WRITE" : "offline",
                  sub: database.version ?? "not connected",
                },
                {
                  icon: Layers,
                  label: "Image",
                  value: shortDigest(container.image),
                  sub: "digest-pinned",
                },
                {
                  icon: HardDrive,
                  label: "Volume",
                  value: volume.exists ? "preserved" : "missing",
                  sub: volume.name,
                },
              ].map((tile) => (
                <div key={tile.label} className="runtime-row">
                  <span className="runtime-icon">
                    <tile.icon size={14} />
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="text-[10px] font-semibold text-[var(--muted)]">
                      {tile.label}
                    </div>
                    <div className="mt-0.5 truncate text-[11.5px] font-bold" title={String(tile.value)}>
                      {tile.value}
                    </div>
                    <div className="faint mt-0.5 truncate text-[10.5px]" title={tile.sub}>
                      {tile.sub}
                    </div>
                  </div>
                </div>
              ))}
            </div>
            <Link
              to="/settings"
              className="mt-4 inline-flex items-center gap-1.5 text-[10.5px] font-bold text-[var(--accent)] transition hover:gap-2.5"
            >
              Inspect configuration <ArrowRight size={12} />
            </Link>
          </div>
        </div>
      </Card>

      <GuaranteeRibbon
        image={shortDigest(container.image)}
        volume={volume.name}
        dumps={acceptance.data?.dumps ?? 0}
        passed={passed}
        total={total}
        loading={acceptanceLoading}
      />

      <HealthPanel
        data={health.data}
        loading={health.isLoading || health.isFetching}
        error={(health.error as Error)?.message ?? null}
        onRetry={() => {
          void queryClient.fetchQuery({
            queryKey: ["health"],
            queryFn: () => api.health(true),
          });
        }}
      />

      {monitor.data ? (
        <MonitorSummary overview={monitor.data} />
      ) : monitor.isLoading ? (
        <Skeleton className="h-24" />
      ) : null}

      {!dbConnected ? (
        <InlineNote tone="warn">
          The container is up, but the database connection is re-establishing. Schema counts and
          queries will refresh automatically when the pool reconnects.
        </InlineNote>
      ) : null}

      <div className="section-heading">
        <div>
          <div className="eyebrow">Platform state</div>
          <h2 className="mt-1 text-[19px] font-semibold tracking-[-0.035em]">
            Signals and guarantees
          </h2>
        </div>
        <span className="faint mono text-[10.5px]">refreshed {timeAgo(status.data?.generated_at)}</span>
      </div>

      <div className="metrics-rail">
        <Stat
          icon={Table2}
          label="Tables"
          value={dbConnected ? fmtNumber(database.tables.length) : "—"}
          hint={dbConnected ? `${fmtNumber(database.total_rows)} rows across ${database.schema}` : "waiting for database"}
          to="/schema"
        />
        <Stat
          icon={Layers}
          label="Schema size"
          value={dbConnected ? fmtBytes(database.schema_size_bytes) : "—"}
          hint={dbConnected ? `tablespace quota ${database.quota[0] ? fmtBytes(database.quota[0].bytes) : "n/a"}` : "waiting for database"}
          to="/schema"
        />
        <Stat
          icon={Archive}
          label="Backups"
          value={acceptanceLoading ? "—" : fmtNumber(acceptance.data?.dumps ?? 0)}
          hint={acceptanceLoading ? "Loading Data Pump evidence" : "Data Pump dumps with SHA-256 checksums"}
          to="/backups"
        />
        <Stat
          icon={HardDrive}
          label="Disk free"
          value={`${disk.free_gb.toFixed(1)} GB`}
          hint={`warnings below 10 GB · ${containerHealthy ? "operational" : "attention"}`}
          to="/settings"
        />
      </div>

      <div className="grid-two">
        <Card className="p-4 sm:p-5">
          <div className="mb-3 flex items-center justify-between gap-2">
            <div>
              <div className="card-title">Data footprint</div>
              <div className="muted text-[11px]">Rows per table · click a bar to browse</div>
            </div>
            <Link to="/schema" className="btn btn-ghost btn-sm">
              Schema <ArrowRight size={12} />
            </Link>
          </div>
          <ResponsiveContainer width="100%" height={240}>
            <BarChart
              data={chartData}
              margin={{ top: 8, right: 8, bottom: 0, left: -18 }}
              onClick={(state) => {
                const label = state?.activeLabel;
                if (label) navigate(`/data?table=${encodeURIComponent(String(label))}`);
              }}
            >
              <defs>
                <linearGradient id="rowsGradient" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={chartFrom} />
                  <stop offset="100%" stopColor={chartTo} />
                </linearGradient>
              </defs>
              <CartesianGrid stroke="var(--border)" strokeDasharray="3 4" vertical={false} />
              <XAxis
                dataKey="name"
                tick={{ fill: "var(--faint)", fontSize: 9.5 }}
                axisLine={{ stroke: "var(--border)" }}
                tickLine={false}
                interval={0}
              />
              <YAxis
                tick={{ fill: "var(--faint)", fontSize: 10 }}
                axisLine={false}
                tickLine={false}
                allowDecimals={false}
              />
              <Tooltip content={<RowsTooltip />} cursor={{ fill: "var(--accent-weak)" }} />
              <Bar dataKey="rows" radius={[5, 5, 0, 0]} maxBarSize={38} animationDuration={500}>
                {chartData.map((entry) => (
                  <Cell key={entry.name} fill="url(#rowsGradient)" />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </Card>

        <Card className="p-4 sm:p-5">
          <div className="mb-2 flex items-center justify-between gap-2">
            <div>
              <div className="card-title">Acceptance status</div>
              <div className="muted text-[11px]">Latest verified platform guarantees</div>
            </div>
            {acceptanceLoading ? (
              <Badge tone="neutral">loading</Badge>
            ) : (
              <Badge tone={passed === total ? "success" : "warn"}>
                {passed}/{total}
              </Badge>
            )}
          </div>
          <div className="mb-3 h-1.5 overflow-hidden rounded-full bg-[var(--panel-3)]">
            <div
              className="h-full rounded-full bg-[var(--success)] transition-all"
              style={{
                width: acceptanceLoading
                  ? "0%"
                  : `${Math.round((passed / Math.max(total, 1)) * 100)}%`,
              }}
            />
          </div>
          <div className="space-y-2">
            {acceptanceLoading
              ? [0, 1, 2, 3, 4].map((item) => (
                  <div key={item} className="flex items-start gap-2">
                    <Skeleton className="mt-0.5 h-3.5 w-3.5 rounded-full" />
                    <div className="min-w-0 flex-1 space-y-1.5">
                      <Skeleton className="h-3 w-2/3" />
                      <Skeleton className="h-2.5 w-5/6" />
                    </div>
                  </div>
                ))
              : items.slice(0, 5).map((item) => (
                  <div key={item.id} className="flex items-start gap-2">
                    <span className="mt-0.5">
                      {item.status === "pass" ? (
                        <CheckCircle2 size={14} className="text-[var(--success)]" />
                      ) : item.status === "fail" ? (
                        <XCircle size={14} className="text-[var(--danger)]" />
                      ) : (
                        <CircleDashed size={14} className="text-[var(--warn)]" />
                      )}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="text-[11.5px] font-medium">{item.label}</div>
                      <div className="faint truncate text-[10.5px]" title={item.detail}>
                        {item.detail}
                      </div>
                    </div>
                  </div>
                ))}
            {!acceptanceLoading && !items.length ? (
              <div className="muted py-6 text-center text-[11.5px]">
                Acceptance evidence is not available yet.
              </div>
            ) : null}
          </div>
          <Link to="/tests" className="btn btn-ghost btn-sm mt-3 w-full justify-center">
            Open test center <ArrowRight size={12} />
          </Link>
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <Card className="p-4 sm:p-5">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <div className="card-title">Recent activity</div>
              <div className="muted text-[11px]">Operator actions and job transitions</div>
            </div>
            <Activity size={15} className="text-[var(--muted)]" />
          </div>
          {audit.data?.events.length ? (
            <div className="divide-y divide-[var(--border)]">
              {audit.data.events.map((event) => (
                <div key={event.id} className="flex items-center gap-3 py-2">
                  <span
                    className={`dot ${
                      event.status === "succeeded" || event.status === "pass"
                        ? "dot-success"
                        : event.status === "failed"
                          ? "dot-danger"
                          : event.status === "running"
                            ? "dot-warn"
                            : ""
                    }`}
                  />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-[11.5px] font-medium">{event.action}</div>
                    <div className="faint truncate text-[10.5px]">
                      {event.detail || "no detail"}
                    </div>
                  </div>
                  <span className="faint shrink-0 text-[10px]">{timeAgo(event.ts)}</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="muted py-8 text-center text-[12px]">No activity recorded yet.</div>
          )}
        </Card>

        <Card className="p-4 sm:p-5">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <div className="card-title">Platform posture</div>
              <div className="muted text-[11px]">Safety and reproducibility</div>
            </div>
            <ShieldCheck size={15} className="text-[var(--muted)]" />
          </div>
          <div className="space-y-3 text-[12px]">
            {[
              ["Loopback only", "App bound to 127.0.0.1"],
              ["Read-only SQL", "SELECT guard + read-only transaction"],
              ["Secrets", "Runtime .env, never rendered"],
              ["Recovery", "Non-destructive restore schema"],
              ["Legacy containers", "Inspected read-only"],
            ].map(([title, detail]) => (
              <div key={title} className="flex items-start justify-between gap-3">
                <div>
                  <div className="font-medium">{title}</div>
                  <div className="faint text-[10.5px]">{detail}</div>
                </div>
                <CheckCircle2 size={14} className="mt-0.5 shrink-0 text-[var(--success)]" />
              </div>
            ))}
          </div>
          <div className="mt-4 flex items-center justify-between border-t border-[var(--border)] pt-3 text-[10.5px]">
            <span className="faint">Health signal</span>
            <span
              className={`font-medium ${
                operational ? "text-[var(--success)]" : "text-[var(--warn)]"
              }`}
            >
              {operational ? "operational" : dbConnected ? container.health : "database offline"}
            </span>
          </div>
        </Card>
      </div>
    </div>
  );
}

function MonitorSummary({ overview }: { overview: MonitorOverview }) {
  const tone =
    overview.status === "HEALTHY"
      ? "success"
      : overview.status === "WARNING"
        ? "warn"
        : overview.status === "CRITICAL" || overview.status === "UNAVAILABLE"
          ? "danger"
          : "neutral";
  const cells: [string, string][] = [
    ["Oracle health", overview.status],
    ["Active sessions", overview.sessions.active !== null ? String(overview.sessions.active) : "n/a"],
    [
      "Tablespace peak",
      overview.tablespaces.max_usage_pct !== null && overview.tablespaces.max_usage_pct !== undefined
        ? `${overview.tablespaces.max_usage_pct}%`
        : "n/a",
    ],
    [
      "Container mem",
      overview.resources.container_mem_pct !== null && overview.resources.container_mem_pct !== undefined
        ? `${overview.resources.container_mem_pct}%`
        : "n/a",
    ],
    ["Open alerts", String(overview.alerts.open)],
  ];
  return (
    <Card className="p-4 sm:p-5">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Activity size={14} className="text-[var(--accent)]" />
          <span className="card-title">Observability</span>
          <Badge tone={tone}>{overview.status}</Badge>
        </div>
        <div className="flex items-center gap-3">
          <span className="faint text-[10.5px]">
            collected {timeAgo(overview.collection.last_success_at)}
            {overview.collection.running ? "" : " · collector stopped"}
          </span>
          <Link to="/observability" className="btn btn-ghost btn-sm">
            Open center <ArrowRight size={12} />
          </Link>
        </div>
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
        {cells.map(([label, value]) => (
          <div key={label} className="panel-soft px-3 py-2.5">
            <div className="faint text-[10px]">{label}</div>
            <div className="mt-0.5 truncate text-[13px] font-bold tabular">{value}</div>
          </div>
        ))}
      </div>
    </Card>
  );
}
