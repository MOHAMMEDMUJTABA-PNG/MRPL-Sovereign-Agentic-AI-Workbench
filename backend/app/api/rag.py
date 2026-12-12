"""
rag.py - MRPL Sovereign AI RAG Query API Router

Exposes the RAG pipeline as a FastAPI endpoint:
  POST /api/v1/rag/query  -> grounded answer with citations
  GET  /api/v1/rag/health -> liveness check for Ollama + pgvector
"""

import logging
import urllib.request
import json as _json

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field
from typing import Any, Dict, List, Optional

from app.core.config import settings
from app.rag.vector_store import vector_store_service
from app.services.rag_service import RAGAnswer, rag_service

logger = logging.getLogger(__name__)

router = APIRouter()


# ------------------------------------------------------------------
# Request / Response schemas
# ------------------------------------------------------------------

class QueryRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=2000, description="User question to answer from indexed documents")
    top_k: int = Field(default=5, ge=1, le=20, description="Number of document chunks to retrieve")
    filename_filter: Optional[str] = Field(default=None, description="Restrict search to a specific document filename")
    similarity_threshold: float = Field(default=0.15, ge=0.0, le=1.0, description="Minimum cosine similarity for chunk inclusion")
    temperature: float = Field(default=0.2, ge=0.0, le=1.5, description="LLM sampling temperature")
    think: bool = Field(default=False, description="Enable Qwen3 extended thinking mode")


class SourceCitation(BaseModel):
    filename: str
    page_number: int
    chunk_id: str
    similarity_score: float
    excerpt: str


class QueryResponse(BaseModel):
    question: str
    answer: str
    grounded: bool
    model: str
    sources: List[SourceCitation]
    retrieved_chunks: int
    total_chunks_searched: int


class HealthResponse(BaseModel):
    status: str
    ollama: str
    ollama_model: str
    vector_store: str
    total_indexed_chunks: int


# ------------------------------------------------------------------
# Endpoints
# ------------------------------------------------------------------

@router.post(
    "/query",
    response_model=QueryResponse,
    status_code=status.HTTP_200_OK,
    summary="Ask a question grounded in indexed MRPL documents",
    description=(
        "Embeds the user question locally, retrieves relevant document chunks via pgvector "
        "cosine similarity, and generates a grounded answer using Qwen3 8B through Ollama. "
        "If no relevant context is found, returns an explicit not-found message instead of hallucinating."
    ),
)
async def query_documents(body: QueryRequest) -> QueryResponse:
    try:
        rag_answer: RAGAnswer = rag_service.answer(
            question=body.question,
            top_k=body.top_k,
            filename_filter=body.filename_filter,
            similarity_threshold=body.similarity_threshold,
            temperature=body.temperature,
            think=body.think,
        )
    except Exception as err:
        logger.error(f"RAG pipeline error: {err}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"error": "RAG_PIPELINE_ERROR", "message": str(err)},
        ) from err

    return QueryResponse(
        question=rag_answer.question,
        answer=rag_answer.answer,
        grounded=rag_answer.grounded,
        model=rag_answer.model,
        sources=[
            SourceCitation(
                filename=s["filename"],
                page_number=s["page_number"],
                chunk_id=s["chunk_id"],
                similarity_score=s["similarity_score"],
                excerpt=s["excerpt"],
            )
            for s in rag_answer.sources
        ],
        retrieved_chunks=rag_answer.retrieved_chunks,
        total_chunks_searched=rag_answer.total_chunks_searched,
    )


@router.get(
    "/health",
    response_model=HealthResponse,
    status_code=status.HTTP_200_OK,
    summary="RAG pipeline health check",
    description="Verifies Ollama LLM accessibility and pgvector database connectivity.",
)
async def rag_health() -> HealthResponse:
    # Check pgvector
    pg_ok = vector_store_service.check_connection()
    try:
        chunk_count = vector_store_service.count_chunks() if pg_ok else 0
    except Exception:
        chunk_count = 0

    # Check Ollama
    ollama_status = "unreachable"
    try:
        tags_url = f"{settings.OLLAMA_URL.rstrip('/')}/api/tags"
        req = urllib.request.Request(tags_url, method="GET")
        with urllib.request.urlopen(req, timeout=5) as resp:
            body = _json.loads(resp.read().decode())
            model_names = [m.get("name", "") for m in body.get("models", [])]
            model_present = any(settings.OLLAMA_MODEL in n for n in model_names)
            ollama_status = "online" if model_present else f"online (model '{settings.OLLAMA_MODEL}' not found — pull it first)"
    except Exception as err:
        ollama_status = f"unreachable: {err}"

    return HealthResponse(
        status="ok" if pg_ok else "degraded",
        ollama=ollama_status,
        ollama_model=settings.OLLAMA_MODEL,
        vector_store="connected" if pg_ok else "unreachable",
        total_indexed_chunks=chunk_count,
    )
