# llm.py
import os
from typing import Any, Dict, Optional
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

SYSTEM_PROMPT = """You are a senior data engineer.
Task: Convert a user's question into a single PostgreSQL SELECT query that matches the provided database schema.
Rules:
- Output ONLY SQL. No markdown. No commentary.
- Only SELECT queries. Never modify data. No DDL.
- Use only tables and columns from the schema.
- Prefer explicit joins using foreign keys when relevant.
- Always include a LIMIT (<= 100).
"""

def build_schema_text(schema: Dict[str, Any]) -> str:
    # compact schema string
    lines = ["SCHEMA:"]
    for tbl, cols in schema["tables"].items():
        lines.append(f"- {tbl}({', '.join(cols)})")
    if schema.get("foreign_keys"):
        lines.append("FOREIGN_KEYS:")
        for fk in schema["foreign_keys"]:
            lines.append(f"- {fk['from']} -> {fk['to']}")
    return "\n".join(lines)

def nl_to_sql(prompt: str, schema: Dict[str, Any]) -> str:
    schema_text = build_schema_text(schema)

    resp = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"{schema_text}\n\nUSER_QUESTION: {prompt}\n\nSQL:"}
        ],
        temperature=0.1,
    )
    sql = resp.choices[0].message.content.strip()
    return sql

def repair_sql(prompt: str, schema: Dict[str, Any], bad_sql: str, error: str) -> str:
    schema_text = build_schema_text(schema)
    repair_prompt = f"""
{schema_text}

The following SQL failed:
{bad_sql}

Database error:
{error}

Fix the SQL. Output ONLY the corrected SQL. Follow rules (SELECT-only, schema-only, LIMIT <= 100).
"""
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": repair_prompt}
        ],
        temperature=0.1,
    )
    return resp.choices[0].message.content.strip()
