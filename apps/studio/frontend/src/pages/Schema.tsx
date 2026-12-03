import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  Download,
  KeyRound,
  Layers,
  Search,
  Table2,
} from "lucide-react";
import { api } from "../lib/api";
import { fmtBytes, fmtNumber } from "../lib/format";
import { Badge, Card, EmptyState, ErrorState, PageHeader, Skeleton, Tabs } from "../components/ui";

const CONSTRAINT_LABELS: Record<string, string> = {
  P: "PRIMARY KEY",
  U: "UNIQUE",
  R: "FOREIGN KEY",
  C: "CHECK",
  V: "CHECK OPTION",
  O: "READ ONLY",
  H: "HASH",
};

export function Schema() {
  const tables = useQuery({ queryKey: ["schema-tables"], queryFn: api.schemaTables, staleTime: 30000 });
  const [selected, setSelected] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [tab, setTab] = useState("columns");

  const list = tables.data?.tables ?? [];

  useEffect(() => {
    if (!selected && list.length) setSelected(list[0].name);
  }, [list, selected]);

  const filtered = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return needle ? list.filter((table) => table.name.toLowerCase().includes(needle)) : list;
  }, [list, search]);

  const detail = useQuery({
    queryKey: ["schema-table", selected],
    queryFn: () => api.schemaTable(selected as string),
    enabled: Boolean(selected),
    staleTime: 30000,
  });

  if (tables.isError) {
    return (
      <ErrorState
        message={(tables.error as Error).message}
        onRetry={() => tables.refetch()}
      />
    );
  }

  return (
    <div>
      <PageHeader
        eyebrow="Explore"
        title="Schema explorer"
        description="Tables, columns, constraints and indexes in ORACLEDOCK_DEMO, straight from the data dictionary."
        actions={
          <span className="code-inline">
            {fmtNumber(list.length)} tables · {fmtNumber(list.reduce((sum, item) => sum + (item.rows ?? 0), 0))} rows
          </span>
        }
      />

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[300px_minmax(0,1fr)]">
        <Card className="h-fit p-3">
          <div className="relative mb-2">
            <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-[var(--muted)]" />
            <input
              className="input pl-9"
              placeholder="Filter tables..."
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </div>
          <div className="space-y-1">
            {tables.isLoading
              ? [0, 1, 2, 3, 4].map((item) => <Skeleton key={item} className="h-12" />)
              : filtered.map((table) => (
                  <button
                    key={table.name}
                    type="button"
                    onClick={() => setSelected(table.name)}
                    className={`w-full rounded-lg border px-3 py-2 text-left transition ${
                      selected === table.name
                        ? "border-[var(--accent)] bg-[var(--accent-weak)]"
                        : "border-transparent hover:border-[var(--border)] hover:bg-[var(--panel-2)]"
                    }`}
                  >
                    <div className="flex items-center gap-2">
                      <Table2 size={13} className="shrink-0 text-[var(--muted)]" />
                      <span className="min-w-0 flex-1 truncate text-[12px] font-semibold">
                        {table.name}
                      </span>
                      <span className="faint text-[10px] tabular">{fmtNumber(table.rows)} rows</span>
                    </div>
                    <div className="faint mt-0.5 pl-[21px] text-[10px]">
                      {table.columns} columns · {fmtBytes(table.size_bytes)}
                    </div>
                  </button>
                ))}
            {!tables.isLoading && filtered.length === 0 ? (
              <EmptyState title="No tables matched" description="Try a different filter." />
            ) : null}
          </div>
        </Card>

        <Card className="min-w-0 p-4 sm:p-5">
          {detail.isLoading || !selected ? (
            <div className="space-y-3">
              <Skeleton className="h-8 w-56" />
              <Skeleton className="h-5 w-72" />
              <Skeleton className="h-9 w-full" />
              <Skeleton className="h-64 w-full" />
            </div>
          ) : detail.isError ? (
            <ErrorState
              message={(detail.error as Error).message}
              onRetry={() => detail.refetch()}
            />
          ) : detail.data ? (
            <>
              <div className="flex flex-col gap-3 border-b border-[var(--border)] pb-4 sm:flex-row sm:items-start sm:justify-between">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-[18px] font-bold tracking-tight">{detail.data.table.name}</h2>
                    <Badge tone="neutral">{fmtNumber(detail.data.table.rows)} rows</Badge>
                    <Badge tone="teal">{fmtBytes(detail.data.table.size_bytes)}</Badge>
                  </div>
                  <div className="muted mt-1 text-[11.5px]">
                    {detail.data.columns.length} columns · {detail.data.constraints.length} constraints ·{" "}
                    {detail.data.indexes.length} indexes
                  </div>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Link
                    to={`/data?table=${encodeURIComponent(detail.data.table.name)}`}
                    className="btn btn-primary btn-sm"
                  >
                    Browse data <ArrowRight size={13} />
                  </Link>
                  <a
                    href={`/api/data/${encodeURIComponent(detail.data.table.name)}/export`}
                    className="btn btn-secondary btn-sm"
                  >
                    <Download size={13} /> CSV
                  </a>
                </div>
              </div>

              <div className="mt-3">
                <Tabs
                  value={tab}
                  onChange={setTab}
                  tabs={[
                    { id: "columns", label: "Columns", count: detail.data.columns.length },
                    { id: "constraints", label: "Constraints", count: detail.data.constraints.length },
                    { id: "indexes", label: "Indexes", count: detail.data.indexes.length },
                  ]}
                />
              </div>

              <div className="mt-3 rise-in">
                {tab === "columns" ? (
                  <div className="table-wrap max-h-[520px]">
                    <table className="table">
                      <thead>
                        <tr>
                          <th>#</th>
                          <th>Column</th>
                          <th>Type</th>
                          <th>Nullable</th>
                          <th>Default</th>
                        </tr>
                      </thead>
                      <tbody>
                        {detail.data.columns.map((column) => (
                          <tr key={column.name}>
                            <td className="faint tabular">{column.position}</td>
                            <td className="mono font-medium text-[var(--text)]">{column.name}</td>
                            <td className="mono">
                              {column.type}
                              {column.length && column.type.includes("VARCHAR")
                                ? `(${column.length})`
                                : ""}
                              {column.precision
                                ? `(${column.precision}${column.scale !== null ? `,${column.scale}` : ""})`
                                : ""}
                            </td>
                            <td>
                              {column.nullable ? (
                                <span className="faint">null</span>
                              ) : (
                                <Badge tone="warn">required</Badge>
                              )}
                            </td>
                            <td className="mono faint max-w-[220px] truncate" title={column.default ?? ""}>
                              {column.default ?? "—"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : null}

                {tab === "constraints" ? (
                  <div className="space-y-2">
                    {detail.data.constraints.map((constraint) => (
                      <div key={constraint.name} className="panel-soft p-3">
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge
                            tone={
                              constraint.type === "P"
                                ? "accent"
                                : constraint.type === "R"
                                  ? "teal"
                                  : "neutral"
                            }
                          >
                            {CONSTRAINT_LABELS[constraint.type] ?? constraint.type}
                          </Badge>
                          <span className="mono text-[11.5px] font-medium">{constraint.name}</span>
                          <span className="faint ml-auto text-[10px]">{constraint.status}</span>
                        </div>
                        <div className="mt-2 flex flex-wrap items-center gap-1.5">
                          {constraint.columns.map((column) => (
                            <span key={column} className="code-inline">
                              {column}
                            </span>
                          ))}
                        </div>
                        {constraint.condition ? (
                          <div className="mono faint mt-2 truncate text-[10.5px]" title={constraint.condition}>
                            {constraint.condition}
                          </div>
                        ) : null}
                      </div>
                    ))}
                    {!detail.data.constraints.length ? (
                      <EmptyState title="No constraints" icon={<KeyRound size={20} />} />
                    ) : null}
                  </div>
                ) : null}

                {tab === "indexes" ? (
                  <div className="table-wrap">
                    <table className="table">
                      <thead>
                        <tr>
                          <th>Index</th>
                          <th>Type</th>
                          <th>Unique</th>
                          <th>Status</th>
                          <th>Columns</th>
                        </tr>
                      </thead>
                      <tbody>
                        {detail.data.indexes.map((index) => (
                          <tr key={index.name}>
                            <td className="mono font-medium text-[var(--text)]">{index.name}</td>
                            <td className="faint">{index.type}</td>
                            <td>
                              {index.unique ? <Badge tone="teal">unique</Badge> : <span className="faint">no</span>}
                            </td>
                            <td>{index.status}</td>
                            <td>
                              <div className="flex flex-wrap gap-1">
                                {index.columns.map((column) => (
                                  <span key={column} className="code-inline">
                                    {column}
                                  </span>
                                ))}
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    {!detail.data.indexes.length ? (
                      <EmptyState title="No indexes" icon={<Layers size={20} />} />
                    ) : null}
                  </div>
                ) : null}
              </div>
            </>
          ) : null}
        </Card>
      </div>
    </div>
  );
}
