import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Download,
  FileClock,
  KeyRound,
  ShieldCheck,
  ShieldX,
} from "lucide-react";
import { api } from "../lib/api";
import { fmtDate, timeAgo, type Tone } from "../lib/format";
import type { AuditEvent, AuditVerification } from "../lib/types";
import {
  Badge,
  Card,
  CopyButton,
  Dialog,
  EmptyState,
  InlineNote,
  PageHeader,
  Skeleton,
  Spinner,
} from "../components/ui";
import { useToast } from "../components/Toast";

const PAGE_SIZE = 25;

function statusTone(status: string): Tone {
  if (status === "succeeded") return "success";
  if (status === "failed") return "danger";
  if (status === "running") return "teal";
  if (status === "queued") return "warn";
  if (status === "interrupted") return "warn";
  return "neutral";
}

function shortHash(hash: string | null | undefined): string {
  if (!hash) return "legacy";
  return `${hash.slice(0, 12)}…`;
}

function ChainState({ proof }: { proof: AuditVerification | undefined }) {
  if (!proof) {
    return (
      <div className="flex items-center gap-2">
        <Skeleton className="h-6 w-28" />
      </div>
    );
  }
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Badge tone={proof.chain_valid === false ? "danger" : "success"}>
        {proof.chain_valid === false ? "chain broken" : "chain valid"}
      </Badge>
      <Badge
        tone={
          proof.signatures_valid === false
            ? proof.signing_available === false
              ? "warn"
              : "danger"
            : "success"
        }
      >
        {proof.signatures_valid === false
          ? proof.signing_available === false
            ? "signing unavailable"
            : "signature gap"
          : "signatures valid"}
      </Badge>
      <span className="muted text-[11px]">
        {proof.checked} hashed · {proof.signed ?? 0} signed · {proof.unsigned ?? 0} unsigned ·{" "}
        {proof.legacy} legacy
      </span>
      {proof.anchored ? <Badge tone="neutral">pruned anchor</Badge> : null}
    </div>
  );
}

function VerificationCard({ proof }: { proof: AuditVerification | undefined }) {
  if (!proof) {
    return (
      <Card className="p-4">
        <Skeleton className="h-24" />
      </Card>
    );
  }
  const chainOk = proof.chain_valid !== false;
  const signaturesOk = proof.signatures_valid !== false;
  const healthy = chainOk && signaturesOk;
  const title = !chainOk
    ? "Audit chain broken"
    : !signaturesOk
      ? "Audit chain verified · signature gap"
      : "Audit chain verified";
  const detail = !chainOk
    ? `Event ${proof.broken_at ?? "?"}: ${proof.reason ?? "chain verification failed"}.`
    : !signaturesOk
      ? proof.signing_available === false
        ? `Signing key unavailable: ${proof.signing_error ?? "new events are unsigned"}.`
        : `Event ${proof.signature_broken_at ?? "?"}: ${
            proof.signature_reason ?? "signature verification failed"
          }.`
      : proof.checked
        ? `${proof.checked} chained events recomputed. ${proof.signed ?? 0} signed, ${proof.unsigned ?? 0} unsigned, ${proof.legacy} legacy.`
        : "No chained events yet; new operations will start the chain.";
  return (
    <Card className="p-4">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div
            className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border ${
              healthy
                ? "border-[var(--success)]/30 bg-[var(--success)]/10 text-[var(--success)]"
                : chainOk
                  ? "border-[var(--warn)]/30 bg-[var(--warn)]/10 text-[var(--warn)]"
                  : "border-[var(--danger)]/30 bg-[var(--danger)]/10 text-[var(--danger)]"
            }`}
          >
            {healthy ? <ShieldCheck size={17} /> : <ShieldX size={17} />}
          </div>
          <div>
            <div className="card-title">{title}</div>
            <div className="muted mt-0.5 max-w-xl text-[11.5px] leading-relaxed">
              {detail}
            </div>
          </div>
        </div>
        <ChainState proof={proof} />
      </div>
      <div className="grid gap-2 text-[10.5px] sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-lg border border-[var(--border)] bg-[var(--panel-2)] px-3 py-2">
          <div className="faint mb-0.5">Chain head</div>
          <div className="flex items-center gap-1">
            <span className="mono truncate">{shortHash(proof.chain_head)}</span>
            {proof.chain_head ? <CopyButton value={proof.chain_head} /> : null}
          </div>
        </div>
        <div className="rounded-lg border border-[var(--border)] bg-[var(--panel-2)] px-3 py-2">
          <div className="faint mb-0.5">Pruned-history anchor</div>
          <div className="mono truncate">
            {proof.anchor ? `#${proof.anchor.seq} · ${shortHash(proof.anchor.hash)}` : "none yet"}
          </div>
        </div>
        <div className="rounded-lg border border-[var(--border)] bg-[var(--panel-2)] px-3 py-2">
          <div className="faint mb-0.5">Checked at</div>
          <div>{fmtDate(proof.generated_at)}</div>
        </div>
        <div className="rounded-lg border border-[var(--border)] bg-[var(--panel-2)] px-3 py-2">
          <div className="faint mb-0.5">Signing key (Ed25519)</div>
          <div className="flex items-center gap-1">
            <span className="mono truncate">
              {proof.key_fingerprint ? shortHash(proof.key_fingerprint) : "not initialised"}
            </span>
            {proof.key_fingerprint ? <CopyButton value={proof.key_fingerprint} /> : null}
          </div>
        </div>
      </div>
      <div className="faint mt-2.5 text-[10px] leading-relaxed">{proof.note}</div>
    </Card>
  );
}

