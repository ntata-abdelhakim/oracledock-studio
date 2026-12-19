import { useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Check,
  CheckCircle2,
  Copy,
  Info,
  Loader2,
  RefreshCw,
  X,
} from "lucide-react";
import type { Tone } from "../lib/format";

export function Card({
  children,
  className = "",
  soft = false,
}: {
  children: ReactNode;
  className?: string;
  soft?: boolean;
}) {
  return <div className={`${soft ? "panel-soft" : "panel"} ${className}`}>{children}</div>;
}

export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
}: {
  eyebrow?: string;
  title: string;
  description?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div>
        {eyebrow ? (
          <div className="mb-2.5 flex items-center gap-2">
            <span className="h-[2px] w-4 rounded-full bg-[var(--accent)]" />
            <span className="eyebrow">{eyebrow}</span>
          </div>
        ) : null}
        <h1 className="page-title">{title}</h1>
        {description ? (
          <p className="muted mt-2 max-w-2xl text-[12.5px] leading-relaxed">{description}</p>
        ) : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </div>
  );
}

export function Badge({
  children,
  tone = "neutral",
  className = "",
}: {
  children: ReactNode;
  tone?: Tone;
  className?: string;
}) {
  return <span className={`badge tone-${tone} ${className}`}>{children}</span>;
}

export function Dot({ tone = "neutral", pulse = false }: { tone?: Tone; pulse?: boolean }) {
  return <span className={`dot dot-${tone} ${pulse ? "dot-pulse" : ""}`} />;
}

export function StatusPill({
  health,
  label,
  pulse = true,
}: {
  health: string | undefined;
  label?: string;
  pulse?: boolean;
}) {
  const normalized = (health ?? "unknown").toLowerCase();
  const tone: Tone =
    normalized === "healthy" || normalized === "running"
      ? "success"
      : ["starting", "unhealthy", "restarting", "degraded", "disconnected"].includes(normalized)
        ? "warn"
        : normalized === "unknown"
          ? "neutral"
          : "danger";
  const text = label ?? normalized;
  return (
    <span className={`badge tone-${tone}`}>
      <Dot tone={tone} pulse={pulse && tone === "success"} />
      {text}
    </span>
  );
}

export function Spinner({ className = "" }: { className?: string }) {
  return <Loader2 className={`animate-spin ${className}`} size={16} />;
}

export function Skeleton({ className = "" }: { className?: string }) {
  return <div className={`skeleton ${className}`} />;
}

export function PageSkeleton() {
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <Skeleton className="h-9 w-64" />
        <Skeleton className="h-9 w-32" />
      </div>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {[0, 1, 2, 3].map((item) => (
          <Skeleton key={item} className="h-28" />
        ))}
      </div>
      <Skeleton className="h-72" />
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon?: ReactNode;
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-6 py-14 text-center">
      {icon ? <div className="empty-state-icon mb-1.5">{icon}</div> : null}
      <div className="text-[14px] font-semibold">{title}</div>
      {description ? <div className="muted max-w-md text-[12.5px]">{description}</div> : null}
      {action ? <div className="mt-2">{action}</div> : null}
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div className="panel flex items-start gap-3 p-4">
      <AlertTriangle className="mt-0.5 shrink-0 text-[var(--danger)]" size={18} />
      <div className="min-w-0 flex-1">
        <div className="text-[13px] font-semibold">Something went wrong</div>
        <div className="muted mt-0.5 break-words text-[12px]">{message}</div>
      </div>
      {onRetry ? (
        <button type="button" className="btn btn-secondary btn-sm" onClick={onRetry}>
          <RefreshCw size={13} /> Retry
        </button>
      ) : null}
    </div>
  );
}

export function Tabs({
  tabs,
  value,
  onChange,
}: {
  tabs: { id: string; label: string; count?: number }[];
  value: string;
  onChange: (id: string) => void;
}) {
  return (
    <div className="tabs">
      {tabs.map((tab) => (
        <button
          key={tab.id}
          type="button"
          className={`tab ${value === tab.id ? "tab-active" : ""}`}
          onClick={() => onChange(tab.id)}
        >
          {tab.label}
          {tab.count !== undefined ? (
            <span className="faint text-[10.5px] tabular">{tab.count}</span>
          ) : null}
        </button>
      ))}
    </div>
  );
}

