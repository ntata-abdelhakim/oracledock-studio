from __future__ import annotations

import csv
import io
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app import catalog, sql_service, store
from app.sql_guard import SqlGuardError


router = APIRouter()


class SqlRequest(BaseModel):
    sql: str = Field(min_length=1, max_length=20000)
    max_rows: int = Field(200, ge=1, le=1000)


@router.get("/schema/tables")
def schema_tables() -> dict:
    try:
        return {"tables": catalog.list_tables()}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)[:500])


@router.get("/schema/tables/{table}")
def schema_table(table: str) -> dict:
    try:
        return catalog.table_detail(table)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)[:500])


@router.get("/data/{table}")
def data_rows(
    table: str,
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=5, le=200),
    order_by: str | None = Query(None),
    order_dir: Literal["asc", "desc"] = Query("asc"),
) -> dict:
    try:
        return catalog.data_page(table, page, page_size, order_by, order_dir)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)[:500])


@router.get("/data/{table}/export")
def data_export(table: str) -> StreamingResponse:
    try:
        catalog.resolve_table(table)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)[:500])
    filename = f"{table.lower()}_export.csv"
    return StreamingResponse(
        catalog.export_rows(table),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/sql")
def run_sql(payload: SqlRequest) -> dict:
    try:
        return sql_service.run_select(payload.sql, payload.max_rows)
    except SqlGuardError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except sql_service.SqlExecutionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)[:500])


@router.get("/sql/history")
def sql_history(limit: int = Query(30, ge=1, le=200)) -> dict:
    return {"queries": store.list_queries(limit)}