export function Audit() {
  const toast = useToast();
  const [offset, setOffset] = useState(0);
  const [action, setAction] = useState("");
  const [status, setStatus] = useState("");
  const [since, setSince] = useState("all");
  const [selected, setSelected] = useState<AuditEvent | null>(null);
  const [exporting, setExporting] = useState(false);

  const sinceIso = useMemo(() => {
    if (since === "all") return undefined;
    const hours = Number(since);
    if (!Number.isFinite(hours) || hours <= 0) return undefined;
    return new Date(Date.now() - hours * 3600 * 1000).toISOString();
  }, [since]);

  const audit = useQuery({
    queryKey: ["audit", { limit: PAGE_SIZE, offset, action, status, since }],
    queryFn: () =>
      api.auditQuery({
        limit: PAGE_SIZE,
        offset,
        action: action || undefined,
        status: status || undefined,
        since: sinceIso,
      }),
    refetchInterval: 20000,
  });

  const proof = useQuery({
    queryKey: ["audit-verify"],
    queryFn: api.auditVerify,
    refetchInterval: 30000,
  });

  const events = audit.data?.events ?? [];
  const total = audit.data?.total ?? 0;
  const page = Math.floor(offset / PAGE_SIZE) + 1;
  const pages = Math.max(Math.ceil(total / PAGE_SIZE), 1);

  const changeFilter = (setter: (value: string) => void) => (value: string) => {
    setter(value);
    setOffset(0);
  };

  const exportBundle = async () => {
    setExporting(true);
    try {
      const response = await fetch(api.auditExportUrl());
      if (!response.ok) throw new Error(`Export failed (HTTP ${response.status})`);
      const bundle = await response.json();
      const blob = new Blob([JSON.stringify(bundle, null, 2)], {
        type: "application/json",
      });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `oracledock-audit-bundle-${new Date()
        .toISOString()
        .slice(0, 19)
        .replace(/[:T]/g, "")}.json`;
      link.click();
      URL.revokeObjectURL(url);
      toast.push(`Exported signed bundle with ${bundle.events?.length ?? 0} events`, "success");
    } catch (error) {
      toast.push((error as Error).message, "danger");
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow="Verify"
        title="Audit trail"
        description="Every lifecycle, backup, restore and test action is recorded. Events are hash-chained and signed with a local Ed25519 key, making edits, deletions and reordering evident."
        actions={
          <div className="flex items-center gap-2">
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => proof.refetch()}
              disabled={proof.isFetching}
            >
              {proof.isFetching ? <Spinner /> : <ShieldCheck size={14} />}
              Verify chain
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={exportBundle}
              disabled={exporting}
            >
              {exporting ? <Spinner /> : <Download size={14} />}
              Export bundle
            </button>
          </div>
        }
      />

      <InlineNote tone="neutral">
        New events are hash-chained and signed with a local Ed25519 key. This detects edits,
        deletions and reordering of stored rows. It is not remote attestation: an operator
        with both the SQLite file and the private key could rebuild the chain. Compare{" "}
        <span className="code-inline">chain_head</span> or verify the exported bundle offline
        to detect removal of the newest events.
      </InlineNote>

      <VerificationCard proof={proof.data} />

      <Card className="p-4">
        <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
          <div>
            <div className="card-title">Stored events</div>
            <div className="muted text-[11px]">
              {total} matching events · newest first
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              className="input w-[170px]"
              value={action}
              onChange={(event) => changeFilter(setAction)(event.target.value)}
              aria-label="Filter by action"
            >
              <option value="">All actions</option>
              {(audit.data?.actions ?? []).map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </select>
            <select
              className="input w-[140px]"
              value={status}
              onChange={(event) => changeFilter(setStatus)(event.target.value)}
              aria-label="Filter by status"
            >
              <option value="">All statuses</option>
              {(audit.data?.statuses ?? []).map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </select>
            <select
              className="input w-[140px]"
              value={since}
              onChange={(event) => changeFilter(setSince)(event.target.value)}
              aria-label="Filter by time"
            >
              <option value="all">All time</option>
              <option value="1">Last hour</option>
              <option value="24">Last 24 hours</option>
              <option value="168">Last 7 days</option>
            </select>
          </div>
        </div>

        {events.length ? (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>When</th>
                  <th>Action</th>
                  <th>Status</th>
                  <th>Detail</th>
                  <th>Hash</th>
                </tr>
              </thead>
              <tbody>
                {events.map((event) => (
                  <tr
                    key={event.id}
                    className="cursor-pointer"
                    onClick={() => setSelected(event)}
                  >
                    <td className="faint whitespace-nowrap" title={event.ts}>
                      {timeAgo(event.ts)}
                    </td>
                    <td className="font-medium text-[var(--text)]">{event.action}</td>
                    <td>
                      <Badge tone={statusTone(event.status)}>{event.status}</Badge>
                    </td>
                    <td className="muted max-w-[360px] truncate text-[11px]">
                      {event.detail || "—"}
                    </td>
                    <td className="mono faint text-[10px]">{shortHash(event.hash)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState
            icon={<FileClock size={20} />}
            title={audit.isLoading ? "Loading audit trail" : "No matching events"}
            description={
              audit.isLoading
                ? "Reading the local audit store."
                : "Adjust the filters or run an operation to populate the trail."
            }
          />
        )}

        <div className="mt-3 flex items-center justify-between gap-2 text-[11px]">
          <span className="faint">
            Page {page} of {pages}
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setOffset(Math.max(offset - PAGE_SIZE, 0))}
              disabled={offset === 0}
            >
              Previous
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setOffset(offset + PAGE_SIZE)}
              disabled={offset + PAGE_SIZE >= total}
            >
              Next
            </button>
          </div>
        </div>
      </Card>

      <Dialog
        open={selected !== null}
        onClose={() => setSelected(null)}
        title="Audit event"
        description={selected ? `Event #${selected.id} · ${selected.action}` : undefined}
        width={640}
      >
        {selected ? (
          <div className="space-y-3 text-[11.5px]">
            <div className="grid gap-2 sm:grid-cols-2">
              <div>
                <div className="faint text-[10px]">Recorded</div>
                <div>{fmtDate(selected.ts)}</div>
              </div>
              <div>
                <div className="faint text-[10px]">Status</div>
                <Badge tone={statusTone(selected.status)}>{selected.status}</Badge>
              </div>
            </div>
            <div>
              <div className="faint text-[10px]">Detail</div>
              <div className="mono whitespace-pre-wrap break-words">
                {selected.detail || "—"}
              </div>
            </div>
            <div className="space-y-2 rounded-lg border border-[var(--border)] bg-[var(--panel-2)] p-3">
              <div>
                <div className="faint flex items-center gap-1 text-[10px]">
                  <KeyRound size={11} /> Stored hash
                </div>
                <div className="mono flex items-start gap-1 break-all text-[10.5px]">
                  <span className="flex-1">{selected.hash ?? "legacy event (pre-chain)"}</span>
                  {selected.hash ? <CopyButton value={selected.hash} /> : null}
                </div>
              </div>
              <div>
                <div className="faint text-[10px]">Previous hash</div>
                <div className="mono break-all text-[10.5px]">
                  {selected.prev_hash || "(chain start)"}
                </div>
              </div>
              <div>
                <div className="faint text-[10px]">Signature · Ed25519</div>
                <div className="mono flex items-start gap-1 break-all text-[10.5px]">
                  <span className="flex-1">
                    {selected.sig
                      ? `${selected.sig.slice(0, 24)}… · key ${selected.key_id}`
                      : "unsigned (pre-signing or key unavailable)"}
                  </span>
                  {selected.sig ? <CopyButton value={selected.sig} /> : null}
                </div>
              </div>
            </div>
          </div>
        ) : null}
      </Dialog>
    </div>
  );
}
