from __future__ import annotations

import csv
import io
import time
from typing import Any, Iterator

import oracledb

from app.db import cell, columns, connection, fetch_all, rows_as_dicts


_TABLE_CACHE: dict[str, Any] = {"ts": 0.0, "tables": []}
_TABLE_TTL = 20.0
TABLE_ORDER = None


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def list_tables(force: bool = False) -> list[dict[str, Any]]:
    now = time.monotonic()
    if not force and _TABLE_CACHE["tables"] and now - _TABLE_CACHE["ts"] < _TABLE_TTL:
        return _TABLE_CACHE["tables"]

    with connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT table_name FROM user_tables ORDER BY table_name")
            names = [str(row[0]) for row in cur.fetchall()]

            fallback_counts: dict[str, int | None] = {}
            cur.execute("SELECT table_name, num_rows FROM user_tables")
            for name, num_rows in cur.fetchall():
                fallback_counts[str(name)] = int(num_rows) if num_rows is not None else None

            counts: dict[str, int | None] = dict(fallback_counts)
            if names:
                try:
                    union = " UNION ALL ".join(
                        f'SELECT {index} AS idx, COUNT(*) AS cnt FROM {_quote(name)}'
                        for index, name in enumerate(names)
                    )
                    cur.execute(f"SELECT idx, cnt FROM ({union})")
                    for index, count in cur.fetchall():
                        counts[names[int(index)]] = int(count)
                except oracledb.Error:
                    pass

            column_counts: dict[str, int] = {}
            cur.execute("SELECT table_name, COUNT(*) FROM user_tab_columns GROUP BY table_name")
            for name, count in cur.fetchall():
                column_counts[str(name)] = int(count)

            sizes: dict[str, int] = {}
            try:
                cur.execute(
                    "SELECT segment_name, SUM(bytes) FROM user_segments "
                    "WHERE segment_type = 'TABLE' GROUP BY segment_name"
                )
                for name, size in cur.fetchall():
                    sizes[str(name)] = int(size or 0)
            except oracledb.Error:
                pass

    tables = [
        {
            "name": name,
            "rows": counts.get(name),
            "columns": column_counts.get(name, 0),
            "size_bytes": sizes.get(name, 0),
        }
        for name in names
    ]
    _TABLE_CACHE["ts"] = now
    _TABLE_CACHE["tables"] = tables
    return tables


def resolve_table(name: str) -> dict[str, Any]:
    wanted = (name or "").strip().upper()
    for table in list_tables():
        if table["name"] == wanted:
            return table
    raise KeyError(f"Table {name!r} does not exist in {settings_schema()}")


def settings_schema() -> str:
    from app.config import settings

    return settings.schema


def table_columns(name: str) -> list[dict[str, Any]]:
    resolve_table(name)
    with connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT column_name, data_type, data_length, data_precision, data_scale, "
                "nullable, data_default, column_id "
                "FROM user_tab_columns WHERE table_name = :tbl ORDER BY column_id",
                {"tbl": name.upper()},
            )
            return [
                {
                    "name": str(row[0]),
                    "type": str(row[1]),
                    "length": int(row[2]) if row[2] is not None else None,
                    "precision": int(row[3]) if row[3] is not None else None,
                    "scale": int(row[4]) if row[4] is not None else None,
                    "nullable": str(row[5]) == "Y",
                    "default": (str(row[6]).strip() if row[6] is not None else None),
                    "position": int(row[7]),
                }
                for row in cur.fetchall()
            ]


