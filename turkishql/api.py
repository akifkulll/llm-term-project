"""Optional REST API over the same pipeline (the Streamlit app does not need it).

    uvicorn turkishql.api:app --port 8000      ->  docs at http://localhost:8000/docs
"""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .catalog import TABLES
from .db import ensure_database
from .pipeline import METHODS, Pipeline

app = FastAPI(title="TurkishQL API", version="1.0.0",
              description="Türkçe doğal dil sorularını doğrulanmış SQLite sorgularına çevirir.")
_pipeline: Pipeline | None = None


def pipeline() -> Pipeline:
    global _pipeline
    if _pipeline is None:
        ensure_database()
        _pipeline = Pipeline()
    return _pipeline


class QueryRequest(BaseModel):
    question: str = Field(..., min_length=2, examples=["Geçen ay en çok satan 5 ürün hangileri?"])
    method: str = Field("turkishql", description=f"One of: {', '.join(METHODS)}")
    summarize: bool = False


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/methods")
def methods() -> dict:
    return METHODS


@app.get("/schema")
def schema() -> list[dict]:
    return [{"table": t.name, "description": t.description,
             "columns": [{"name": c.name, "type": c.type, "description": c.description, "fk": c.fk}
                         for c in t.columns]} for t in TABLES]


@app.post("/query")
def query(req: QueryRequest) -> dict:
    if req.method not in METHODS:
        raise HTTPException(400, f"Unknown method. Choose from: {', '.join(METHODS)}")
    res = pipeline().run(req.question, method=req.method, summarize=req.summarize)
    d = res.to_dict()
    d.pop("prompt", None)
    return d
