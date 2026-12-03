import { Fingerprint, RefreshCw } from "lucide-react";
import type { Fingerprint as FingerprintData } from "../lib/types";
import { fmtBytes, timeAgo } from "../lib/format";
import { Badge, Card, InlineNote, Skeleton } from "./ui";

function shortHash(value: string | null | undefined, size = 12): string {
  if (!value) return "unknown";
  return value.length > size ? `${value.slice(0, size)}...` : value;
}

function Row({
  label,
  value,
  hint,
  testId,
}: {
  label: string;
  value: string;
  hint?: string;
  testId?: string;
}) {
  return (
    <div
      data-testid={testId}
      className="flex items-start justify-between gap-3 border-b border-[var(--border)] py-2 last:border-0"
    >
      <div className="min-w-0">
        <div className="muted text-[10.5px] uppercase tracking-[0.1em]">{label}</div>
        {hint ? <div className="faint mt-0.5 text-[9.5px]">{hint}</div> : null}
      </div>
      <div className="mono min-w-0 max-w-[62%] break-all text-right text-[11px] font-medium">
        {value}
      </div>
    </div>
  );
}

export function FingerprintPanel({
  data,
  loading,
  error,
  onRetry,
}: {
  data?: FingerprintData;
  loading: boolean;
  error?: string | null;
  onRetry?: () => void;
}) {
  return (
    <div data-testid="fingerprint-panel">
      <Card className="p-4 sm:p-5">
        <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
          <div>
            <h3 className="card-title flex items-center gap-2">
              <Fingerprint size={15} className="text-[var(--muted)]" /> Environment fingerprint
            </h3>
            <div className="muted text-[11px]">
              Host, image, volume, Oracle, Git and initialization identity
            </div>
          </div>
          <div className="flex items-center gap-2">
            {data ? (
              <Badge tone="teal" className="mono">
                {data.fingerprint_id}
              </Badge>
            ) : (
              <Badge tone="neutral">loading</Badge>
            )}
            {onRetry ? (
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={onRetry}
                disabled={loading}
                aria-label="Refresh environment fingerprint"
              >
                <RefreshCw size={12} className={loading ? "animate-spin" : ""} />
              </button>
            ) : null}
          </div>
        </div>

        {!data && loading ? (
          <div className="space-y-2">
            {[0, 1, 2, 3, 4, 5].map((item) => (
              <Skeleton key={item} className="h-8" />
            ))}
          </div>
        ) : null}

        {!data && !loading && error ? <InlineNote tone="danger">{error}</InlineNote> : null}

        {data ? (
          <>
            <div className="grid grid-cols-1 gap-x-6 md:grid-cols-2">
              <div>
                <Row
                  label="Image digest"
                  value={shortHash(data.image.digest, 16)}
                  hint={data.image.pinned ? "digest-pinned in compose.yaml" : "not pinned"}
                  testId="fingerprint-image-digest"
                />
                <Row
                  label="Container"
                  value={data.docker.container.id ?? "unknown"}
                  hint={data.docker.container.name}
                />
                <Row
                  label="Volume"
                  value={data.docker.volume.name}
                  hint={data.docker.volume.exists ? "present" : "missing or unknown"}
                />
                <Row
                  label="Oracle"
                  value={data.oracle.version ?? "unknown"}
                  hint={data.oracle.connected ? "connected" : data.oracle.error ?? "unavailable"}
                />
                <Row
                  label="PDB / schema"
                  value={`${data.oracle.pdb ?? "unknown"} / ${data.oracle.schema}`}
                  hint={
                    data.oracle.tables !== null
                      ? `${data.oracle.tables} tables visible`
                      : "tables unavailable"
                  }
                />
                <Row
                  label="Host OS"
                  value={`${data.host.system} ${data.host.release}`}
                  hint={`${data.host.machine} · ${data.host.node}`}
                />
                <Row
                  label="Python"
                  value={data.host.python}
                  hint={data.host.python_implementation}
                />
              </div>
              <div>
                <Row
                  label="Docker server"
                  value={data.docker.server_version ?? "unknown"}
                  hint={
                    data.docker.engine_available
                      ? "engine reachable"
                      : data.docker.engine_error ?? "engine unavailable"
                  }
                />
                <Row
                  label="Compose"
                  value={data.docker.compose_version ?? "unknown"}
                  hint={data.docker.compose_error ?? "read-only version probe"}
                />
                <Row
                  label="Git branch"
                  value={data.git.branch ?? "unknown"}
                  hint={data.git.available ? "local repository" : data.git.error ?? "unavailable"}
                />
                <Row
                  label="Commit"
                  value={data.git.commit_short ?? "unknown"}
                  hint={data.git.dirty === null ? "working tree unknown" : undefined}
                />
                <Row
                  label="Working tree"
                  value={
                    data.git.dirty === null
                      ? "unknown"
                      : data.git.dirty
                        ? `${data.git.changed_files ?? 0} changed`
                        : "clean"
                  }
                  hint="read-only git status"
                />
                <Row
                  label="Init modules"
                  value={`${data.initialization.count} files`}
                  hint={shortHash(data.initialization.combined_sha256, 16)}
                  testId="fingerprint-init-modules"
                />
                <Row
                  label="Configuration"
                  value={data.config.env_file ? ".env present" : ".env missing"}
                  hint={
                    data.config.password_configured
                      ? "password configured"
                      : "password not configured"
                  }
                />
              </div>
            </div>

            {data.initialization.modules.length ? (
              <div className="mt-3 rounded-lg border border-[var(--border)] bg-[var(--panel-2)] p-3">
                <div className="faint mb-2 text-[9.5px] uppercase tracking-[0.1em]">
                  Initialization hashes
                </div>
                <div className="space-y-1.5">
                  {data.initialization.modules.map((module) => (
                    <div
                      key={module.path}
                      className="flex items-center justify-between gap-3 text-[10.5px]"
                    >
                      <span className="mono min-w-0 truncate" title={module.path}>
                        {module.path}
                      </span>
                      <span className="faint shrink-0 text-[9.5px]">
                        {fmtBytes(module.bytes)} · {module.sha256.slice(0, 12)}...
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            ) : null}

            <div className="faint mt-3 border-t border-[var(--border)] pt-2.5 text-[10px]">
              Secrets are never included. Only presence flags, versions and content hashes are
              exposed. Generated {timeAgo(data.generated_at)}.
            </div>
          </>
        ) : null}
      </Card>
    </div>
  );
}
