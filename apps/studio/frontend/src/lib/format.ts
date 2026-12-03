const numberFormatter = new Intl.NumberFormat("en-US");

export function fmtNumber(value: number | null | undefined): string {
  if (value === null || value === undefined) return "n/a";
  return numberFormatter.format(value);
}

export function fmtBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return "n/a";
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let value = bytes / 1024;
  let index = 0;
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024;
    index += 1;
  }
  return `${value.toFixed(value >= 100 ? 0 : value >= 10 ? 1 : 2)} ${units[index]}`;
}

export function fmtDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "n/a";
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  if (days > 0) return `${days}d ${hours}h`;
  if (hours > 0) return `${hours}h ${minutes}m`;
  if (minutes > 0) return `${minutes}m ${seconds % 60}s`;
  return `${seconds}s`;
}

export function fmtDate(value: string | null | undefined): string {
  if (!value) return "n/a";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function timeAgo(value: string | null | undefined): string {
  if (!value) return "n/a";
  const then = new Date(value).getTime();
  if (Number.isNaN(then)) return value;
  const seconds = Math.max(Math.floor((Date.now() - then) / 1000), 0);
  if (seconds < 60) return `${seconds}s ago`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
}

export type Tone = "success" | "warn" | "danger" | "neutral" | "accent" | "teal";

export function healthTone(health: string | undefined): Tone {
  const value = (health ?? "").toLowerCase();
  if (value === "healthy" || value === "running") return "success";
  if (value === "starting" || value === "unhealthy" || value === "restarting") return "warn";
  if (value === "missing" || value === "exited" || value === "dead") return "danger";
  return "neutral";
}

export function jobTone(status: string): Tone {
  if (status === "succeeded") return "success";
  if (status === "running") return "teal";
  if (status === "queued") return "warn";
  if (status === "failed") return "danger";
  return "neutral";
}

export function shortDigest(image: string | null | undefined): string {
  if (!image) return "n/a";
  const match = image.match(/@sha256:([0-9a-f]{8})/);
  return match ? `sha256:${match[1]}...` : image;
}

export function valuePreview(value: unknown): string {
  if (value === null || value === undefined) return "NULL";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}