def table_detail(name: str) -> dict[str, Any]:
    table = resolve_table(name)
    columns_list = table_columns(name)

    with connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT c.constraint_name, c.constraint_type, c.status, c.search_condition, "
                "c.r_constraint_name, cc.column_name, cc.position "
                "FROM user_constraints c "
                "LEFT JOIN user_cons_columns cc "
                "  ON cc.owner = c.owner AND cc.constraint_name = c.constraint_name "
                "WHERE c.table_name = :tbl "
                "ORDER BY c.constraint_type, c.constraint_name, cc.position",
                {"tbl": name.upper()},
            )
            constraints: dict[str, dict[str, Any]] = {}
            for row in cur.fetchall():
                key = str(row[0])
                item = constraints.setdefault(
                    key,
                    {
                        "name": key,
                        "type": str(row[1]),
                        "status": str(row[2]),
                        "condition": (str(row[3]) if row[3] is not None else None),
                        "referenced_constraint": (
                            str(row[4]) if row[4] is not None else None
                        ),
                        "columns": [],
                    },
                )
                if row[5] is not None:
                    item["columns"].append(str(row[5]))

            cur.execute(
                "SELECT i.index_name, i.uniqueness, i.status, i.index_type, "
                "ic.column_name, ic.column_position "
                "FROM user_indexes i "
                "JOIN user_ind_columns ic "
                "  ON ic.index_name = i.index_name AND ic.table_name = i.table_name "
                "WHERE i.table_name = :tbl "
                "ORDER BY i.index_name, ic.column_position",
                {"tbl": name.upper()},
            )
            indexes: dict[str, dict[str, Any]] = {}
            for row in cur.fetchall():
                key = str(row[0])
                item = indexes.setdefault(
                    key,
                    {
                        "name": key,
                        "unique": str(row[1]) == "UNIQUE",
                        "status": str(row[2]),
                        "type": str(row[3]),
                        "columns": [],
                    },
                )
                item["columns"].append(str(row[4]))

    return {
        "table": table,
        "columns": columns_list,
        "constraints": list(constraints.values()),
        "indexes": list(indexes.values()),
    }


def data_page(
    name: str,
    page: int = 1,
    page_size: int = 25,
    order_by: str | None = None,
    order_dir: str = "asc",
) -> dict[str, Any]:
    resolve_table(name)
    column_names = [column["name"] for column in table_columns(name)]
    order_column = (order_by or column_names[0]).upper()
    if order_column not in column_names:
        order_column = column_names[0]
    direction = "DESC" if str(order_dir).lower() == "desc" else "ASC"
    offset = max(page - 1, 0) * page_size

    with connection() as conn:
        with conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) FROM {_quote(name.upper())}")
            total = int(cur.fetchone()[0])
            cur.execute(
                f"SELECT * FROM {_quote(name.upper())} "
                f"ORDER BY {_quote(order_column)} {direction} "
                "OFFSET :off ROWS FETCH NEXT :lim ROWS ONLY",
                {"off": offset, "lim": page_size},
            )
            rows = rows_as_dicts(cur, cur.fetchall())
            meta = columns(cur.description or [])

    pages = max((total + page_size - 1) // page_size, 1)
    return {
        "table": name.upper(),
        "columns": meta,
        "rows": rows,
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": pages,
        "order_by": order_column,
        "order_dir": direction.lower(),
    }


def export_rows(name: str, max_rows: int = 10000) -> Iterator[str]:
    resolve_table(name)
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")

    def safe(value: Any) -> str:
        text = "" if value is None else str(value)
        if text.startswith(("=", "+", "-", "@")):
            return "'" + text
        return text

    with connection() as conn:
        with conn.cursor() as cur:
            cur.arraysize = 500
            cur.execute(
                f"SELECT * FROM {_quote(name.upper())} FETCH FIRST {int(max_rows)} ROWS ONLY"
            )
            header = [str(col[0]) for col in cur.description]
            writer.writerow(header)
            yield buffer.getvalue()
            buffer.seek(0)
            buffer.truncate(0)
            while True:
                chunk = cur.fetchmany(500)
                if not chunk:
                    break
                for row in chunk:
                    writer.writerow([safe(cell(value)) for value in row])
                yield buffer.getvalue()
                buffer.seek(0)
                buffer.truncate(0)
