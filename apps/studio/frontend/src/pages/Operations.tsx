import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Container,
  History,
  Play,
  RefreshCw,
  RotateCw,
  ShieldAlert,
  Square,
  TriangleAlert,
} from "lucide-react";
import { api } from "../lib/api";
import { fmtDate, jobTone, timeAgo } from "../lib/format";
import type { Job } from "../lib/types";
import {
  Badge,
  Card,
  ConfirmDialog,
  Dot,
  EmptyState,
  InlineNote,
  PageHeader,
  StatusPill,
} from "../components/ui";
import { JobConsole, prettyKind } from "../components/JobConsole";
import { useToast } from "../components/Toast";

type ActionId = "start" | "stop" | "restart" | "recreate";

interface ActionConfig {
  id: ActionId;
  title: string;
  description: string;
  icon: typeof Play;
  token: string | null;
  confirmTitle: string;
  confirmText: string;
  accent: "primary" | "danger";
}

const ACTIONS: ActionConfig[] = [
  {
    id: "start",
    title: "Start platform",
    description: "docker compose up -d, then wait for the healthcheck.",
    icon: Play,
    token: null,
    confirmTitle: "",
    confirmText: "",
    accent: "primary",
  },
  {
    id: "stop",
    title: "Stop platform",
    description: "Graceful shutdown. The named data volume is preserved.",
    icon: Square,
    token: "STOP",
    confirmTitle: "Stop the database container?",
    confirmText:
      "The container stops cleanly using the five-minute grace period. The Oracle data volume is not touched and nothing is deleted.",
    accent: "danger",
  },
  {
    id: "restart",
    title: "Restart platform",
    description: "Graceful stop followed by a full start and health wait.",
    icon: RotateCw,
    token: "RESTART",
    confirmTitle: "Restart the platform?",
    confirmText:
      "This stops and starts the container. Expect a few minutes while Oracle reopens the database and the healthcheck recovers.",
    accent: "danger",
  },
  {
    id: "recreate",
    title: "Recreate container",
    description: "Force-recreate the container; the named volume stays.",
    icon: RefreshCw,
    token: "RECREATE",
    confirmTitle: "Recreate the container?",
    confirmText:
      "The container is replaced with docker compose --force-recreate. The oracledock_oracle_data volume, and therefore all data, is preserved.",
    accent: "danger",
  },
];

const OPS_KINDS = new Set(["start", "stop", "restart", "recreate"]);

