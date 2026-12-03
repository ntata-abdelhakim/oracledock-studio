import { FileQuestion } from "lucide-react";
import type { DataColumn } from "../lib/types";
import { valuePreview } from "../lib/format";
import { EmptyState, SortIcon } from "./ui";

export function ResultGrid({
  columns,
  rows,
  orderBy,
  orderDir = "asc",
  onSort,
  emptyLabel = "No rows returned",
}: {
  columns: DataColumn[];
  rows: Record<string, unknown>[];
  orderBy?: string;
  orderDir?: "asc" | "desc";
  onSort?: (column: string) => void;
  emptyLabel?: string;
}) {
  if (!rows.length) {
    return (
      <EmptyState
        icon={<FileQuestion size={22} />}
        title={emptyLabel}
        description="The statement completed successfully but produced no rows."
      />
    );
  }

  return (
    <div className="table-wrap max-h-[520px]">
      <table className="table">
        <thead>
          <tr>
            {columns.map((column) => {
              const active = orderBy?.toUpperCase() === column.name.toUpperCase();
              return (
                <th key={column.name}>
                  {onSort ? (
                    <button
                      type="button"
                      className="flex items-center gap-1.5 text-left uppercase tracking-[0.08em] hover:text-[var(--text)]"
                      onClick={() => onSort(column.name)}
                    >
                      {column.name}
                      <SortIcon active={active} dir={orderDir} />
                    </button>
                  ) : (
                    column.name
                  )}
                  <span className="faint ml-1.5 font-normal normal-case tracking-normal">
                    {column.type}
                  </span>
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index}>
              {columns.map((column) => {
                const value = row[column.name];
                const numeric = /number|float|integer|decimal/.test(column.type);
                return (
                  <td
                    key={column.name}
                    className={numeric ? "mono tabular text-right" : "mono"}
                    title={value === null || value === undefined ? "NULL" : valuePreview(value)}
                  >
                    {value === null || value === undefined ? (
                      <span className="faint italic">NULL</span>
                    ) : (
                      <div className="max-w-[360px] truncate">{valuePreview(value)}</div>
                    )}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
