"""
hybrid.py - BM25 + pgvector Hybrid Retrieval with Reciprocal Rank Fusion (RRF)

Combines two complementary retrieval signals:
  1. Dense semantic vector search (pgvector cosine similarity via RetrievalService).
  2. Sparse BM25 keyword search (exact industrial terms via BM25Index).

Fusion strategy: Reciprocal Rank Fusion (RRF)
  - RRF score = sum(1 / (k + rank_i)) for each list i
  - Industry standard, parameter-free, robust to score scale differences.
  - Configurable alpha weight to favor semantic vs. keyword signal.

Configuration (all settable in .env or via constructor):
  HYBRID_ALPHA        float [0.0-1.0]  weight for semantic scores  (default 0.7)
                      0.0 = pure BM25, 1.0 = pure vector, 0.5 = equal weight
  HYBRID_BM25_TOP_K   int              BM25 candidate pool size     (default 20)
  HYBRID_ENABLED      bool             enable hybrid retrieval      (default True)
  RRF_K               int              RRF smoothing constant       (default 60)

Public interface:
  HybridRetrievalService.retrieve(...)  same signature as RetrievalService.retrieve()
"""

import logging
import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple

from app.rag.bm25 import BM25Candidate, BM25Index, bm25_index
from app.rag.retrieval import RetrievalResult, RetrievalService, RetrievedChunk, retrieval_service
from app.rag.vector_store import VectorStoreService, vector_store_service
from app.core.config import settings

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Configuration defaults (can be overridden via .env)
# ---------------------------------------------------------------------------

DEFAULT_HYBRID_ALPHA = 0.7       # semantic weight (1.0 = pure vector, 0.0 = pure BM25)
DEFAULT_RRF_K = 60               # RRF constant (higher = less penalty for lower ranks)
DEFAULT_BM25_CANDIDATE_POOL = 20  # how many BM25 candidates to fetch before fusion


# ---------------------------------------------------------------------------
# RRF Fusion
# ---------------------------------------------------------------------------

def reciprocal_rank_fusion(
    vector_chunk_ids: List[str],
    bm25_chunk_ids: List[str],
    alpha: float = DEFAULT_HYBRID_ALPHA,
    rrf_k: int = DEFAULT_RRF_K,
) -> Dict[str, float]:
    """
    Compute Reciprocal Rank Fusion scores for combined vector + BM25 ranked lists.

    Args:
        vector_chunk_ids: chunk_ids ordered by descending vector similarity (rank 0 = best).
        bm25_chunk_ids:   chunk_ids ordered by descending BM25 score (rank 0 = best).
        alpha:            semantic weight [0.0, 1.0]. BM25 weight = (1 - alpha).
        rrf_k:            RRF smoothing constant (typically 60).

    Returns:
        Dict mapping chunk_id -> fused RRF score (higher = more relevant).
    """
    scores: Dict[str, float] = {}

    # Semantic contribution
    for rank, cid in enumerate(vector_chunk_ids):
        scores[cid] = scores.get(cid, 0.0) + alpha * (1.0 / (rrf_k + rank + 1))

    # BM25 contribution
    bm25_weight = 1.0 - alpha
    for rank, cid in enumerate(bm25_chunk_ids):
        scores[cid] = scores.get(cid, 0.0) + bm25_weight * (1.0 / (rrf_k + rank + 1))

    return scores


# ---------------------------------------------------------------------------
# Hybrid Retrieval Service
# ---------------------------------------------------------------------------

