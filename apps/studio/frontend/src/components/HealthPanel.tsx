import {
  AlertTriangle,
  CheckCircle2,
  HelpCircle,
  RefreshCw,
  XCircle,
} from "lucide-react";
import type { HealthCheck, HealthSnapshot, HealthStatus } from "../lib/types";
import { timeAgo } from "../lib/format";
import { Badge, Card, InlineNote, Skeleton } from "./ui";

const toneFor: Record<HealthStatus, "success" | "warn" | "danger" | "neutral"> = {
  pass: "success",
  warn: "warn",
  fail: "danger",
  unknown: "neutral",
};

const iconFor = {
  pass: CheckCircle2,
  warn: AlertTriangle,
  fail: XCircle,
  unknown: HelpCircle,
} as const;

const labelFor: Record<HealthStatus, string> = {
  pass: "nominal",
  warn: "attention",
  fail: "failed",
  unknown: "unknown",
};

function CheckRow({ check }: { check: HealthCheck }) {
  const Icon = iconFor[check.status] ?? HelpCircle;
  const tone = toneFor[check.status] ?? "neutral";
  return (
    <div
      data-testid="health-check"
      className="flex items-start gap-2.5 rounded-lg border border-[var(--border)] bg-[var(--panel-2)] p-3"
    >
      <span className="mt-0.5 shrink-0">
        <Icon
          size={14}
          className={
            check.status === "pass"
              ? "text-[var(--success)]"
              : check.status === "fail"
                ? "text-[var(--danger)]"
                : check.status === "warn"
                  ? "text-[var(--warn)]"
                  : "text-[var(--faint)]"
          }
        />
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[11.5px] font-semibold">{check.label}</span>
          <Badge tone={tone}>{check.status}</Badge>
        </div>
        <div className="faint mt-0.5 break-words text-[10.5px] leading-relaxed">
          {check.detail}
        </div>
        <div className="faint mt-1 flex flex-wrap gap-x-2 gap-y-0.5 text-[9px] uppercase tracking-[0.08em]">
          <span className="mono normal-case tracking-normal">{check.source}</span>
          {check.duration_ms !== null ? <span>{check.duration_ms} ms</span> : null}
          <span>{timeAgo(check.checked_at)}</span>
        </div>
      </div>
    </div>
  );
}

export function HealthPanel({
  data,
  loading,
  error,
  onRetry,
}: {
  data?: HealthSnapshot;
  loading: boolean;
  error?: string | null;
  onRetry?: () => void;
}) {
  const checks = data?.checks ?? [];
  const overall = data?.overall ?? "unknown";
  const tone = toneFor[overall] ?? "neutral";

  return (
    <div data-testid="health-panel">
      <Card className="p-4 sm:p-5">
        <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
          <div>
            <h3 className="card-title">System health</h3>
            <div className="muted text-[11px]">
              Read-only component checks with source and timestamp
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Badge tone={tone}>{labelFor[overall] ?? overall}</Badge>
            {data ? (
              <span className="faint mono text-[9.5px]">
                refreshed {timeAgo(data.generated_at)}
              </span>
            ) : null}
            {onRetry ? (
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={onRetry}
                disabled={loading}
                aria-label="Refresh health checks"
              >
                <RefreshCw size={12} className={loading ? "animate-spin" : ""} />
              </button>
            ) : null}
          </div>
        </div>

        {!data && loading ? (
          <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
            {[0, 1, 2, 3].map((item) => (
              <Skeleton key={item} className="h-20" />
            ))}
          </div>
        ) : null}

        {!data && !loading && error ? (
          <InlineNote tone="danger">{error}</InlineNote>
        ) : null}

        {data ? (
          <>
            <div className="mb-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
              {(["pass", "warn", "fail", "unknown"] as HealthStatus[]).map((status) => (
                <div
                  key={status}
                  className="rounded-lg border border-[var(--border)] bg-[var(--panel-2)] px-3 py-2"
                >
                  <div className="faint text-[9.5px] uppercase tracking-[0.1em]">{status}</div>
                  <div className="mt-0.5 text-[16px] font-semibold tabular-nums">
                    {data.summary[status]}
                  </div>
                </div>
              ))}
            </div>
            <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
              {checks.map((check) => (
                <CheckRow key={check.id} check={check} />
              ))}
            </div>
            <div className="faint mt-3 border-t border-[var(--border)] pt-2.5 text-[10px]">
              Checks are read-only. This panel never starts Docker, the container, or the
              database.
            </div>
          </>
        ) : null}
      </Card>
    </div>
  );
}
