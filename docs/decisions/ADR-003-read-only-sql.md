# ADR-003: The SQL workbench accepts read-only SELECT statements only

**Status:** accepted · 2026-11-16

## Context

A useful console needs ad-hoc queries, but a query box is also the shortest
path to accidental data loss. Parser mistakes must not be the only barrier.

## Decision

Accept exactly one `SELECT` or set operation, parsed by `sqlglot`. Reject DML,
DDL, PL/SQL, locking clauses and `SELECT INTO`. Cap input length and returned
rows. Execute inside `SET TRANSACTION READ ONLY` using the demo schema account.
Record every statement in query history, including rejected ones. An automated
browser test asserts that `DELETE FROM employees` returns HTTP 400 and is
rejected before Oracle executes it.

## Consequences

- The parser gives clear errors; the database transaction and privileges are
  the real boundary.
- Exploratory analysis works without a mutation path.
- Some legitimate Oracle syntax is unavailable by design.
- If the account were granted write privileges later, the transaction still
  constrains the workbench session.

## Alternatives rejected

- **General query runner with warnings** — a speed bump, not a control.
- **Allow DML behind a checkbox** — contradicts the persistence and recovery
  story and duplicates the audited backup/restore path.
- **Connect as a privileged user** — would make a parser bug catastrophic.
