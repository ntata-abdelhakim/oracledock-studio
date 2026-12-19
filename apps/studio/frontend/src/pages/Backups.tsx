import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArchiveRestore,
  CalendarClock,
  Download,
  FileArchive,
  History,
  Play,
  Plus,
  RotateCw,
  ScrollText,
  ShieldAlert,
  SkipForward,
  Trash2,
} from "lucide-react";
import { api } from "../lib/api";
import { fmtBytes, fmtDate, fmtNumber, timeAgo } from "../lib/format";
import type {
  BackupSchedule,
  CatchUpMode,
  Job,
  RestoreManifest,
  RetentionPreview,
  ScheduleKind,
  SchedulePayload,
} from "../lib/types";
import {
  Badge,
  Card,
  ConfirmDialog,
  CopyButton,
  Dialog,
  EmptyState,
  InlineNote,
  PageHeader,
  Skeleton,
  Spinner,
} from "../components/ui";
import { JobConsole, prettyKind } from "../components/JobConsole";
import { useToast } from "../components/Toast";

function checksumLabel(state: string): { tone: "success" | "warn" | "danger" | "neutral"; label: string } {
  if (state === "verified") return { tone: "success", label: "verified" };
  if (state === "mismatch") return { tone: "danger", label: "mismatch" };
  if (state === "missing") return { tone: "warn", label: "no sidecar" };
  return { tone: "neutral", label: "unreadable" };
}