export function Operations() {
  const toast = useToast();
  const queryClient = useQueryClient();
  const [activeJob, setActiveJob] = useState<string | null>(null);
  const [confirmAction, setConfirmAction] = useState<ActionConfig | null>(null);

  const status = useQuery({ queryKey: ["status"], queryFn: api.status, refetchInterval: 20000 });
  const jobs = useQuery({
    queryKey: ["jobs", 20],
    queryFn: () => api.jobs(20),
    refetchInterval: 8000,
  });
  const audit = useQuery({
    queryKey: ["audit", 12],
    queryFn: () => api.audit(12),
    refetchInterval: 20000,
  });

  const run = useMutation({
    mutationFn: ({ action, confirm }: { action: ActionId; confirm?: string }) =>
      api.runAction(action, confirm),
    onSuccess: ({ job }) => {
      setActiveJob(job.id);
      setConfirmAction(null);
      toast.push(`${prettyKind(job.kind)} queued`, "success");
      queryClient.invalidateQueries({ queryKey: ["jobs"] });
    },
    onError: (error: Error) => toast.push(error.message, "danger"),
  });

  useEffect(() => {
    if (activeJob) return;
    const running = jobs.data?.jobs.find(
      (job) => OPS_KINDS.has(job.kind) && (job.status === "running" || job.status === "queued"),
    );
    if (running) setActiveJob(running.id);
  }, [jobs.data, activeJob]);

  const startAction = (action: ActionConfig) => {
    if (action.token) {
      setConfirmAction(action);
    } else {
      run.mutate({ action: action.id });
    }
  };

  const handleDone = (job: Job) => {
    queryClient.invalidateQueries({ queryKey: ["status"] });
    queryClient.invalidateQueries({ queryKey: ["jobs"] });
    queryClient.invalidateQueries({ queryKey: ["audit"] });
    queryClient.invalidateQueries({ queryKey: ["acceptance"] });
    if (job.status === "succeeded") toast.push(`${prettyKind(job.kind)} completed`, "success");
    else if (job.status === "failed") toast.push(`${prettyKind(job.kind)} failed`, "danger");
    else toast.push(`${prettyKind(job.kind)} ${job.status}`, "warn");
  };

  const opsHistory = (jobs.data?.jobs ?? []).filter((job) => OPS_KINDS.has(job.kind));

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow="Operate"
        title="Operations center"
        description="Lifecycle controls for the OracleDock container. Destructive-sounding actions require a typed confirmation token and are audited."
        actions={<StatusPill health={status.data?.container.health} />}
      />

      <InlineNote tone="warn">
        All actions run the audited PowerShell wrappers. No control in this console can remove
        the named volume, run <span className="code-inline">down -v</span>, or prune Docker resources.
      </InlineNote>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {ACTIONS.map((action) => (
            <Card key={action.id} className="p-4">
              <div className="flex items-start justify-between gap-2">
                <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-[var(--border)] bg-[var(--panel-2)]">
                  <action.icon size={15} className="text-[var(--accent)]" />
                </div>
                {action.token ? <Badge tone="warn">confirm</Badge> : <Badge tone="success">safe</Badge>}
              </div>
              <div className="mt-3 text-[13px] font-semibold">{action.title}</div>
              <div className="muted mt-1 min-h-[32px] text-[11.5px] leading-relaxed">
                {action.description}
              </div>
              <button
                type="button"
                className={`btn mt-3 w-full ${
                  action.accent === "danger" ? "btn-secondary" : "btn-primary"
                }`}
                onClick={() => startAction(action)}
                disabled={run.isPending}
              >
                {action.icon === RefreshCw ? <RefreshCw size={14} /> : <action.icon size={14} />}
                {action.title}
              </button>
            </Card>
          ))}
        </div>

        <Card className="p-4">
          <div className="mb-2.5 flex items-center justify-between">
            <div>
              <div className="card-title">Live job console</div>
              <div className="muted text-[11px]">Sequential execution · streamed output</div>
            </div>
            <Container size={15} className="text-[var(--muted)]" />
          </div>
          <JobConsole jobId={activeJob} onDone={handleDone} />
        </Card>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
        <Card className="p-4">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <div className="card-title">Operation history</div>
              <div className="muted text-[11px]">Latest lifecycle jobs</div>
            </div>
            <History size={15} className="text-[var(--muted)]" />
          </div>
          {opsHistory.length ? (
            <div className="table-wrap max-h-[300px]">
              <table className="table">
                <thead>
                  <tr>
                    <th>Action</th>
                    <th>Status</th>
                    <th>Created</th>
                    <th>Job</th>
                  </tr>
                </thead>
                <tbody>
                  {opsHistory.map((job) => (
                    <tr
                      key={job.id}
                      className="cursor-pointer"
                      onClick={() => setActiveJob(job.id)}
                    >
                      <td className="font-medium text-[var(--text)]">{prettyKind(job.kind)}</td>
                      <td>
                        <Badge tone={jobTone(job.status)}>{job.status}</Badge>
                      </td>
                      <td className="faint">{timeAgo(job.created_at)}</td>
                      <td className="mono faint">{job.id}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState
              icon={<Play size={20} />}
              title="No operations yet"
              description="Start the platform or run a lifecycle action to populate this feed."
            />
          )}
        </Card>

        <div className="space-y-4">
          <Card className="p-4">
            <div className="mb-3 flex items-center justify-between">
              <div>
                <div className="card-title">Legacy containers</div>
                <div className="muted text-[11px]">Read-only inspection · never modified</div>
              </div>
              <ShieldAlert size={15} className="text-[var(--muted)]" />
            </div>
            <div className="space-y-2">
              {(status.data?.legacy ?? []).map((legacy) => (
                <div
                  key={legacy.name}
                  className="flex items-center justify-between rounded-lg border border-[var(--border)] px-3 py-2"
                >
                  <div className="flex items-center gap-2">
                    <Dot
                      tone={
                        legacy.status === "running"
                          ? "success"
                          : legacy.status === "exited"
                            ? "danger"
                            : "neutral"
                      }
                    />
                    <span className="mono text-[11.5px]">{legacy.name}</span>
                  </div>
                  <div className="flex items-center gap-2 text-[10.5px]">
                    <Badge tone="neutral">{legacy.status}</Badge>
                    {legacy.exit_code !== null ? (
                      <span className="faint">exit {legacy.exit_code}</span>
                    ) : null}
                  </div>
                </div>
              ))}
              {!status.data?.legacy.length ? (
                <div className="faint text-[11px]">No legacy containers found.</div>
              ) : null}
            </div>
            <div className="faint mt-3 flex items-start gap-1.5 text-[10px]">
              <TriangleAlert size={12} className="mt-0.5 shrink-0" />
              This console never stops, restarts, or deletes the legacy containers.
            </div>
          </Card>

          <Card className="p-4">
            <div className="mb-2.5 flex items-center justify-between">
              <div className="card-title">Audit trail</div>
              <Link to="/audit" className="faint text-[10px] hover:text-[var(--accent)]">
                View all →
              </Link>
            </div>
            <div className="space-y-2">
              {(audit.data?.events ?? []).map((event) => (
                <div key={event.id} className="flex items-center gap-2 text-[11px]">
                  <span className="faint w-[74px] shrink-0">{fmtDate(event.ts)}</span>
                  <span className="min-w-0 flex-1 truncate font-medium">{event.action}</span>
                  <Badge tone={event.status === "succeeded" ? "success" : event.status === "failed" ? "danger" : "neutral"}>
                    {event.status}
                  </Badge>
                </div>
              ))}
              {!audit.data?.events.length ? (
                <div className="faint py-3 text-center text-[11px]">No audit entries yet.</div>
              ) : null}
            </div>
          </Card>
        </div>
      </div>

      <ConfirmDialog
        open={Boolean(confirmAction)}
        onClose={() => setConfirmAction(null)}
        onConfirm={() => {
          if (confirmAction) {
            run.mutate({ action: confirmAction.id, confirm: confirmAction.token ?? undefined });
          }
        }}
        title={confirmAction?.confirmTitle ?? ""}
        description={confirmAction?.confirmText ?? ""}
        token={confirmAction?.token ?? "CONFIRM"}
        actionLabel={confirmAction?.title ?? "Confirm"}
        tone={confirmAction?.accent === "danger" ? "danger" : "accent"}
        busy={run.isPending}
      />
    </div>
  );
}
