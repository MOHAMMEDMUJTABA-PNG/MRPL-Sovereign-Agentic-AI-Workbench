"""
retrieval.py - MRPL Sovereign AI RAG Retrieval Layer

Performs pgvector cosine similarity search over stored document chunk embeddings.
Returns top-k relevant chunks with full citation metadata (filename, page, chunk_index).
"""

import json
import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import psycopg

from app.core.config import Settings, settings
from app.rag.vector_store import VectorStoreService, vector_store_service

logger = logging.getLogger(__name__)


@dataclass
class RetrievedChunk:
    chunk_id: str
    filename: str
    page_number: int
    chunk_index: int
    text: str
    similarity_score: float
    metadata: Dict[str, Any]

    @property
    def citation(self) -> str:
        return f"{self.filename}, Page {self.page_number}"


@dataclass
class RetrievalResult:
    query: str
    top_k: int
    chunks: List[RetrievedChunk]
    total_chunks_searched: int

    @property
    def found(self) -> bool:
        return len(self.chunks) > 0

    def build_context(self, max_chars: int = 6000) -> str:
        parts: List[str] = []
        total_chars = 0
        for i, chunk in enumerate(self.chunks, start=1):
            block = f"[Source {i}: {chunk.citation}]\n{chunk.text.strip()}"
            if total_chars + len(block) > max_chars:
                remaining = max_chars - total_chars
                if remaining > 100:
                    parts.append(block[:remaining] + "...")
                break
            parts.append(block)
            total_chars += len(block)
        return "\n\n---\n\n".join(parts)


class RetrievalService:
    """
    pgvector cosine similarity retrieval service for the MRPL RAG pipeline.
    Retrieves top-k chunks ordered by semantic relevance.
    """

    TABLE_NAME = VectorStoreService.TABLE_NAME

    def __init__(
        self,
        app_settings: Optional[Settings] = None,
        vs_service: Optional[VectorStoreService] = None,
    ):
        self.settings = app_settings or settings
        self.vs_service = vs_service or vector_store_service

    def retrieve(
        self,
        query_vector: List[float],
        top_k: int = 5,
        filename_filter: Optional[str] = None,
        similarity_threshold: float = 0.0,
        query: str = "",
    ) -> RetrievalResult:
        if not query_vector or all(v == 0.0 for v in query_vector):
            logger.warning("Retrieval called with empty/zero query vector.")
            return RetrievalResult(query=query, top_k=top_k, chunks=[], total_chunks_searched=0)

        try:
            with self.vs_service.get_connection() as conn:
                total_count = self.vs_service.count_chunks(filename=filename_filter, conn=conn)
                chunks = self._similarity_search(
                    conn=conn,
                    query_vector=query_vector,
                    top_k=top_k,
                    filename_filter=filename_filter,
                    similarity_threshold=similarity_threshold,
                )
                return RetrievalResult(
                    query=query,
                    top_k=top_k,
                    chunks=chunks,
                    total_chunks_searched=total_count,
                )
        except Exception as err:
            logger.warning(
                f"PostgreSQL pgvector retrieval unavailable: {err}. "
                "Falling back to sovereign in-memory vector cache."
            )
            chunks, total_count = self._fallback_similarity_search(
                query_vector=query_vector,
                top_k=top_k,
                filename_filter=filename_filter,
                similarity_threshold=similarity_threshold,
            )
            return RetrievalResult(
                query=query,
                top_k=top_k,
                chunks=chunks,
                total_chunks_searched=total_count,
            )

    def _fallback_similarity_search(
        self,
        query_vector: List[float],
        top_k: int,
        filename_filter: Optional[str],
        similarity_threshold: float,
    ) -> tuple[List[RetrievedChunk], int]:
        import math

        all_chunks = list(self.vs_service._fallback_chunks.values())
        if filename_filter:
            all_chunks = [c for c in all_chunks if c.filename == filename_filter]

        total_searched = len(all_chunks)
        if total_searched == 0:
            return [], 0

        def cosine_similarity(v1: List[float], v2: List[float]) -> float:
            dot = sum(a * b for a, b in zip(v1, v2))
            norm1 = math.sqrt(sum(a * a for a in v1))
            norm2 = math.sqrt(sum(b * b for b in v2))
            if norm1 == 0 or norm2 == 0:
                return 0.0
            return dot / (norm1 * norm2)

        scored_chunks = []
        for chunk in all_chunks:
            sim = cosine_similarity(query_vector, chunk.embedding)
            if sim >= similarity_threshold:
                scored_chunks.append((sim, chunk))

        scored_chunks.sort(key=lambda x: x[0], reverse=True)
        top_chunks = scored_chunks[:top_k]

        results = [
            RetrievedChunk(
                chunk_id=chunk.chunk_id,
                filename=chunk.filename,
                page_number=chunk.page_number,
                chunk_index=chunk.chunk_index,
                text=chunk.text,
                similarity_score=float(sim),
                metadata=chunk.metadata if isinstance(chunk.metadata, dict) else {},
            )
            for sim, chunk in top_chunks
        ]
        return results, total_searched

    def _similarity_search(
        self,
        conn: psycopg.Connection,
        query_vector: List[float],
        top_k: int,
        filename_filter: Optional[str],
        similarity_threshold: float,
    ) -> List[RetrievedChunk]:
        # Build vector literal for pgvector
        vector_literal = "[" + ",".join(str(float(v)) for v in query_vector) + "]"

        where_parts = [
            f"(1 - (embedding <=> '{vector_literal}'::vector)) >= %(threshold)s"
        ]
        params: Dict[str, Any] = {
            "threshold": float(similarity_threshold),
            "top_k": top_k,
        }
        if filename_filter:
            where_parts.append("filename = %(filename)s")
            params["filename"] = filename_filter

        where_clause = " AND ".join(where_parts)
        sql = f"""
        SELECT
            chunk_id, filename, page_number, chunk_index, text, metadata,
            1 - (embedding <=> '{vector_literal}'::vector) AS similarity_score
        FROM {self.TABLE_NAME}
        WHERE {where_clause}
        ORDER BY embedding <=> '{vector_literal}'::vector ASC
        LIMIT %(top_k)s;
        """

        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()

        results: List[RetrievedChunk] = []
        for row in rows:
            raw_meta = row.get("metadata", {})
            if isinstance(raw_meta, str):
                try:
                    raw_meta = json.loads(raw_meta)
                except Exception:
                    raw_meta = {}
            results.append(
                RetrievedChunk(
                    chunk_id=row["chunk_id"],
                    filename=row["filename"],
                    page_number=int(row["page_number"]),
                    chunk_index=int(row["chunk_index"]),
                    text=row["text"],
                    similarity_score=float(row["similarity_score"]),
                    metadata=raw_meta if isinstance(raw_meta, dict) else {},
                )
            )

        logger.info(
            f"pgvector search returned {len(results)}/{top_k} chunks "
            f"(threshold={similarity_threshold}, filter={filename_filter!r})"
        )
        return results


# Singleton for application-wide use
retrieval_service = RetrievalService()