class HybridRetrievalService:
    """
    Hybrid (BM25 + pgvector) retrieval service for the MRPL Sovereign AI RAG pipeline.

    Provides the same public interface as RetrievalService.retrieve() so it can be
    used as a drop-in replacement in RAGService, graph.py, and streaming.py.

    When hybrid_enabled=False, delegates directly to the existing RetrievalService
    (pure vector search), ensuring full backwards compatibility.
    """

    def __init__(
        self,
        retrieval_svc: Optional[RetrievalService] = None,
        bm25_idx: Optional[BM25Index] = None,
        vs_service: Optional[VectorStoreService] = None,
        hybrid_enabled: bool = True,
        alpha: float = DEFAULT_HYBRID_ALPHA,
        rrf_k: int = DEFAULT_RRF_K,
        bm25_candidate_pool: int = DEFAULT_BM25_CANDIDATE_POOL,
    ):
        self.retrieval_svc = retrieval_svc or retrieval_service
        self.bm25_idx = bm25_idx or bm25_index
        self.vs_service = vs_service or vector_store_service
        self.hybrid_enabled = hybrid_enabled
        self.alpha = alpha
        self.rrf_k = rrf_k
        self.bm25_candidate_pool = bm25_candidate_pool

    def retrieve(
        self,
        query_vector: List[float],
        top_k: int = 5,
        filename_filter: Optional[str] = None,
        similarity_threshold: float = 0.0,
        query: str = "",
    ) -> RetrievalResult:
        """
        Execute hybrid BM25 + pgvector retrieval with RRF fusion.

        Falls back to pure vector search when:
          - hybrid_enabled=False
          - BM25 index is not yet built (no documents ingested yet)
          - BM25 produces zero non-zero candidates for the query

        Args:
            query_vector:        Dense 384-dim query embedding.
            top_k:               Number of final results to return.
            filename_filter:     Restrict to a specific document filename.
            similarity_threshold: Minimum cosine similarity for vector candidates.
            query:               Raw query string for BM25 keyword matching.

        Returns:
            RetrievalResult with fused-ranked chunks and full citation metadata.
        """
        if not self.hybrid_enabled or not self.bm25_idx.is_built or not query.strip():
            logger.debug(
                "HybridRetrievalService: using pure vector search "
                f"(hybrid_enabled={self.hybrid_enabled}, bm25_built={self.bm25_idx.is_built})"
            )
            return self.retrieval_svc.retrieve(
                query_vector=query_vector,
                top_k=top_k,
                filename_filter=filename_filter,
                similarity_threshold=similarity_threshold,
                query=query,
            )

        # --- Step 1: Dense vector retrieval (fetch larger pool for RRF) ---
        vector_pool_k = max(top_k * 3, self.bm25_candidate_pool)
        vector_result = self.retrieval_svc.retrieve(
            query_vector=query_vector,
            top_k=vector_pool_k,
            filename_filter=filename_filter,
            similarity_threshold=similarity_threshold,
            query=query,
        )
        total_chunks_searched = vector_result.total_chunks_searched

        # Build lookup for vector chunks
        vector_chunks_by_id: Dict[str, RetrievedChunk] = {
            c.chunk_id: c for c in vector_result.chunks
        }
        vector_ordered_ids: List[str] = [c.chunk_id for c in vector_result.chunks]

        # --- Step 2: BM25 keyword retrieval ---
        bm25_candidates = self.bm25_idx.search(
            query=query,
            top_k=self.bm25_candidate_pool,
            filename_filter=filename_filter,
        )
        bm25_chunks_by_id: Dict[str, BM25Candidate] = {
            c.chunk_id: c for c in bm25_candidates
        }
        bm25_ordered_ids: List[str] = [c.chunk_id for c in bm25_candidates]

        if not bm25_ordered_ids:
            # No BM25 signal — fall through to vector-only
            logger.debug("HybridRetrievalService: BM25 returned 0 candidates; using vector-only results.")
            return RetrievalResult(
                query=query,
                top_k=top_k,
                chunks=vector_result.chunks[:top_k],
                total_chunks_searched=total_chunks_searched,
            )

        # --- Step 3: RRF Fusion ---
        fused_scores = reciprocal_rank_fusion(
            vector_chunk_ids=vector_ordered_ids,
            bm25_chunk_ids=bm25_ordered_ids,
            alpha=self.alpha,
            rrf_k=self.rrf_k,
        )

        # --- Step 4: Assemble result chunks ---
        # All chunk IDs referenced in either list
        all_candidate_ids: Set[str] = set(vector_ordered_ids) | set(bm25_ordered_ids)

        ranked_items: List[Tuple[float, RetrievedChunk]] = []
        for cid in all_candidate_ids:
            rrf_score = fused_scores.get(cid, 0.0)

            if cid in vector_chunks_by_id:
                # Already have a RetrievedChunk from pgvector search
                vc = vector_chunks_by_id[cid]
                # Store hybrid score in similarity_score field for UI display
                ranked_items.append((
                    rrf_score,
                    RetrievedChunk(
                        chunk_id=vc.chunk_id,
                        filename=vc.filename,
                        page_number=vc.page_number,
                        chunk_index=vc.chunk_index,
                        text=vc.text,
                        similarity_score=round(rrf_score, 4),
                        metadata={
                            **vc.metadata,
                            "bm25_score": bm25_chunks_by_id[cid].bm25_score if cid in bm25_chunks_by_id else 0.0,
                            "vector_similarity": vc.similarity_score,
                            "retrieval_mode": "hybrid_rrf",
                        },
                    )
                ))
            elif cid in bm25_chunks_by_id:
                # BM25-only candidate (not in vector top-k; rebuild as RetrievedChunk)
                bc = bm25_chunks_by_id[cid]
                ranked_items.append((
                    rrf_score,
                    RetrievedChunk(
                        chunk_id=bc.chunk_id,
                        filename=bc.filename,
                        page_number=bc.page_number,
                        chunk_index=bc.chunk_index,
                        text=bc.text,
                        similarity_score=round(rrf_score, 4),
                        metadata={
                            **bc.metadata,
                            "bm25_score": bc.bm25_score,
                            "vector_similarity": 0.0,
                            "retrieval_mode": "hybrid_rrf_bm25_only",
                        },
                    )
                ))

        # Sort by descending RRF score
        ranked_items.sort(key=lambda x: x[0], reverse=True)

        final_chunks = [chunk for _, chunk in ranked_items[:top_k]]

        logger.info(
            f"HybridRRF: {len(vector_ordered_ids)} vector + {len(bm25_ordered_ids)} BM25 candidates "
            f"-> {len(final_chunks)} fused results (alpha={self.alpha}, rrf_k={self.rrf_k})"
        )

        return RetrievalResult(
            query=query,
            top_k=top_k,
            chunks=final_chunks,
            total_chunks_searched=total_chunks_searched,
        )


# ---------------------------------------------------------------------------
# Module-level singleton (used by RAGService and graph.py)
# Reads HYBRID_ENABLED, HYBRID_ALPHA, RRF_K, HYBRID_BM25_TOP_K from .env
# ---------------------------------------------------------------------------

hybrid_retrieval_service = HybridRetrievalService(
    hybrid_enabled=getattr(settings, "HYBRID_ENABLED", True),
    alpha=getattr(settings, "HYBRID_ALPHA", DEFAULT_HYBRID_ALPHA),
    rrf_k=getattr(settings, "RRF_K", DEFAULT_RRF_K),
    bm25_candidate_pool=getattr(settings, "HYBRID_BM25_TOP_K", DEFAULT_BM25_CANDIDATE_POOL),
)
