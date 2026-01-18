# safety.py
from __future__ import annotations

from typing import Any, Dict, Set, Tuple
import re

import sqlglot
from sqlglot import exp


class SafetyError(Exception):
    pass


WRITE_KEYWORDS = ["truncate", "drop", "alter", "create", "insert", "update", "delete"]


def _normalize_ident(name: str) -> str:
    return name.strip().strip('"').lower()


def validate_select_only(sql: str) -> exp.Expression:
    # Disallow multiple statements. Allow a single trailing ';'
    s = sql.strip()
    if ";" in s.rstrip(";"):
        raise SafetyError("Multiple statements are not allowed.")

    # Keyword backstop (catches edge cases across sqlglot versions)
    s_lower = s.lower()
    for kw in WRITE_KEYWORDS:
        if re.search(rf"\b{kw}\b", s_lower):
            raise SafetyError("Write/DDL keywords are not allowed.")

    # Parse SQL
    try:
        parsed = sqlglot.parse_one(sql, read="postgres")
    except Exception as e:
        raise SafetyError(f"SQL parse error: {e}")

    # Must contain a SELECT
    if not isinstance(parsed, exp.Select) and not parsed.find(exp.Select):
        raise SafetyError("Only SELECT queries are allowed.")

    # AST-based blocking for write ops (version-proof)
    blocked = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Alter, exp.Create)
    if hasattr(exp, "Truncate"):
        blocked = blocked + (exp.Truncate,)

    for b in blocked:
        if parsed.find(b):
            raise SafetyError("Write/DDL statements are not allowed.")

    return parsed


def enforce_limit(sql: str, default_limit: int = 100) -> str:
    # If LIMIT exists, keep it. Otherwise add LIMIT default_limit.
    if re.search(r"\blimit\b", sql, flags=re.IGNORECASE):
        # Ensure it ends with ';' for consistent output (optional)
        return sql.strip().rstrip(";") + ";"
    return sql.strip().rstrip(";") + f" LIMIT {default_limit};"


def extract_tables_and_columns(parsed: exp.Expression) -> Tuple[Set[str], Set[Tuple[str, str]]]:
    """
    Returns:
      tables: set of normalized table identifiers:
              - "schema.table" if schema present, else "table"
      columns: set of (table_or_alias, column) references (best-effort)
    """
    tables: Set[str] = set()
    cols: Set[Tuple[str, str]] = set()

    # Tables: use structured fields so aliases don't get included
    for t in parsed.find_all(exp.Table):
        table_name = (t.this.name if t.this else "")
        schema_name = (t.db if t.db else "")  # schema in postgres terms

        table_name_n = _normalize_ident(table_name)
        schema_name_n = _normalize_ident(schema_name) if schema_name else ""

        if not table_name_n:
            continue

        if schema_name_n:
            tables.add(f"{schema_name_n}.{table_name_n}")
        else:
            tables.add(table_name_n)

    # Columns: (table/alias, column)
    for c in parsed.find_all(exp.Column):
        col = _normalize_ident(c.name or "")
        tbl = _normalize_ident(c.table or "")
        if col:
            cols.add((tbl, col))

    return tables, cols


def allowlist_check(parsed: exp.Expression, schema: Dict[str, Any]) -> None:
    """
    Enforces:
    - table allowlist (strict)
    - column allowlist (best-effort; skips ambiguous alias cases)
    """
    # Schema keys look like "public.customers"
    allowed_tables = {_normalize_ident(k) for k in schema.get("tables", {}).keys()}

    # Column allowlist fully qualified by schema.table
    allowed_cols = {
        (_normalize_ident(tbl), _normalize_ident(col))
        for tbl, cols in schema.get("tables", {}).items()
        for col in cols
    }

    tables_used, cols_used = extract_tables_and_columns(parsed)

    # --- Table allowlist (strict) ---
    for t in tables_used:
        if "." in t:
            if t not in allowed_tables:
                raise SafetyError(f"Table not allowed or not found: {t}")
        else:
            # unqualified table name; accept if it matches any schema.table suffix
            if not any(at.endswith(f".{t}") for at in allowed_tables):
                raise SafetyError(f"Table not allowed or not found: {t}")

    # --- Column allowlist (best-effort) ---
    # If model uses explicit table name (not alias), validate.
    # If it uses alias (like "c.name"), we can't reliably map alias->table
    # without building a full alias map. We skip those to avoid false blocks.
    for table_ref, col in cols_used:
        if not table_ref:
            continue  # bare column, hard to validate safely
        # If table_ref matches an actual table suffix, validate columns
        candidates = [at for at in allowed_tables if at.endswith(f".{table_ref}")]
        if candidates:
            if not any((cand, col) in allowed_cols for cand in candidates):
                raise SafetyError(f"Column not found: {table_ref}.{col}")
        # else: likely an alias, skip validation in MVP


def sanitize_and_validate(sql: str, schema: Dict[str, Any]) -> str:
    parsed = validate_select_only(sql)
    allowlist_check(parsed, schema)
    safe_sql = enforce_limit(sql)
    # Re-parse after LIMIT to ensure still valid
    validate_select_only(safe_sql)
    return safe_sql
