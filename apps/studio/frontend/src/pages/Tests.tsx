import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  Clock3,
  FlaskConical,
  ListChecks,
  Play,
  ShieldCheck,
  Timer,
  XCircle,
} from "lucide-react";
import { api } from "../lib/api";
import { fmtDate, jobTone, timeAgo } from "../lib/format";
import type { Job } from "../lib/types";
import {
  Badge,
  Card,
  ConfirmDialog,
  EmptyState,
  InlineNote,
  PageHeader,
  Skeleton,
  Spinner,
} from "../components/ui";
import { JobConsole, prettyKind } from "../components/JobConsole";
import { useToast } from "../components/Toast";

const STATUS_META: Record<string, { tone: "success" | "warn" | "danger"; icon: typeof CheckCircle2 }> = {
  pass: { tone: "success", icon: CheckCircle2 },
  pending: { tone: "warn", icon: Clock3 },
  fail: { tone: "danger", icon: XCircle },
};

export function Tests() {
  const toast = useToast();
  const queryClient = useQueryClient();
  const [activeJob, setActiveJob] = useState<string | null>(null);
  const [confirmFull, setConfirmFull] = useState(false);

  const acceptance = useQuery({ queryKey: ["acceptance"], queryFn: api.acceptance });
  const jobs = useQuery({
    queryKey: ["jobs", 20],
    queryFn: () => api.jobs(20),
    refetchInterval: 8000,
  });

  useEffect(() => {
    if (activeJob) return;
    const running = jobs.data?.jobs.find(
      (job) =>
        (job.kind === "tests_safe" || job.kind === "tests_full") &&
        (job.status === "running" || job.status === "queued"),
    );
    if (running) setActiveJob(running.id);
  }, [jobs.data, activeJob]);

  const run = useMutation({
    mutationFn: ({ mode, confirm }: { mode: "safe" | "full"; confirm?: string }) =>
      api.runTests(mode, confirm),
    onSuccess: ({ job }) => {
      setActiveJob(job.id);
      setConfirmFull(false);
      toast.push(`${prettyKind(job.kind)} queued`, "success");
      queryClient.invalidateQueries({ queryKey: ["jobs"] });
    },
    onError: (error: Error) => toast.push(error.message, "danger"),
  });

  const handleDone = (job: Job) => {
    queryClient.invalidateQueries({ queryKey: ["acceptance"] });
    queryClient.invalidateQueries({ queryKey: ["jobs"] });
    queryClient.invalidateQueries({ queryKey: ["status"] });
    queryClient.invalidateQueries({ queryKey: ["audit"] });
    if (job.status === "succeeded") toast.push(`${prettyKind(job.kind)} passed`, "success");
    else if (job.status === "failed") toast.push(`${prettyKind(job.kind)} failed`, "danger");
  };

  const testJobs = (jobs.data?.jobs ?? []).filter(
    (job) => job.kind === "tests_safe" || job.kind === "tests_full",
  );
  const passed = acceptance.data?.summary.passed ?? 0;
  const total = acceptance.data?.summary.total ?? 0;
  const busy = run.isPending || Boolean(jobs.data?.jobs.some(
    (job) =>
      (job.kind === "tests_safe" || job.kind === "tests_full") &&
      (job.status === "running" || job.status === "queued"),
  ));

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow="Verify"
        title="Test center"
        description="Acceptance checks from the live environment plus the safe and full test suites used during delivery."
        actions={
          <>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => run.mutate({ mode: "safe" })}
              disabled={busy}
            >
              {run.isPending && run.variables?.mode === "safe" ? <Spinner /> : <Play size={14} />}
              Run safe suite
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => setConfirmFull(true)}
              disabled={busy}
            >
              {run.isPending && run.variables?.mode === "full" ? <Spinner /> : <ShieldCheck size={14} />}
              Run full gate
            </button>
          </>
        }
      />

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <Card className="p-4 sm:p-5">
          <div className="mb-4 flex items-end justify-between gap-3">
            <div>
              <div className="card-title flex items-center gap-2">
                <ListChecks size={15} className="text-[var(--muted)]" /> Acceptance report
              </div>
              <div className="muted mt-0.5 text-[11px]">
                {acceptance.data?.test_source
                  ? `Source: ${acceptance.data.test_source.split(/[\\/]/).pop()}`
                  : "Computing from live evidence"}
                {acceptance.data ? ` · ${acceptance.data.dumps} dumps` : ""}
              </div>
            </div>
            <div className="text-right">
              <div className="text-[28px] font-bold leading-none tracking-tight">
                {passed}
                <span className="faint text-[14px] font-medium"> / {total || 6}</span>
              </div>
              <div className="faint mt-1 text-[10px] uppercase tracking-[0.14em]">checks passed</div>
            </div>
          </div>

          <div className="mb-4 h-2 overflow-hidden rounded-full bg-[var(--panel-2)]">
            <div
              className={`h-full rounded-full transition-all duration-700 ${
                total && passed === total ? "bg-[var(--success)]" : "bg-[var(--warn)]"
              }`}
              style={{ width: `${total ? (passed / total) * 100 : 0}%` }}
            />
          </div>

          {acceptance.isLoading ? (
            <div className="space-y-2">
              {[0, 1, 2, 3, 4, 5].map((item) => (
                <Skeleton key={item} className="h-12" />
              ))}
            </div>
          ) : acceptance.data?.items.length ? (
            <div className="space-y-2">
              {acceptance.data.items.map((item) => {
                const meta = STATUS_META[item.status] ?? STATUS_META.pending;
                const Icon = meta.icon;
                return (
                  <div
                    key={item.id}
                    className="flex items-start gap-3 rounded-lg border border-[var(--border)] px-3 py-2.5"
                  >
                    <Icon
                      size={15}
                      className={`mt-0.5 shrink-0 ${
                        meta.tone === "success"
                          ? "text-[var(--success)]"
                          : meta.tone === "danger"
                            ? "text-[var(--danger)]"
                            : "text-[var(--warn)]"
                      }`}
                    />
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-[12px] font-semibold">{item.label}</span>
                        <Badge tone={meta.tone}>{item.status}</Badge>
                      </div>
                      <div className="muted mt-0.5 break-words text-[11px]">{item.detail}</div>
                    </div>
                  </div>
                );
              })}
            </div>
          ) : (
            <EmptyState
              icon={<ListChecks size={22} />}
              title="No acceptance data"
              description="Run the safe suite or the full gate to generate evidence."
            />
          )}
        </Card>

        <div className="space-y-4">
          <Card className="p-4">
            <div className="mb-2.5 flex items-center justify-between">
              <div>
                <div className="card-title">Current job</div>
                <div className="muted text-[11px]">Streamed test output</div>
              </div>
              <FlaskConical size={15} className="text-[var(--muted)]" />
            </div>
            <JobConsole jobId={activeJob} onDone={handleDone} />
          </Card>

          <InlineNote tone="warn">
            The full gate recreates the container, runs a backup/restore cycle and executes all 19
            checks. It takes roughly 16–17 minutes and briefly interrupts the database.
          </InlineNote>

          <Card className="p-4">
            <div className="mb-2.5 flex items-center justify-between">
              <div className="card-title flex items-center gap-2">
                <Timer size={15} className="text-[var(--muted)]" /> Recent runs
              </div>
              <span className="faint text-[10px]">latest 8</span>
            </div>
            <div className="space-y-2">
              {testJobs.slice(0, 8).map((job) => (
                <button
                  key={job.id}
                  type="button"
                  className="w-full rounded-lg border border-[var(--border)] px-3 py-2 text-left hover:bg-[var(--panel-2)]"
                  onClick={() => setActiveJob(job.id)}
                >
                  <div className="flex items-center gap-2">
                    <span className="min-w-0 flex-1 truncate text-[11.5px] font-medium">
                      {prettyKind(job.kind)}
                    </span>
                    <Badge tone={jobTone(job.status)}>{job.status}</Badge>
                  </div>
                  <div className="faint mt-0.5 flex items-center justify-between text-[10px]">
                    <span>{timeAgo(job.created_at)}</span>
                    <span>{fmtDate(job.finished_at ?? job.created_at)}</span>
                  </div>
                </button>
              ))}
              {!testJobs.length ? (
                <div className="faint py-4 text-center text-[11px]">No test jobs yet.</div>
              ) : null}
            </div>
          </Card>
        </div>
      </div>

      {acceptance.data && passed === total && total > 0 ? (
        <InlineNote tone="success">
          All {total} acceptance checks pass against the live environment, including the restored
          schema verification and the full test evidence.
        </InlineNote>
      ) : null}

      <ConfirmDialog
        open={confirmFull}
        onClose={() => setConfirmFull(false)}
        onConfirm={() => run.mutate({ mode: "full", confirm: "FULL" })}
        title="Run the full acceptance gate?"
        description="This recreates the container, performs a Data Pump backup and restore, and runs the complete 19-test suite on the restore schema. It takes roughly 16–17 minutes and the database is unavailable during the recreate phase."
        token="FULL"
        actionLabel="Run full gate"
        tone="danger"
        busy={run.isPending}
      />
    </div>
  );
}
