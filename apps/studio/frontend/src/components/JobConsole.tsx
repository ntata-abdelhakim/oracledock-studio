import { useEffect, useRef } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, TerminalSquare } from "lucide-react";
import { api } from "../lib/api";
import type { Job } from "../lib/types";
import { jobTone } from "../lib/format";
import { Badge, Spinner } from "./ui";
import { useToast } from "./Toast";

export function prettyKind(kind: string): string {
  const labels: Record<string, string> = {
    start: "Start platform",
    stop: "Stop platform",
    restart: "Restart platform",
    recreate: "Recreate container",
    backup: "Data Pump backup",
    restore: "Data Pump restore",
    tests_safe: "Test suite",
    tests_full: "Full acceptance gate",
  };
  return labels[kind] ?? kind;
}

export function JobConsole({
  jobId,
  onDone,
  compact = false,
}: {
  jobId: string | null;
  onDone?: (job: Job) => void;
  compact?: boolean;
}) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const bodyRef = useRef<HTMLPreElement>(null);
  const finishedRef = useRef<string | null>(null);

  const query = useQuery({
    queryKey: ["job", jobId],
    queryFn: () => api.job(jobId as string),
    enabled: Boolean(jobId),
    refetchInterval: (query) => {
      const status = query.state.data?.job.status;
      return status === "queued" || status === "running" ? 1500 : false;
    },
  });

  const job = query.data?.job;

  const cancel = useMutation({
    mutationFn: () => api.cancelJob(jobId as string),
    onSuccess: () => {
      toast.push("Cancellation requested", "warn");
      queryClient.invalidateQueries({ queryKey: ["job", jobId] });
      queryClient.invalidateQueries({ queryKey: ["jobs"] });
    },
    onError: (error: Error) => toast.push(error.message, "danger"),
  });

  useEffect(() => {
    if (bodyRef.current) {
      bodyRef.current.scrollTop = bodyRef.current.scrollHeight;
    }
  }, [job?.output]);

  useEffect(() => {
    if (!job) return;
    const terminal = ["succeeded", "failed", "cancelled", "interrupted"].includes(job.status);
    if (terminal && finishedRef.current !== job.id) {
      finishedRef.current = job.id;
      onDone?.(job);
    }
  }, [job, onDone]);

  if (!jobId) {
    return (
      <div className="terminal">
        <div className="terminal-head">
          <span className="terminal-dot" />
          <span className="terminal-dot" />
          <span className="terminal-dot" />
          <span className="faint ml-2 text-[11px]">No active job</span>
        </div>
        <div className="terminal-body text-[var(--faint)]">Job output will appear here.</div>
      </div>
    );
  }

  return (
    <div className="terminal">
      <div className="terminal-head">
        <span className="terminal-dot" />
        <span className="terminal-dot" />
        <span className="terminal-dot" />
        <div className="ml-2 flex min-w-0 flex-1 items-center gap-2">
          <TerminalSquare size={13} className="text-[var(--muted)]" />
          <span className="truncate text-[11px] font-medium text-[var(--terminal-text)]">
            {job ? prettyKind(job.kind) : "Job"} {jobId ? <span className="faint">· {jobId}</span> : null}
          </span>
        </div>
        {job ? <Badge tone={jobTone(job.status)}>{job.status}</Badge> : <Spinner className="text-[var(--muted)]" />}
        {job && (job.status === "running" || job.status === "queued") ? (
          <button
            type="button"
            className="btn btn-ghost btn-sm text-[var(--danger)]"
            onClick={() => cancel.mutate()}
            disabled={cancel.isPending}
            title="Cancel job"
          >
            <Ban size={12} /> Cancel
          </button>
        ) : null}
      </div>
      <pre ref={bodyRef} className={`terminal-body ${compact ? "max-h-56" : ""}`}>
        {job?.output?.trim() ? job.output : job ? "Waiting for output..." : "Loading job..."}
      </pre>
      {job?.result?.summary ? (
        <div className="flex flex-wrap items-center gap-2 border-t border-[var(--border)] px-3.5 py-2 text-[11px]">
          <Badge tone={job.result.ok ? "success" : "danger"}>
            {job.result.timed_out ? "timed out" : job.result.ok ? "result" : "failed"}
          </Badge>
          <span className="min-w-0 flex-1">{job.result.summary}</span>
          {typeof job.result.duration_ms === "number" ? (
            <span className="faint shrink-0">
              {job.result.duration_ms >= 1000
                ? `${(job.result.duration_ms / 1000).toFixed(1)}s`
                : `${job.result.duration_ms}ms`}
            </span>
          ) : null}
        </div>
      ) : null}
      {job?.error ? (
        <div className="border-t border-[var(--border)] px-3.5 py-2 text-[11px] text-[var(--danger)]">
          {job.error}
        </div>
      ) : null}
    </div>
  );
}
