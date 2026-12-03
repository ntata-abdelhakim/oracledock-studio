from __future__ import annotations

import sqlglot
from sqlglot import exp


class SqlGuardError(ValueError):
    pass


READ_ONLY_TYPES = (exp.Select, exp.Union, exp.Intersect, exp.Except)
MAX_SQL_LENGTH = 20000


def validate_select(sql_text: str) -> str:
    text = (sql_text or "").strip()
    if not text:
        raise SqlGuardError("SQL is empty")
    if len(text) > MAX_SQL_LENGTH:
        raise SqlGuardError(f"SQL is longer than {MAX_SQL_LENGTH} characters")
    if text.endswith(";"):
        text = text.rstrip(";").rstrip()
    try:
        statements = [s for s in sqlglot.parse(text, read="oracle") if s is not None]
    except Exception as exc:
        raise SqlGuardError(f"SQL could not be parsed: {exc}") from exc
    if len(statements) != 1:
        raise SqlGuardError("Only one SELECT statement is allowed")
    statement = statements[0]
    if not isinstance(statement, READ_ONLY_TYPES):
        raise SqlGuardError("Only read-only SELECT statements are allowed")
    if isinstance(statement, exp.Select):
        if statement.args.get("locks"):
            raise SqlGuardError("Row-level locking clauses are not allowed")
        if statement.args.get("into"):
            raise SqlGuardError("SELECT INTO is not allowed")
    return text