export function Dialog({
  open,
  onClose,
  title,
  description,
  children,
  footer,
  width = 480,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  children?: ReactNode;
  footer?: ReactNode;
  width?: number;
}) {
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const handler = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handler);
    const timer = window.setTimeout(() => {
      const focusable = panelRef.current?.querySelector<HTMLElement>(
        "input, button, textarea, select, [tabindex]",
      );
      focusable?.focus();
    }, 40);
    return () => {
      window.removeEventListener("keydown", handler);
      window.clearTimeout(timer);
    };
  }, [open, onClose]);

  if (!open) return null;

  return createPortal(
    <div
      className="dialog-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        className="dialog rise-in"
        ref={panelRef}
        style={{ maxWidth: width }}
        role="dialog"
        aria-modal="true"
        aria-label={title}
      >
        <div className="flex items-start justify-between gap-3 border-b border-[var(--border)] px-5 py-4">
          <div>
            <div className="dialog-title text-[15px] font-semibold">{title}</div>
            {description ? <div className="muted mt-1 text-[12.5px]">{description}</div> : null}
          </div>
          <button
            type="button"
            className="btn btn-ghost btn-icon -mr-1 -mt-1"
            onClick={onClose}
            aria-label="Close dialog"
          >
            <X size={16} />
          </button>
        </div>
        {children ? <div className="px-5 py-4">{children}</div> : null}
        {footer ? (
          <div className="flex items-center justify-end gap-2 border-t border-[var(--border)] px-5 py-3.5">
            {footer}
          </div>
        ) : null}
      </div>
    </div>,
    document.body,
  );
}

export function ConfirmDialog({
  open,
  onClose,
  onConfirm,
  title,
  description,
  token,
  actionLabel,
  tone = "danger",
  busy = false,
}: {
  open: boolean;
  onClose: () => void;
  onConfirm: () => void;
  title: string;
  description: string;
  token: string;
  actionLabel: string;
  tone?: "danger" | "accent";
  busy?: boolean;
}) {
  const [value, setValue] = useState("");

  useEffect(() => {
    if (open) setValue("");
  }, [open]);

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={title}
      description={description}
      footer={
        <>
          <button type="button" className="btn btn-secondary" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button
            type="button"
            className={`btn ${tone === "danger" ? "btn-danger" : "btn-primary"}`}
            onClick={onConfirm}
            disabled={busy || value !== token}
          >
            {busy ? <Spinner /> : null}
            {actionLabel}
          </button>
        </>
      }
    >
      <label className="block">
        <span className="muted text-[12px]">
          Type <span className="code-inline">{token}</span> to confirm
        </span>
        <input
          className="input mt-2"
          value={value}
          onChange={(event) => setValue(event.target.value)}
          placeholder={token}
          autoComplete="off"
          spellCheck={false}
        />
      </label>
    </Dialog>
  );
}

export function CopyButton({ value, label }: { value: string; label?: string }) {
  const [copied, setCopied] = useState(false);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };

  return (
    <button
      type="button"
      className={`btn btn-ghost ${label ? "btn-sm" : "btn-icon-sm"}`}
      onClick={copy}
      title="Copy to clipboard"
      aria-label={label ? undefined : "Copy to clipboard"}
    >
      {copied ? <Check size={13} className="text-[var(--success)]" /> : <Copy size={13} />}
      {label ? <span>{copied ? "Copied" : label}</span> : null}
    </button>
  );
}

export function InlineNote({
  tone = "neutral",
  children,
}: {
  tone?: "neutral" | "warn" | "danger" | "success";
  children: ReactNode;
}) {
  const icon =
    tone === "warn" ? (
      <AlertTriangle size={15} />
    ) : tone === "danger" ? (
      <AlertTriangle size={15} />
    ) : tone === "success" ? (
      <CheckCircle2 size={15} />
    ) : (
      <Info size={15} />
    );
  return (
    <div className={`inline-note tone-${tone} flex items-start gap-2 rounded-xl border px-3.5 py-2.5 text-[12px]`}>
      <span className="mt-0.5 shrink-0">{icon}</span>
      <div className="min-w-0 leading-relaxed">{children}</div>
    </div>
  );
}

export function SortIcon({ active, dir }: { active: boolean; dir: "asc" | "desc" }) {
  if (!active) return <ArrowUp size={11} className="opacity-30" />;
  return dir === "asc" ? <ArrowUp size={11} /> : <ArrowDown size={11} />;
}
