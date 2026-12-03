import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import CodeMirror from "@uiw/react-codemirror";
import { PLSQL, sql } from "@codemirror/lang-sql";
import { oneDark } from "@codemirror/theme-one-dark";
import { Play, RotateCcw, ShieldCheck, Sparkles } from "lucide-react";
import { api } from "../lib/api";
import { fmtNumber, timeAgo } from "../lib/format";
import { useTheme } from "../lib/theme";
import {
  Badge,
  Card,
  EmptyState,
  InlineNote,
  PageHeader,
  Spinner,
} from "../components/ui";
import { ResultGrid } from "../components/ResultGrid";
import { useToast } from "../components/Toast";

const SAMPLE = `SELECT d.department_name,
       COUNT(e.employee_id) AS headcount,
       ROUND(AVG(e.salary), 2) AS avg_salary
  FROM departments d
  LEFT JOIN employees e ON e.department_id = d.department_id
 GROUP BY d.department_name
 ORDER BY headcount DESC`;

export function Workbench() {
  const { dark } = useTheme();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [sqlText, setSqlText] = useState(SAMPLE);
  const [maxRows, setMaxRows] = useState(200);

  const run = useMutation({
    mutationFn: () => api.runSql(sqlText, maxRows),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["history"] });
    },
    onError: (error: Error) => toast.push(error.message, "danger"),
  });

  const history = useQuery({
    queryKey: ["history"],
    queryFn: () => api.history(15),
    staleTime: 15000,
  });

  const execute = () => {
    if (!sqlText.trim() || run.isPending) return;
    run.mutate();
  };

  return (
    <div>
      <PageHeader
        eyebrow="Explore"
        title="SQL workbench"
        description="Read-only SELECT workbench backed by a read-only Oracle transaction. Results are capped and timed."
        actions={
          <span className="badge tone-teal">
            <ShieldCheck size={12} /> SELECT only
          </span>
        }
      />

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_300px]">
        <div className="space-y-4">
          <Card className="overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] px-3.5 py-2.5">
              <div className="flex items-center gap-2">
                <span className="eyebrow">Query editor</span>
                <span className="faint text-[10px]">Ctrl + Enter to run</span>
              </div>
              <div className="flex items-center gap-1.5">
                <select
                  className="select w-auto"
                  value={maxRows}
                  onChange={(event) => setMaxRows(Number(event.target.value))}
                  title="Maximum rows to fetch"
                >
                  {[100, 200, 500, 1000].map((value) => (
                    <option key={value} value={value}>
                      {value} rows
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => setSqlText(SAMPLE)}
                >
                  <Sparkles size={13} /> Sample
                </button>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => setSqlText("")}
                >
                  <RotateCcw size={13} /> Clear
                </button>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={execute}
                  disabled={run.isPending || !sqlText.trim()}
                >
                  {run.isPending ? <Spinner /> : <Play size={13} />}
                  Run
                </button>
              </div>
            </div>
            <div
              className="bg-[var(--terminal-bg)]"
              onKeyDown={(event) => {
                if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
                  event.preventDefault();
                  execute();
                }
              }}
            >
              <CodeMirror
                value={sqlText}
                height="260px"
                theme={dark ? oneDark : "light"}
                extensions={[sql({ dialect: PLSQL })]}
                onChange={(value) => setSqlText(value)}
                basicSetup={{
                  lineNumbers: true,
                  foldGutter: false,
                  highlightActiveLine: true,
                  autocompletion: true,
                }}
              />
            </div>
          </Card>

          {run.isError ? (
            <Card className="border-[var(--danger)] p-4">
              <div className="text-[12px] font-semibold text-[var(--danger)]">Query failed</div>
              <pre className="mono mt-2 whitespace-pre-wrap break-words text-[11.5px] text-[var(--text-soft)]">
                {(run.error as Error).message}
              </pre>
            </Card>
          ) : null}

          {run.data ? (
            <Card className="p-4 sm:p-5 rise-in">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="card-title">Results</div>
                  <div className="muted mt-0.5 flex flex-wrap items-center gap-2 text-[11px]">
                    <Badge tone="neutral">{fmtNumber(run.data.row_count)} rows</Badge>
                    <span>{run.data.duration_ms} ms</span>
                    <span className="faint">cap {run.data.max_rows} rows</span>
                  </div>
                </div>
                {run.data.truncated ? (
                  <Badge tone="warn">truncated</Badge>
                ) : (
                  <Badge tone="success">complete</Badge>
                )}
              </div>
              {run.data.truncated ? (
                <div className="mb-3">
                  <InlineNote tone="warn">
                    The result was capped at {run.data.max_rows} rows. Narrow the query or
                    raise the cap before exporting.
                  </InlineNote>
                </div>
              ) : null}
              <ResultGrid columns={run.data.columns} rows={run.data.rows} />
            </Card>
          ) : (
            <Card className="p-0">
              <EmptyState
                icon={<Play size={22} />}
                title="Run your first query"
                description="Press Ctrl+Enter or hit Run. Only SELECT statements are accepted; DML and DDL are rejected before reaching Oracle."
              />
            </Card>
          )}

          <InlineNote tone="neutral">
            The workbench runs each statement inside <span className="code-inline">SET TRANSACTION READ ONLY</span>,
            so accidental writes fail at the database as well as in the parser guard.
          </InlineNote>
        </div>

        <Card className="h-fit p-3.5">
          <div className="mb-2.5 flex items-center justify-between">
            <span className="eyebrow">Query history</span>
            <span className="faint text-[10px]">{history.data?.queries.length ?? 0} recent</span>
          </div>
          <div className="space-y-1.5">
            {history.data?.queries.length ? (
              history.data.queries.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className="w-full rounded-lg border border-transparent px-2.5 py-2 text-left hover:border-[var(--border)] hover:bg-[var(--panel-2)]"
                  onClick={() => setSqlText(item.sql_text)}
                  title={item.sql_text}
                >
                  <div className="flex items-center gap-1.5">
                    <span
                      className={`dot ${
                        item.status === "ok" ? "dot-success" : "dot-danger"
                      }`}
                    />
                    <span className="mono faint min-w-0 flex-1 truncate text-[10px]">
                      {item.sql_text.replace(/\s+/g, " ")}
                    </span>
                  </div>
                  <div className="faint mt-0.5 pl-3.5 text-[9.5px]">
                    {fmtNumber(item.row_count)} rows · {item.duration_ms} ms ·{" "}
                    {timeAgo(item.ts)}
                  </div>
                </button>
              ))
            ) : (
              <div className="muted py-6 text-center text-[11.5px]">
                Executed statements will appear here.
              </div>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}
