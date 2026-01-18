# db.py
import os
from typing import Any, Dict, List, Tuple
import psycopg
from dotenv import load_dotenv
load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

SCHEMA_SQL = """
SELECT
  table_schema,
  table_name,
  column_name,
  data_type
FROM information_schema.columns
WHERE table_schema NOT IN ('pg_catalog', 'information_schema')
ORDER BY table_schema, table_name, ordinal_position;
"""

FK_SQL = """
SELECT
  tc.table_schema,
  tc.table_name,
  kcu.column_name,
  ccu.table_schema AS foreign_table_schema,
  ccu.table_name AS foreign_table_name,
  ccu.column_name AS foreign_column_name
FROM information_schema.table_constraints AS tc
JOIN information_schema.key_column_usage AS kcu
  ON tc.constraint_name = kcu.constraint_name
  AND tc.table_schema = kcu.table_schema
JOIN information_schema.constraint_column_usage AS ccu
  ON ccu.constraint_name = tc.constraint_name
  AND ccu.table_schema = tc.table_schema
WHERE tc.constraint_type = 'FOREIGN KEY'
  AND tc.table_schema NOT IN ('pg_catalog', 'information_schema')
ORDER BY tc.table_schema, tc.table_name;
"""

def get_conn():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL not set")
    return psycopg.connect(DATABASE_URL)

def load_schema() -> Dict[str, Any]:
    """
    Returns:
      {
        "tables": { "schema.table": ["col1","col2",...], ... },
        "types": { "schema.table": { "col": "type", ... }, ... },
        "foreign_keys": [
          {"from":"schema.table.col", "to":"schema.table.col"}, ...
        ]
      }
    """
    tables: Dict[str, List[str]] = {}
    types: Dict[str, Dict[str, str]] = {}
    foreign_keys = []

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(SCHEMA_SQL)
            for schema, table, col, dtype in cur.fetchall():
                key = f"{schema}.{table}"
                tables.setdefault(key, []).append(col)
                types.setdefault(key, {})[col] = dtype

            cur.execute(FK_SQL)
            for s, t, c, fs, ft, fc in cur.fetchall():
                foreign_keys.append({
                    "from": f"{s}.{t}.{c}",
                    "to": f"{fs}.{ft}.{fc}"
                })

    return {"tables": tables, "types": types, "foreign_keys": foreign_keys}

def run_query(sql: str, params: Tuple = ()) -> Tuple[List[str], List[Tuple]]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            cols = [d.name for d in cur.description] if cur.description else []
            rows = cur.fetchall() if cur.description else []
            return cols, rows
