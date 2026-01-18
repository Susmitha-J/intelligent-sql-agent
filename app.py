# app.py
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Any, Dict, List, Optional
import time

from db import load_schema, run_query
from llm import nl_to_sql, repair_sql
from safety import sanitize_and_validate, SafetyError

from dotenv import load_dotenv
load_dotenv()

app = FastAPI(title="Intelligent NL→SQL Agent")

# Cache schema in memory for MVP
SCHEMA_CACHE: Optional[Dict[str, Any]] = None
SCHEMA_LOADED_AT: float = 0.0
SCHEMA_TTL_SECONDS = 300

class QueryRequest(BaseModel):
    question: str

class QueryResponse(BaseModel):
    sql: str
    columns: List[str]
    rows: List[List[Any]]
    repaired: bool
    latency_ms: int

def get_schema() -> Dict[str, Any]:
    global SCHEMA_CACHE, SCHEMA_LOADED_AT
    now = time.time()
    if SCHEMA_CACHE is None or (now - SCHEMA_LOADED_AT) > SCHEMA_TTL_SECONDS:
        SCHEMA_CACHE = load_schema()
        SCHEMA_LOADED_AT = now
    return SCHEMA_CACHE

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/schema")
def schema():
    return get_schema()

@app.post("/generate")
def generate(req: QueryRequest):
    schema = get_schema()
    raw_sql = nl_to_sql(req.question, schema)
    return {"sql": raw_sql}

@app.post("/query", response_model=QueryResponse)
def query(req: QueryRequest):
    start = time.time()
    schema = get_schema()

    # 1) Generate SQL
    raw_sql = nl_to_sql(req.question, schema)

    # 2) Validate + sanitize
    try:
        safe_sql = sanitize_and_validate(raw_sql, schema)
    except SafetyError as e:
        raise HTTPException(status_code=400, detail=f"Safety validation failed: {e}")

    # 3) Execute, auto-repair once
    repaired = False
    try:
        cols, rows = run_query(safe_sql)
    except Exception as e:
        # Attempt repair
        repaired = True
        try:
            fixed = repair_sql(req.question, schema, safe_sql, str(e))
            fixed_safe = sanitize_and_validate(fixed, schema)
            cols, rows = run_query(fixed_safe)
            safe_sql = fixed_safe
        except SafetyError as se:
            raise HTTPException(status_code=400, detail=f"Repair failed safety validation: {se}")
        except Exception as e2:
            raise HTTPException(status_code=400, detail=f"Query failed after repair: {e2}")

    latency_ms = int((time.time() - start) * 1000)
    return QueryResponse(
        sql=safe_sql,
        columns=cols,
        rows=[list(r) for r in rows[:100]],
        repaired=repaired,
        latency_ms=latency_ms
    )
