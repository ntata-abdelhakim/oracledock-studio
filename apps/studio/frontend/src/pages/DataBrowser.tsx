import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  ChevronLeft,
  ChevronRight,
  Database,
  Download,
  RefreshCw,
  Table2,
} from "lucide-react";
import { api } from "../lib/api";
import { fmtNumber } from "../lib/format";
import { Card, EmptyState, ErrorState, PageHeader, Skeleton } from "../components/ui";
import { ResultGrid } from "../components/ResultGrid";

export function DataBrowser() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [selected, setSelected] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [orderBy, setOrderBy] = useState<string | undefined>(undefined);
  const [orderDir, setOrderDir] = useState<"asc" | "desc">("asc");

  const tables = useQuery({ queryKey: ["schema-tables"], queryFn: api.schemaTables, staleTime: 30000 });
  const list = tables.data?.tables ?? [];

  useEffect(() => {
    const fromUrl = searchParams.get("table")?.toUpperCase();
    if (fromUrl) setSelected(fromUrl);
  }, [searchParams]);

  useEffect(() => {
    if (!selected && list.length) setSelected(list[0].name);
  }, [list, selected]);

  const data = useQuery({
    queryKey: ["data", selected, page, pageSize, orderBy, orderDir],
    queryFn: () =>
      api.data(selected, { page, pageSize, orderBy, orderDir }),
    enabled: Boolean(selected),
    placeholderData: (previous) => previous,
  });

  const choose = (name: string) => {
    setSelected(name);
    setPage(1);
    setOrderBy(undefined);
    setOrderDir("asc");
    setSearchParams({ table: name });
  };

  const sort = (column: string) => {
    if (orderBy?.toUpperCase() === column.toUpperCase()) {
      setOrderDir((current) => (current === "asc" ? "desc" : "asc"));
    } else {
      setOrderBy(column);
      setOrderDir("asc");
    }
    setPage(1);
  };

  const totalPages = data.data?.pages ?? 1;

  return (
    <div>
      <PageHeader
        eyebrow="Explore"
        title="Data browser"
        description="Paginated, sortable views over the demo schema. Exports are generated server-side as CSV."
        actions={
          <>
            <select
              className="select w-auto min-w-[190px]"
              value={selected}
              onChange={(event) => choose(event.target.value)}
            >
              {list.map((table) => (
                <option key={table.name} value={table.name}>
                  {table.name}
                </option>
              ))}
            </select>
            <a
              className="btn btn-secondary btn-sm"
              href={selected ? `/api/data/${encodeURIComponent(selected)}/export` : "#"}
            >
              <Download size={13} /> Export CSV
            </a>
          </>
        }
      />

      <Card className="p-4 sm:p-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="card-title flex items-center gap-2">
              <Table2 size={15} className="text-[var(--muted)]" />
              {selected || "Select a table"}
            </div>
            <div className="muted mt-0.5 text-[11px]">
              {data.data ? (
                <>
                  {fmtNumber(data.data.total)} rows · page {data.data.page} of{" "}
                  {fmtNumber(data.data.pages)} · ordered by{" "}
                  <span className="mono">{data.data.order_by}</span> {data.data.order_dir}
                </>
              ) : (
                "Loading table..."
              )}
            </div>
          </div>
          <div className="flex items-center gap-2">
            <select
              className="select w-auto"
              value={pageSize}
              onChange={(event) => {
                setPageSize(Number(event.target.value));
                setPage(1);
              }}
            >
              {[10, 25, 50, 100].map((size) => (
                <option key={size} value={size}>
                  {size} / page
                </option>
              ))}
            </select>
            <button
              type="button"
              className="btn btn-ghost btn-icon"
              onClick={() => data.refetch()}
              aria-label="Refresh rows"
            >
              <RefreshCw size={14} className={data.isFetching ? "animate-spin" : ""} />
            </button>
          </div>
        </div>

        {data.isLoading ? (
          <div className="space-y-2">
            <Skeleton className="h-9" />
            {[0, 1, 2, 3, 4, 5].map((item) => (
              <Skeleton key={item} className="h-8" />
            ))}
          </div>
        ) : data.isError ? (
          <ErrorState
            message={(data.error as Error).message}
            onRetry={() => data.refetch()}
          />
        ) : data.data && data.data.rows.length ? (
          <ResultGrid
            columns={data.data.columns}
            rows={data.data.rows}
            orderBy={data.data.order_by}
            orderDir={data.data.order_dir}
            onSort={sort}
          />
        ) : data.data ? (
          <EmptyState
            icon={<Database size={22} />}
            title="This table is empty"
            description="The table exists but contains no rows."
          />
        ) : (
          <EmptyState title="Choose a table" description="Select a table above to browse its rows." />
        )}

        <div className="mt-3 flex items-center justify-between gap-2">
          <div className="faint text-[10.5px]">
            Read-only view · {selected ? `${selected} table` : "no table selected"}
          </div>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={page <= 1}
              onClick={() => setPage((current) => Math.max(current - 1, 1))}
            >
              <ChevronLeft size={13} /> Prev
            </button>
            <span className="muted min-w-[70px] text-center text-[11px] tabular">
              {page} / {totalPages}
            </span>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={page >= totalPages}
              onClick={() => setPage((current) => Math.min(current + 1, totalPages))}
            >
              Next <ChevronRight size={13} />
            </button>
          </div>
        </div>
      </Card>
    </div>
  );
}