function ManifestProof({ manifest }: { manifest: RestoreManifest }) {
  const verified = manifest.verified_tables;
  const total = manifest.target_tables;
  const problems = [
    manifest.missing_tables.length ? `missing: ${manifest.missing_tables.join(", ")}` : null,
    manifest.row_mismatches.length ? `row mismatch: ${manifest.row_mismatches.join(", ")}` : null,
  ].filter(Boolean) as string[];
  return (
    <div className="mb-3 rounded-lg border border-[var(--border)] bg-[var(--panel-2)] p-3">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <Badge tone={manifest.ok ? "success" : "danger"}>
          {manifest.derived_from ? "imported" : manifest.ok ? "verified" : "proof failed"}
        </Badge>
        <span className="mono text-[11px]">{manifest.target ?? "target unknown"}</span>
        {typeof verified === "number" && typeof total === "number" ? (
          <span className="muted text-[10.5px]">
            {verified}/{total} tables · {fmtNumber(manifest.target_rows)} rows
          </span>
        ) : null}
        {manifest.derived_from ? (
          <span className="faint text-[10px]">derived from {manifest.derived_from}</span>
        ) : null}
      </div>
      {problems.length ? (
        <div className="mb-2 text-[10.5px] text-[var(--danger)]">{problems.join(" · ")}</div>
      ) : null}
      {manifest.tables.length ? (
        <div className="table-wrap max-h-52">
          <table className="table">
            <thead>
              <tr>
                <th>Table</th>
                <th>Source rows</th>
                <th>Restored rows</th>
                <th>Match</th>
              </tr>
            </thead>
            <tbody>
              {manifest.tables.map((table) => (
                <tr key={table.name}>
                  <td className="mono text-[10.5px]">{table.name}</td>
                  <td className="tabular">{table.source_rows === null ? "n/a" : fmtNumber(table.source_rows)}</td>
                  <td className="tabular">{table.target_rows === null ? "n/a" : fmtNumber(table.target_rows)}</td>
                  <td>
                    {manifest.derived_from ? (
                      <span className="faint text-[10px]">imported</span>
                    ) : (
                      <Badge tone={table.match ? "success" : "danger"}>{table.match ? "yes" : "no"}</Badge>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  );
}

export function Backups() {
  const toast = useToast();
  const queryClient = useQueryClient();
  const [activeJob, setActiveJob] = useState<string | null>(null);
  const [selectedDump, setSelectedDump] = useState("");
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [viewLog, setViewLog] = useState<string | null>(null);

  const backups = useQuery({
    queryKey: ["backups"],
    queryFn: api.backups,
    refetchInterval: 20000,
  });
  const jobs = useQuery({ queryKey: ["jobs", 20], queryFn: () => api.jobs(20) });

  useEffect(() => {
    if (!selectedDump && backups.data?.dumps.length) {
      setSelectedDump(backups.data.dumps[0].name);
    }
  }, [backups.data, selectedDump]);

  useEffect(() => {
    if (activeJob) return;
    const running = jobs.data?.jobs.find(
      (job) =>
        (job.kind === "backup" || job.kind === "restore") &&
        (job.status === "running" || job.status === "queued"),
    );
    if (running) setActiveJob(running.id);
  }, [jobs.data, activeJob]);

  const log = useQuery({
    queryKey: ["restore-log", viewLog],
    queryFn: () => api.restoreLog(viewLog as string, 400),
    enabled: Boolean(viewLog),
  });

  const backup = useMutation({
    mutationFn: api.runBackup,
    onSuccess: ({ job }) => {
      setActiveJob(job.id);
      toast.push("Data Pump backup queued", "success");
      queryClient.invalidateQueries({ queryKey: ["jobs"] });
    },
    onError: (error: Error) => toast.push(error.message, "danger"),
  });

  const restore = useMutation({
    mutationFn: () => api.restore(selectedDump || undefined, "RESTORE"),
    onSuccess: ({ job }) => {
      setActiveJob(job.id);
      setConfirmOpen(false);
      toast.push("Restore queued", "success");
      queryClient.invalidateQueries({ queryKey: ["jobs"] });
    },
    onError: (error: Error) => toast.push(error.message, "danger"),
  });

  type ScheduleForm = {
    name: string;
    kind: ScheduleKind;
    interval_hours: number;
    run_at: string;
    days_of_week: number[];
    enabled: boolean;
    retention_keep: number;
    history_keep: number | null;
    auto_prune: boolean;
    catch_up: CatchUpMode;
  };

  const formFromSchedule = (schedule: BackupSchedule): ScheduleForm => ({
    name: schedule.name,
    kind: schedule.kind,
    interval_hours: schedule.interval_hours,
    run_at: schedule.run_at ?? "02:00",
    days_of_week: schedule.days_of_week,
    enabled: schedule.enabled,
    retention_keep: schedule.retention_keep,
    history_keep: schedule.history_keep ?? null,
    auto_prune: schedule.auto_prune,
    catch_up: schedule.catch_up,
  });

  const [scheduleForms, setScheduleForms] = useState<Record<number, ScheduleForm>>({});
  const [scheduleDirty, setScheduleDirty] = useState<Set<number>>(new Set());
  const [confirmDelete, setConfirmDelete] = useState<number | null>(null);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [preview, setPreview] = useState<RetentionPreview | null>(null);
  const [previewHistoryKeep, setPreviewHistoryKeep] = useState<number | null>(null);
  const [pruneToken, setPruneToken] = useState("");

  const schedules = useQuery({
    queryKey: ["backup-schedules"],
    queryFn: api.backupSchedules,
    refetchInterval: 30000,
  });

  useEffect(() => {
    if (!schedules.data) return;
    setScheduleForms((current) => {
      const next = { ...current };
      for (const schedule of schedules.data.schedules) {
        next[schedule.id] ??= formFromSchedule(schedule);
      }
      for (const id of Object.keys(next)) {
        if (!schedules.data.schedules.some((schedule) => schedule.id === Number(id))) {
          delete next[Number(id)];
        }
      }
      return next;
    });
  }, [schedules.data]);

  const patchForm = (id: number, patch: Partial<ScheduleForm>) => {
    setScheduleForms((current) =>
      current[id] ? { ...current, [id]: { ...current[id], ...patch } } : current,
    );
    setScheduleDirty((current) => new Set(current).add(id));
  };

  const formPayload = (form: ScheduleForm): SchedulePayload => ({
    name: form.name,
    kind: form.kind,
    interval_hours: form.interval_hours,
    run_at: form.kind === "interval" ? null : form.run_at,
    days_of_week: form.kind === "weekly" ? form.days_of_week : [],
    enabled: form.enabled,
    retention_keep: form.retention_keep,
    history_keep: form.history_keep,
    auto_prune: form.auto_prune,
    catch_up: form.catch_up,
  });

  const invalidateSchedules = () =>
    queryClient.invalidateQueries({ queryKey: ["backup-schedules"] });

  const saveSchedule = useMutation({
    mutationFn: ({ id, payload }: { id: number; payload: SchedulePayload }) =>
      api.updateBackupSchedule(id, payload),
    onSuccess: ({ schedule: saved }) => {
      setScheduleForms((current) => ({
        ...current,
        [saved.id]: formFromSchedule(saved),
      }));
      setScheduleDirty((current) => {
        const next = new Set(current);
        next.delete(saved.id);
        return next;
      });
      invalidateSchedules();
      toast.push(
        saved.enabled ? `${saved.name} enabled` : `${saved.name} paused`,
        "success",
      );
    },
    onError: (error: Error) => toast.push(error.message, "danger"),
  });

  const createSchedule = useMutation({
    mutationFn: api.createBackupSchedule,
    onSuccess: ({ schedule: created }) => {
      invalidateSchedules();
      toast.push(`Schedule ${created.name} created`, "success");
    },
    onError: (error: Error) => toast.push(error.message, "danger"),
  });

  const deleteSchedule = useMutation({
    mutationFn: api.deleteBackupSchedule,
    onSuccess: () => {
      setConfirmDelete(null);
      invalidateSchedules();
      toast.push("Schedule deleted", "success");
    },
    onError: (error: Error) => toast.push(error.message, "danger"),
  });

  const runNow = useMutation({
    mutationFn: api.runScheduledBackup,
    onSuccess: ({ job }) => {
      setActiveJob(job.id);
      invalidateSchedules();
      queryClient.invalidateQueries({ queryKey: ["jobs"] });
      toast.push("Scheduled backup path queued", "success");
    },
    onError: (error: Error) => toast.push(error.message, "danger"),
  });

  const skipNext = useMutation({
    mutationFn: api.skipScheduledBackup,
    onSuccess: ({ schedule: saved }) => {
      invalidateSchedules();
      toast.push(`${saved.name}: next run skipped`, "success");
    },
    onError: (error: Error) => toast.push(error.message, "danger"),
  });

  const previewRetention = useMutation({
    mutationFn: ({ keep, historyKeep }: { keep: number; historyKeep: number | null }) =>
      api.retentionPreview(keep, historyKeep),
    onSuccess: ({ retention }, variables) => {
      setPreview(retention);
      setPreviewHistoryKeep(variables.historyKeep);
      setPruneToken("");
      setPreviewOpen(true);
    },
    onError: (error: Error) => toast.push(error.message, "danger"),
  });

  const applyRetention = useMutation({
    mutationFn: ({ keep, historyKeep }: { keep: number; historyKeep: number | null }) =>
      api.retentionApply(keep, historyKeep),
    onSuccess: ({ retention }) => {
      setPreviewOpen(false);
      queryClient.invalidateQueries({ queryKey: ["backups"] });
      queryClient.invalidateQueries({ queryKey: ["backup-schedules"] });
      queryClient.invalidateQueries({ queryKey: ["audit"] });
      const tone = retention.errors.length ? "warn" : "success";
      const trashed = retention.trashed_count
        ? ` · ${retention.trashed_count} moved to trash`
        : "";
      toast.push(
        `Deleted ${retention.deleted_count} dump(s)${trashed} · freed ${fmtBytes(retention.freed_bytes)}`,
        tone,
      );
    },
    onError: (error: Error) => toast.push(error.message, "danger"),
  });

  const handleDone = (job: Job) => {
    queryClient.invalidateQueries({ queryKey: ["backups"] });
    queryClient.invalidateQueries({ queryKey: ["jobs"] });
    queryClient.invalidateQueries({ queryKey: ["acceptance"] });
    queryClient.invalidateQueries({ queryKey: ["audit"] });
    if (job.status === "succeeded") toast.push(`${prettyKind(job.kind)} completed`, "success");
    else if (job.status === "failed") toast.push(`${prettyKind(job.kind)} failed`, "danger");
  };

  const dumps = backups.data?.dumps ?? [];
  const restoreLogs = backups.data?.restore_logs ?? [];
  const selected = dumps.find((dump) => dump.name === selectedDump);
  const viewedEntry = restoreLogs.find((entry) => entry.name === viewLog);
  const scheduleList = schedules.data?.schedules ?? [];
  const schedulerState = schedules.data?.scheduler;
  const diskGuard = schedules.data?.disk;
  const previewHasDeletions = Boolean(
    preview &&
      (preview.delete.length > 0 ||
        (preview.history &&
          (preview.history.jobs.delete_count > 0 ||
            preview.history.restore_logs.delete.length > 0))),
  );

  const describeRule = (schedule: BackupSchedule): string => {
    if (schedule.kind === "daily") return `Daily at ${schedule.run_at ?? "02:00"} UTC`;
    if (schedule.kind === "weekly") {
      const names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
      const days = (schedule.days_of_week.length
        ? schedule.days_of_week
        : [0, 1, 2, 3, 4, 5, 6]
      )
        .map((day) => names[day])
        .join(", ");
      return `Weekly ${days} at ${schedule.run_at ?? "02:00"} UTC`;
    }
    const hours = schedule.interval_hours;
    return hours <= 24
      ? `Every ${hours} hour${hours === 1 ? "" : "s"}`
      : `Every ${hours / 24} day${hours === 48 ? "s" : ""}`;
  };

  const nextRunLabel = (schedule: BackupSchedule): string => {
    if (!schedule.enabled) return "Paused";
    return schedule.next_run_at ? fmtDate(schedule.next_run_at) : "computing…";
  };

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow="Protect"
        title="Backups & restore"
        description="Data Pump exports with checksums, restore runs with typed confirmation, and restore verification logs."
        actions={
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => backup.mutate()}
            disabled={backup.isPending}
          >
            {backup.isPending ? <Spinner /> : <FileArchive size={14} />}
            Run backup
          </button>
        }
      />

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <Card className="p-4 sm:p-5">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <div className="card-title flex items-center gap-2">
                <FileArchive size={15} className="text-[var(--muted)]" /> Dump archive
              </div>
              <div className="muted text-[11px]">
                {dumps.length} dump{dumps.length === 1 ? "" : "s"} in the mounted backups folder
              </div>
            </div>
            <span className="faint text-[10px]">SHA-256 sidecars re-verified on read</span>
          </div>

          {backups.isLoading ? (
            <div className="space-y-2">
              {[0, 1, 2].map((item) => (
                <Skeleton key={item} className="h-10" />
              ))}
            </div>
          ) : dumps.length ? (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Dump</th>
                    <th>Size</th>
                    <th>Created</th>
                    <th>Checksum</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  {dumps.map((dump) => (
                    <tr key={dump.name}>
                      <td>
                        <div className="flex items-center gap-2">
                          <FileArchive size={13} className="shrink-0 text-[var(--muted)]" />
                          <span className="mono max-w-[250px] break-all text-[10.5px] font-medium leading-snug text-[var(--text)]" title={dump.name}>
                            {dump.name}
                          </span>
                        </div>
                      </td>
                      <td className="tabular whitespace-nowrap">{fmtBytes(dump.size_bytes)}</td>
                      <td className="faint">{fmtDate(dump.modified)}</td>
                      <td>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge tone={checksumLabel(dump.checksum_state).tone}>
                            {checksumLabel(dump.checksum_state).label}
                          </Badge>
                          <span className="mono faint text-[10px]" title={dump.checksum ?? ""}>
                            {dump.checksum ? `${dump.checksum.slice(0, 12)}…` : "n/a"}
                          </span>
                          {dump.checksum ? <CopyButton value={dump.checksum} /> : null}
                        </div>
                      </td>
                      <td>
                        <a className="btn btn-ghost btn-sm" href={`/api${dump.download_url.replace(/^\/api/, "")}`}>
                          <Download size={13} /> Download
                        </a>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState
              icon={<FileArchive size={22} />}
              title="No dumps yet"
              description="Run a backup to create the first Data Pump export."
            />
          )}
        </Card>

        <div className="space-y-4">
          <Card className="p-4">
            <div className="mb-3 flex items-center justify-between">
              <div>
                <div className="card-title flex items-center gap-2">
                  <ArchiveRestore size={15} className="text-[var(--muted)]" /> Restore
                </div>
                <div className="muted text-[11px]">Non-destructive import into ORACLEDOCK_DEMO_RESTORE</div>
              </div>
            </div>
            <label className="muted mb-1.5 block text-[12px]" htmlFor="restore-dump">
              Source dump
            </label>
            <select
              id="restore-dump"
              className="select"
              value={selectedDump}
              onChange={(event) => setSelectedDump(event.target.value)}
            >
              {dumps.map((dump) => (
                <option key={dump.name} value={dump.name}>
                  {dump.name} · {fmtBytes(dump.size_bytes)}
                </option>
              ))}
            </select>
            <div className="muted mt-2 text-[11px] leading-relaxed">
              The live ORACLEDOCK_DEMO schema is not modified. The import is remapped to a
              separate verification schema, then every table is compared against the dump and a
              manifest is written.
            </div>
            <button
              type="button"
              className="btn btn-danger mt-3 w-full"
              disabled={!dumps.length || restore.isPending}
              onClick={() => setConfirmOpen(true)}
            >
              <ArchiveRestore size={14} /> Restore selected dump
            </button>
          </Card>

          <InlineNote tone="warn">
            Restore imports into a separate verification schema. The typed token{" "}
            <span className="code-inline">RESTORE</span> is validated server-side; the live demo
            schema and the named Oracle volume are never touched.
          </InlineNote>
        </div>
      </div>

      <Card className="p-4 sm:p-5">
        <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="card-title flex items-center gap-2">
              <CalendarClock size={15} className="text-[var(--muted)]" /> Scheduled backups &amp; retention
            </div>
            <div className="muted text-[11px]">
              Named schedules stored in UTC; the console's scheduler worker fires them through the verified backup job
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => schedules.refetch()}
              disabled={schedules.isFetching}
            >
              {schedules.isFetching ? <Spinner /> : <RotateCw size={13} />} Refresh
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() =>
                createSchedule.mutate({
                  name: `schedule-${scheduleList.length + 1}`,
                  kind: "interval",
                  interval_hours: 24,
                  enabled: false,
                  retention_keep: 5,
                  auto_prune: false,
                  catch_up: "run",
                })
              }
              disabled={createSchedule.isPending}
            >
              {createSchedule.isPending ? <Spinner /> : <Plus size={13} />} Add schedule
            </button>
          </div>
        </div>

        <div className="mb-3 flex flex-wrap items-center gap-2 text-[10.5px]">
          <span className="flex items-center gap-1.5">
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                schedulerState?.running
                  ? "bg-[var(--success)]"
                  : "bg-[var(--danger)]"
              }`}
            />
            <span className="faint">
              {schedulerState?.running ? "scheduler worker running" : "scheduler worker stopped"}
              {schedulerState?.lock_contended ? " · lock held by another process" : ""}
              {schedulerState?.pending_jobs?.length
                ? ` · ${schedulerState.pending_jobs.length} run in flight`
                : ""}
            </span>
          </span>
          {schedulerState?.last_error ? (
            <span className="text-[var(--danger)]">{schedulerState.last_error}</span>
          ) : null}
          {diskGuard && !diskGuard.ok ? (
            <span className="text-[var(--danger)]">
              low disk: {diskGuard.free_gb ?? "?"} GB free (minimum {diskGuard.min_free_gb} GB);
              backups are blocked until space is available
            </span>
          ) : null}
        </div>

        {schedules.isLoading ? (
          <Skeleton className="h-32" />
        ) : scheduleList.length ? (
          <div className="space-y-4">
            {scheduleList.map((schedule) => {
              const form = scheduleForms[schedule.id];
              if (!form) return null;
              const dirty = scheduleDirty.has(schedule.id);
              const pending =
                runNow.isPending || skipNext.isPending || saveSchedule.isPending || deleteSchedule.isPending;
              return (
                <div
                  key={schedule.id}
                  className="rounded-lg border border-[var(--border)] bg-[var(--panel-2)]/40 p-3 sm:p-4"
                >
                  <div className="mb-3 flex flex-wrap items-center gap-2">
                    <input
                      className="input h-8 w-44 text-[12px]"
                      value={form.name}
                      onChange={(event) => patchForm(schedule.id, { name: event.target.value })}
                      aria-label={`Schedule name for ${schedule.name}`}
                    />
                    <Badge tone={schedule.enabled ? "success" : "neutral"}>
                      {schedule.enabled ? "enabled" : "paused"}
                    </Badge>
                    <span className="faint text-[10px]">{describeRule(schedule)}</span>
                    <span className="flex-1" />
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      onClick={() => runNow.mutate(schedule.id)}
                      disabled={pending}
                      title="Queue a backup now through this schedule"
                    >
                      {runNow.isPending ? <Spinner /> : <Play size={13} />} Run now
                    </button>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      onClick={() => skipNext.mutate(schedule.id)}
                      disabled={pending || !schedule.next_run_at}
                      title="Move the next run to the following occurrence"
                    >
                      <SkipForward size={13} /> Skip next
                    </button>
                    {confirmDelete === schedule.id ? (
                      <>
                        <button
                          type="button"
                          className="btn btn-danger btn-sm"
                          onClick={() => deleteSchedule.mutate(schedule.id)}
                          disabled={deleteSchedule.isPending}
                        >
                          {deleteSchedule.isPending ? <Spinner /> : <Trash2 size={13} />} Confirm delete
                        </button>
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          onClick={() => setConfirmDelete(null)}
                        >
                          Cancel
                        </button>
                      </>
                    ) : (
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        onClick={() => setConfirmDelete(schedule.id)}
                        disabled={pending}
                      >
                        <Trash2 size={13} /> Delete
                      </button>
                    )}
                  </div>

                  <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1.05fr)_minmax(0,0.95fr)]">
                    <div className="space-y-3">
                      <label className="flex items-start gap-2.5 rounded-lg border border-[var(--border)] px-3 py-2.5">
                        <input
                          type="checkbox"
                          className="mt-0.5 h-4 w-4 accent-[var(--accent)]"
                          checked={form.enabled}
                          onChange={(event) => patchForm(schedule.id, { enabled: event.target.checked })}
                        />
                        <span>
                          <span className="block text-[12.5px] font-medium text-[var(--text)]">
                            Enable scheduled backups
                          </span>
                          <span className="muted block text-[10.5px]">
                            One worker queue; a due run waits if a backup or restore is already active.
                          </span>
                        </span>
                      </label>

                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                        <label className="block">
                          <span className="muted mb-1.5 block text-[12px]">Rule</span>
                          <select
                            className="select"
                            value={form.kind}
                            onChange={(event) =>
                              patchForm(schedule.id, { kind: event.target.value as ScheduleKind })
                            }
                          >
                            <option value="interval">Interval</option>
                            <option value="daily">Daily at a time</option>
                            <option value="weekly">Weekly on weekdays</option>
                          </select>
                        </label>
                        {form.kind === "interval" ? (
                          <label className="block">
                            <span className="muted mb-1.5 block text-[12px]">Interval</span>
                            <select
                              className="select"
                              value={form.interval_hours}
                              onChange={(event) =>
                                patchForm(schedule.id, { interval_hours: Number(event.target.value) })
                              }
                            >
                              {[1, 3, 6, 12, 24, 48, 72, 168].map((hours) => (
                                <option key={hours} value={hours}>
                                  {hours < 24
                                    ? `Every ${hours} hour${hours === 1 ? "" : "s"}`
                                    : hours === 24
                                      ? "Every day"
                                      : hours === 48
                                        ? "Every 2 days"
                                        : hours === 72
                                          ? "Every 3 days"
                                          : "Every 7 days"}
                                </option>
                              ))}
                            </select>
                          </label>
                        ) : (
                          <label className="block">
                            <span className="muted mb-1.5 block text-[12px]">Run at (UTC)</span>
                            <input
                              type="time"
                              className="input"
                              value={form.run_at}
                              onChange={(event) => patchForm(schedule.id, { run_at: event.target.value })}
                            />
                          </label>
                        )}
                      </div>

                      {form.kind === "weekly" ? (
                        <div>
                          <span className="muted mb-1.5 block text-[12px]">Weekdays</span>
                          <div className="flex flex-wrap gap-1.5">
                            {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((label, day) => {
                              const active = form.days_of_week.includes(day);
                              return (
                                <button
                                  key={label}
                                  type="button"
                                  className={`btn btn-sm ${active ? "btn-primary" : "btn-secondary"}`}
                                  onClick={() =>
                                    patchForm(schedule.id, {
                                      days_of_week: active
                                        ? form.days_of_week.filter((item) => item !== day)
                                        : [...form.days_of_week, day].sort(),
                                    })
                                  }
                                >
                                  {label}
                                </button>
                              );
                            })}
                          </div>
                        </div>
                      ) : null}

                      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                        <label className="block">
                          <span className="muted mb-1.5 block text-[12px]">
                            Keep verified dumps
                          </span>
                          <input
                            type="number"
                            className="input"
                            min={1}
                            max={50}
                            value={form.retention_keep}
                            onChange={(event) =>
                              patchForm(schedule.id, {
                                retention_keep: Math.max(1, Math.min(50, Number(event.target.value) || 1)),
                              })
                            }
                          />
                        </label>
                        <label className="block">
                          <span className="muted mb-1.5 block text-[12px]">
                            History keep <span className="faint">(blank = off)</span>
                          </span>
                          <input
                            type="number"
                            className="input"
                            min={1}
                            max={500}
                            placeholder="off"
                            value={form.history_keep ?? ""}
                            onChange={(event) => {
                              const raw = event.target.value;
                              patchForm(schedule.id, {
                                history_keep:
                                  raw === ""
                                    ? null
                                    : Math.max(1, Math.min(500, Number(raw) || 1)),
                              });
                            }}
                          />
                        </label>
                        <label className="block">
                          <span className="muted mb-1.5 block text-[12px]">After downtime</span>
                          <select
                            className="select"
                            value={form.catch_up}
                            onChange={(event) =>
                              patchForm(schedule.id, { catch_up: event.target.value as CatchUpMode })
                            }
                          >
                            <option value="run">Run the missed backup once</option>
                            <option value="skip">Skip to the next occurrence</option>
                          </select>
                        </label>
                      </div>

                      <label className="flex items-start gap-2.5 text-[11.5px]">
                        <input
                          type="checkbox"
                          className="mt-0.5 h-4 w-4 accent-[var(--accent)]"
                          checked={form.auto_prune}
                          onChange={(event) =>
                            patchForm(schedule.id, { auto_prune: event.target.checked })
                          }
                        />
                        <span>
                          Apply retention automatically after a <strong>checksum-verified</strong>{" "}
                          scheduled backup
                        </span>
                      </label>

                      <div className="flex flex-wrap items-center gap-2">
                        <button
                          type="button"
                          className="btn btn-primary btn-sm"
                          onClick={() => saveSchedule.mutate({ id: schedule.id, payload: formPayload(form) })}
                          disabled={!dirty || pending}
                        >
                          {saveSchedule.isPending ? <Spinner /> : null} Save schedule
                        </button>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() =>
                            previewRetention.mutate({
                              keep: form.retention_keep,
                              historyKeep: form.history_keep,
                            })
                          }
                          disabled={previewRetention.isPending}
                        >
                          {previewRetention.isPending ? <Spinner /> : <ShieldAlert size={13} />}
                          Preview retention
                        </button>
                        <span className="faint text-[10px]">
                          Preview is read-only. Applying requires the typed token PRUNE.
                        </span>
                      </div>

                      <InlineNote tone="warn">
                        Retention only deletes dumps with a matching verified SHA-256 sidecar, only
                        inside the backups folder, and never the newest verified dump or an
                        unverified one. Oracle, the container and the named volume are untouched.
                      </InlineNote>
                    </div>

                    <div className="rounded-lg border border-[var(--border)] bg-[var(--panel-2)] p-3">
                      <div className="space-y-2.5 text-[11.5px]">
                        <div className="flex items-center justify-between gap-3">
                          <span className="muted">Next run</span>
                          <span className="mono text-right text-[11px]">{nextRunLabel(schedule)}</span>
                        </div>
                        <div className="flex items-center justify-between gap-3">
                          <span className="muted">Catch-up</span>
                          <span className="text-right">
                            {schedule.catch_up === "skip" ? "skip missed runs" : "run once after downtime"}
                          </span>
                        </div>
                        <div className="flex items-center justify-between gap-3">
                          <span className="muted">Last run</span>
                          <span className="text-right">
                            {schedule.last_run_at
                              ? `${timeAgo(schedule.last_run_at)} · ${fmtDate(schedule.last_run_at)}`
                              : "never"}
                          </span>
                        </div>
                        <div className="flex items-center justify-between gap-3">
                          <span className="muted">Last result</span>
                          <span className="flex items-center gap-2 text-right">
                            <Badge
                              tone={
                                schedule.last_status === "succeeded"
                                  ? "success"
                                  : schedule.last_status === "failed"
                                    ? "danger"
                                    : schedule.last_status
                                      ? "warn"
                                      : "neutral"
                              }
                            >
                              {schedule.last_status ?? "none"}
                            </Badge>
                            {schedule.last_finished_at ? (
                              <span className="faint text-[10px]">
                                {timeAgo(schedule.last_finished_at)}
                              </span>
                            ) : null}
                          </span>
                        </div>
                        <div className="border-t border-[var(--border)] pt-2">
                          <div className="muted mb-1">Last summary</div>
                          <div className="text-[11px] leading-relaxed">
                            {schedule.last_summary ?? "No scheduled run recorded yet."}
                          </div>
                        </div>
                        <div className="border-t border-[var(--border)] pt-2 text-[10.5px]">
                          Retain <strong>{form.retention_keep}</strong> verified dump
                          {form.retention_keep === 1 ? "" : "s"}
                          {form.auto_prune ? " · auto-apply enabled" : " · auto-apply off"}
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          <EmptyState
            icon={<CalendarClock size={22} />}
            title="No schedules yet"
            description="Add a schedule to run verified backups on an interval, daily or weekly rule."
          />
        )}
      </Card>

      <Card className="p-4">
        <div className="mb-2.5 flex items-center justify-between">
          <div>
            <div className="card-title">Active job</div>
            <div className="muted text-[11px]">Backup and restore output stream</div>
          </div>
          <span className="faint text-[10px]">1 worker queue</span>
        </div>
        <JobConsole jobId={activeJob} onDone={handleDone} />
      </Card>

      <Card className="p-4">
        <div className="mb-3 flex items-center justify-between">
          <div>
            <div className="card-title flex items-center gap-2">
              <History size={15} className="text-[var(--muted)]" /> Restore verification logs
            </div>
            <div className="muted text-[11px]">Parsed summaries from the restore wrapper</div>
          </div>
          <ScrollText size={15} className="text-[var(--muted)]" />
        </div>
        {backups.isLoading ? (
          <Skeleton className="h-20" />
        ) : restoreLogs.length ? (
          <div className="space-y-2">
            {restoreLogs.map((entry) => (
              <div
                key={entry.name}
                className="flex flex-wrap items-center gap-2 rounded-lg border border-[var(--border)] px-3 py-2"
              >
                <Badge tone={entry.ok ? "success" : "danger"}>
                  {entry.ok ? "verified" : "check"}
                </Badge>
                <div className="min-w-0 flex-1">
                  <div className="mono truncate text-[11px]" title={entry.name}>
                    {entry.name}
                  </div>
                  <div className="muted truncate text-[10px]" title={entry.summary}>
                    {entry.summary || "no manifest summary"}
                  </div>
                </div>
                <span className="muted text-[10.5px]">{timeAgo(entry.modified)}</span>
                <span className="faint text-[10px]">{fmtBytes(entry.size_bytes)}</span>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => setViewLog(entry.name)}
                >
                  View
                </button>
              </div>
            ))}
          </div>
        ) : (
          <EmptyState
            icon={<ScrollText size={20} />}
            title="No restore logs"
            description="Restore verification logs appear here after the first restore run."
          />
        )}
      </Card>

      <ConfirmDialog
        open={confirmOpen}
        onClose={() => setConfirmOpen(false)}
        onConfirm={() => restore.mutate()}
        title="Restore the demo schema?"
        description={`Restore from ${
          selected?.name ?? "the latest dump"
        }. The dump is remapped to ORACLEDOCK_DEMO_RESTORE, then every table is compared with the dump's recorded row counts and a manifest is written. The live schema and named Oracle volume are not touched.`}
        token="RESTORE"
        actionLabel="Run restore"
        tone="danger"
        busy={restore.isPending}
      />

      <Dialog
        open={Boolean(viewLog)}
        onClose={() => setViewLog(null)}
        title={viewLog ?? "Restore log"}
        description={log.data?.error ?? "Latest restore output"}
        width={760}
        footer={
          <>
            <button type="button" className="btn btn-secondary" onClick={() => setViewLog(null)}>
              Close
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => log.refetch()}
              disabled={log.isFetching}
            >
              {log.isFetching ? <Spinner /> : <RotateCw size={13} />} Refresh
            </button>
          </>
        }
      >
        {viewedEntry?.manifest ? <ManifestProof manifest={viewedEntry.manifest} /> : null}
        {log.isLoading ? (
          <div className="space-y-2">
            {[0, 1, 2, 3, 4].map((item) => (
              <Skeleton key={item} className="h-5" />
            ))}
          </div>
        ) : log.data ? (
          <pre className="terminal-body max-h-[55vh] rounded-lg border border-[var(--border)] text-[10.5px]">
            {log.data.lines.length ? log.data.lines.join("\n") : "No lines captured."}
          </pre>
        ) : (
          <div className="muted text-[12px]">No log payload.</div>
        )}
      </Dialog>

      <Dialog
        open={previewOpen}
        onClose={() => setPreviewOpen(false)}
        title="Retention preview"
        description={
          preview
            ? `Keep the newest ${preview.keep} verified dump(s) in ${preview.directory}`
            : "Computing the retention plan…"
        }
        width={760}
        footer={
          <>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => setPreviewOpen(false)}
              disabled={applyRetention.isPending}
            >
              Cancel
            </button>
            <button
              type="button"
              className="btn btn-danger"
              onClick={() =>
                preview &&
                applyRetention.mutate({
                  keep: preview.keep,
                  historyKeep: previewHistoryKeep,
                })
              }
              disabled={
                !previewHasDeletions ||
                pruneToken !== "PRUNE" ||
                applyRetention.isPending
              }
            >
              {applyRetention.isPending ? <Spinner /> : null} Delete{" "}
              {preview?.delete.length ?? 0} dump(s)
              {preview?.history
                ? ` + ${preview.history.jobs.delete_count} job(s), ${preview.history.restore_logs.delete.length} log(s)`
                : ""}
            </button>
          </>
        }
      >
        {preview ? (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="success">{preview.verified} verified</Badge>
              <Badge tone={preview.delete.length ? "warn" : "neutral"}>
                {preview.delete.length} to delete
              </Badge>
              <Badge tone={preview.protected.length ? "warn" : "neutral"}>
                {preview.protected.length} protected
              </Badge>
              <span className="faint text-[10.5px]">
                reclaims {fmtBytes(preview.delete_bytes)}
              </span>
            </div>

            {preview.delete.length ? (
              <div className="table-wrap max-h-64">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Dump</th>
                      <th>Size</th>
                      <th>Created</th>
                    </tr>
                  </thead>
                  <tbody>
                    {preview.delete.map((item) => (
                      <tr key={item.name}>
                        <td className="mono text-[10.5px]">{item.name}</td>
                        <td className="tabular">{fmtBytes(item.size_bytes)}</td>
                        <td className="faint">{fmtDate(item.modified)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : !previewHasDeletions ? (
              <InlineNote tone="success">
                Nothing to remove. The archive already holds {preview.keep} or fewer
                verified dump(s).
              </InlineNote>
            ) : null}

            {preview.protected.length ? (
              <InlineNote tone="warn">
                Skipped because the checksum is not verified:{" "}
                {preview.protected
                  .map((item) => `${item.name} (${item.reason})`)
                  .join(", ")}
                . Retention never deletes unproven evidence.
              </InlineNote>
            ) : null}

            {preview.history ? (
              <InlineNote tone={previewHasDeletions ? "warn" : "success"}>
                History keep {preview.history.jobs.keep}: also prunes restore
                logs/manifests and finished job rows beyond that count —{" "}
                {preview.history.jobs.delete_count} job(s) and{" "}
                {preview.history.restore_logs.delete.length} log(s) would go
                {preview.history.restore_logs.delete.length
                  ? ` (${fmtBytes(preview.history.restore_logs.delete_bytes)})`
                  : ""}
                . Queued and running jobs are never touched.
              </InlineNote>
            ) : null}

            {preview.delete.length || (preview.history && previewHasDeletions) ? (
              <label className="block">
                <span className="muted text-[12px]">
                  Type <span className="code-inline">PRUNE</span> to confirm the deletion
                </span>
                <input
                  className="input mt-2"
                  value={pruneToken}
                  onChange={(event) => setPruneToken(event.target.value)}
                  placeholder="PRUNE"
                  autoComplete="off"
                  spellCheck={false}
                />
              </label>
            ) : null}
          </div>
        ) : (
          <Skeleton className="h-24" />
        )}
      </Dialog>
    </div>
  );
}
