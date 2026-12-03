import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Download,
  Pause,
  Play,
  RefreshCw,
  ScrollText,
  TerminalSquare,
} from "lucide-react";
import { api } from "../lib/api";
import {
  Card,
  EmptyState,
  ErrorState,
  InlineNote,
  PageHeader,
  Skeleton,
  Tabs,
} from "../components/ui";

export function Logs() {
  const [source, setSource] = useState("container");
  const [tail, setTail] = useState(300);
  const [auto, setAuto] = useState(true);

  const logs = useQuery({
    queryKey: ["logs", source, tail],
    queryFn: () => api.logs(source, tail),
    refetchInterval: auto ? (source === "container" ? 4000 : 6000) : false,
    staleTime: 1000,
  });

  const lines = logs.data?.lines ?? [];

  const download = () => {
    const blob = new Blob([lines.join("\n")], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `oracledock-${source}-${new Date().toISOString().slice(0, 19).replace(/:/g, "-")}.log`;
    anchor.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div>
      <PageHeader
        eyebrow="Inspect"
        title="Logs"
        description="Tail the container log through Docker, or read the newest restore verification transcript without touching the database."
        actions={
          <>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setAuto((value) => !value)}
            >
              {auto ? <Pause size={13} /> : <Play size={13} />}
              {auto ? "Pause auto-refresh" : "Resume auto-refresh"}
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => logs.refetch()}
              disabled={logs.isFetching}
            >
              <RefreshCw size={13} className={logs.isFetching ? "animate-spin" : ""} /> Refresh
            </button>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={download}
              disabled={!lines.length}
            >
              <Download size={13} /> Download
            </button>
          </>
        }
      />

      <Card className="overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border)] px-3.5 py-2.5">
          <Tabs
            value={source}
            onChange={(value) => {
              setSource(value);
              logs.refetch();
            }}
            tabs={[
              { id: "container", label: "Container log" },
              { id: "restore", label: "Restore log" },
            ]}
          />
          <div className="flex items-center gap-2">
            <span className="faint text-[10.5px]">
              {auto ? "auto-refresh on" : "paused"} · {logs.dataUpdatedAt ? "live" : "idle"}
            </span>
            <select
              className="select w-auto"
              value={tail}
              onChange={(event) => setTail(Number(event.target.value))}
            >
              {[100, 300, 600, 1000].map((value) => (
                <option key={value} value={value}>
                  last {value} lines
                </option>
              ))}
            </select>
          </div>
        </div>

        {logs.isError ? (
          <div className="p-4">
            <ErrorState message={(logs.error as Error).message} onRetry={() => logs.refetch()} />
          </div>
        ) : (
          <div className="terminal rounded-none border-0">
            <div className="terminal-head">
              <span className="terminal-dot" />
              <span className="terminal-dot" />
              <span className="terminal-dot" />
              <span className="ml-2 flex items-center gap-1.5 text-[11px] text-[var(--terminal-text)]">
                {source === "container" ? <TerminalSquare size={12} /> : <ScrollText size={12} />}
                {source === "container" ? "docker logs oracledock-oracle" : "backups/logs (newest)"}
              </span>
            </div>
            {logs.isLoading ? (
              <div className="space-y-1.5 p-3">
                {[0, 1, 2, 3, 4, 5].map((item) => (
                  <Skeleton key={item} className="h-4" />
                ))}
              </div>
            ) : lines.length ? (
              <div className="terminal-body max-h-[62vh] overflow-auto">
                {lines.map((line, index) => (
                  <div key={`${index}-${line.slice(0, 12)}`} className="flex gap-3">
                    <span className="w-9 shrink-0 select-none text-right text-[var(--terminal-dim)] tabular">
                      {index + 1}
                    </span>
                    <span className="whitespace-pre-wrap break-all">{line}</span>
                  </div>
                ))}
              </div>
            ) : (
              <EmptyState
                icon={<ScrollText size={22} />}
                title={source === "restore" ? "No restore logs yet" : "No log lines"}
                description={
                  logs.data?.error ??
                  (source === "restore"
                    ? "Restore transcripts appear here after a restore run."
                    : "The container log is empty or unavailable.")
                }
              />
            )}
          </div>
        )}
      </Card>

      <div className="mt-3">
        <InlineNote tone="neutral">
          Container logs are fetched with a bounded <span className="code-inline">--tail</span>.
          Restore logs are read from the mounted backups directory. Neither view exposes environment
          variables or credentials.
        </InlineNote>
      </div>
    </div>
  );
}
