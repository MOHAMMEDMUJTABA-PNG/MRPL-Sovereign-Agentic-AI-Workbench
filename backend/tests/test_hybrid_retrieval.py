"""
tests/test_hybrid_retrieval.py

Unit tests for Milestone 6B: BM25 + pgvector Hybrid Retrieval (RRF)

Tests cover:
  1. BM25 tokenizer - industrial identifier preservation
  2. BM25 index build, search, and exact keyword matches
  3. RRF fusion - score computation and ordering
  4. HybridRetrievalService:
       a. Exact keyword wins (BM25 boost)
       b. Semantic match wins (vector-only chunk)
       c. Hybrid fusion ranking combines both signals
       d. HYBRID_ENABLED=False falls back to pure vector
       e. Empty BM25 falls back to pure vector

Dependencies: pytest, no database required (all mocked).
"""

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from unittest.mock import MagicMock, patch

import pytest

# ─────────────────────────────────────────────────────────────────────────────
# Fixtures and fakes
# ─────────────────────────────────────────────────────────────────────────────

from app.rag.bm25 import BM25Index, _industrial_tokenize
from app.rag.hybrid import (
    DEFAULT_HYBRID_ALPHA,
    DEFAULT_RRF_K,
    HybridRetrievalService,
    reciprocal_rank_fusion,
)
from app.rag.retrieval import RetrievalResult, RetrievedChunk


# Minimal stand-in for EmbeddedChunk (only fields used by BM25Index.build)
@dataclass
class FakeEmbeddedChunk:
    chunk_id: str
    filename: str
    page_number: int
    chunk_index: int
    text: str
    embedding: List[float] = field(default_factory=lambda: [0.0] * 384)
    metadata: dict = field(default_factory=dict)


def _make_retrieved_chunk(
    chunk_id: str,
    filename: str = "doc.pdf",
    page: int = 1,
    text: str = "sample text",
    score: float = 0.9,
) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=chunk_id,
        filename=filename,
        page_number=page,
        chunk_index=0,
        text=text,
        similarity_score=score,
        metadata={},
    )


def _make_retrieval_result(chunks: List[RetrievedChunk], query: str = "q") -> RetrievalResult:
    return RetrievalResult(
        query=query,
        top_k=len(chunks),
        chunks=chunks,
        total_chunks_searched=100,
    )


# ─────────────────────────────────────────────────────────────────────────────
# 1. Tokenizer
# ─────────────────────────────────────────────────────────────────────────────

class TestIndustrialTokenizer:
    def test_preserves_pump_tag(self):
        tokens = _industrial_tokenize("Check pump P-101A pressure.")
        assert "p-101a" in tokens

    def test_preserves_valve_tag(self):
        tokens = _industrial_tokenize("Open valve MOV-204 before starting.")
        assert "mov-204" in tokens

    def test_preserves_iso_standard(self):
        tokens = _industrial_tokenize("Refer to ISO 10816-3 for vibration.")
        # After splitting on whitespace then stripping punctuation
        # "iso" and "10816-3" should be separate tokens
        assert "iso" in tokens
        assert "10816-3" in tokens

    def test_preserves_bearing_tag(self):
        tokens = _industrial_tokenize("Replace bearing SKF 7314.")
        assert "skf" in tokens
        assert "7314" in tokens

    def test_strips_short_tokens(self):
        tokens = _industrial_tokenize("a b c test")
        assert "a" not in tokens  # len < 2 stripped
        assert "test" in tokens

    def test_lowercases(self):
        tokens = _industrial_tokenize("MOV-204 Pump P-101A")
        assert all(t == t.lower() for t in tokens)

    def test_chemical_formula(self):
        tokens = _industrial_tokenize("H2S exposure limit exceeded.")
        assert "h2s" in tokens

    def test_empty_string(self):
        assert _industrial_tokenize("") == []

    def test_punctuation_only(self):
        assert _industrial_tokenize("... !!!! ???") == []


# ─────────────────────────────────────────────────────────────────────────────
# 2. BM25 Index
# ─────────────────────────────────────────────────────────────────────────────

class TestBM25Index:
    def _build_index(self, texts: Dict[str, str]) -> BM25Index:
        chunks = {
            cid: FakeEmbeddedChunk(
                chunk_id=cid,
                filename="test.pdf",
                page_number=1,
                chunk_index=i,
                text=text,
            )
            for i, (cid, text) in enumerate(texts.items())
        }
        idx = BM25Index()
        idx.build(chunks)
        return idx

    def test_build_sets_corpus_size(self):
        idx = self._build_index({"c1": "hello world", "c2": "foo bar"})
        assert idx.corpus_size == 2

    def test_is_built_true_after_build(self):
        idx = self._build_index({"c1": "text"})
        assert idx.is_built is True

    def test_build_empty_chunks(self):
        idx = BM25Index()
        idx.build({})
        assert idx.is_built is False
        assert idx.corpus_size == 0

    def test_exact_keyword_match_pump_tag(self):
        idx = self._build_index({
            "c1": "Centrifugal pump P-101A discharge pressure is 12 bar.",
            "c2": "The compressor C-201 surge control valve should be open.",
            "c3": "General maintenance guidelines for rotating equipment.",
        })
        results = idx.search("P-101A pump", top_k=5)
        assert len(results) > 0
        # c1 must be top result since it contains both P-101A and pump
        assert results[0].chunk_id == "c1"

    def test_exact_keyword_match_valve_tag(self):
        idx = self._build_index({
            "c1": "Open valve MOV-204 for line pressurization.",
            "c2": "The pressure control loop PIC-301 is in auto mode.",
            "c3": "Refer to standard operating procedure for startup.",
        })
        results = idx.search("MOV-204", top_k=5)
        assert len(results) > 0
        assert results[0].chunk_id == "c1"

    def test_iso_standard_match(self):
        idx = self._build_index({
            "c1": "Vibration limits per ISO 10816-3 are specified in Table 2.",
            "c2": "Check coupling alignment every 6 months.",
        })
        results = idx.search("ISO 10816-3", top_k=5)
        assert len(results) > 0
        assert results[0].chunk_id == "c1"

    def test_search_empty_index(self):
        idx = BM25Index()
        results = idx.search("anything")
        assert results == []

    def test_search_no_match_returns_empty(self):
        idx = self._build_index({"c1": "hello world maintenance"})
        # Query has no overlap with any token in corpus → BM25 score = 0
        results = idx.search("XYZ-999-NONEXISTENT-TAG", top_k=5)
        assert results == []

    def test_filename_filter_applied(self):
        chunks = {
            "c1": FakeEmbeddedChunk("c1", "doc_a.pdf", 1, 0, "pump P-101A check"),
            "c2": FakeEmbeddedChunk("c2", "doc_b.pdf", 1, 0, "pump P-101A data"),
        }
        idx = BM25Index()
        idx.build(chunks)
        results = idx.search("P-101A", top_k=5, filename_filter="doc_a.pdf")
        assert all(r.filename == "doc_a.pdf" for r in results)
        assert len(results) == 1
        assert results[0].chunk_id == "c1"

    def test_search_returns_bm25_score_positive(self):
        idx = self._build_index({"c1": "pump P-101A discharge pressure"})
        results = idx.search("P-101A", top_k=3)
        assert len(results) == 1
        assert results[0].bm25_score > 0.0

    def test_rebuild_updates_index(self):
        idx = BM25Index()
        chunks_v1 = {"c1": FakeEmbeddedChunk("c1", "d.pdf", 1, 0, "pump P-101A")}
        idx.build(chunks_v1)
        assert idx.corpus_size == 1

        chunks_v2 = {
            "c1": FakeEmbeddedChunk("c1", "d.pdf", 1, 0, "pump P-101A"),
            "c2": FakeEmbeddedChunk("c2", "d.pdf", 2, 0, "valve MOV-204"),
        }
        idx.build(chunks_v2)
        assert idx.corpus_size == 2


# ─────────────────────────────────────────────────────────────────────────────
# 3. Reciprocal Rank Fusion
# ─────────────────────────────────────────────────────────────────────────────

class TestRRF:
    def test_single_list_alpha_1_pure_vector(self):
        """With alpha=1.0, BM25 contributes nothing; only vector scores matter."""
        scores = reciprocal_rank_fusion(
            vector_chunk_ids=["v1", "v2", "v3"],
            bm25_chunk_ids=[],
            alpha=1.0,
        )
        assert scores["v1"] > scores["v2"] > scores["v3"]

    def test_single_list_alpha_0_pure_bm25(self):
        """With alpha=0.0, vector contributes nothing; only BM25 scores matter."""
        scores = reciprocal_rank_fusion(
            vector_chunk_ids=[],
            bm25_chunk_ids=["b1", "b2"],
            alpha=0.0,
        )
        assert scores["b1"] > scores["b2"]

    def test_hybrid_boosts_chunk_in_both_lists(self):
        """A chunk appearing in both lists should score higher than one in a single list."""
        # "c1" appears in both vector (rank 0) and BM25 (rank 0)
        # "c2" appears only in vector (rank 1)
        scores = reciprocal_rank_fusion(
            vector_chunk_ids=["c1", "c2"],
            bm25_chunk_ids=["c1"],
            alpha=0.5,
        )
        assert scores["c1"] > scores["c2"]

    def test_rrf_k_parameter_smooths_rank_penalty(self):
        """Higher rrf_k → smaller difference between rank-0 and rank-1 scores."""
        k_low = reciprocal_rank_fusion(["a", "b"], [], alpha=1.0, rrf_k=1)
        k_high = reciprocal_rank_fusion(["a", "b"], [], alpha=1.0, rrf_k=100)
        diff_low = k_low["a"] - k_low["b"]
        diff_high = k_high["a"] - k_high["b"]
        assert diff_low > diff_high

    def test_scores_are_positive(self):
        scores = reciprocal_rank_fusion(["x1", "x2"], ["x2", "x3"], alpha=0.7)
        assert all(v > 0 for v in scores.values())

    def test_union_of_both_lists(self):
        scores = reciprocal_rank_fusion(["a", "b"], ["c", "d"], alpha=0.5)
        assert set(scores.keys()) == {"a", "b", "c", "d"}


# ─────────────────────────────────────────────────────────────────────────────
# 4. HybridRetrievalService
# ─────────────────────────────────────────────────────────────────────────────

class TestHybridRetrievalService:
    """
    All tests mock RetrievalService.retrieve and BM25Index.search so no real
    PostgreSQL or Ollama connection is required.
    """

    def _make_service(
        self,
        vector_chunks: List[RetrievedChunk],
        bm25_texts: Optional[Dict[str, str]] = None,
        hybrid_enabled: bool = True,
        alpha: float = 0.5,
    ) -> HybridRetrievalService:
        """Build a HybridRetrievalService with mocked vector retrieval and real BM25 index."""
        mock_retrieval_svc = MagicMock()
        mock_retrieval_svc.retrieve.return_value = _make_retrieval_result(vector_chunks)

        # Build a real BM25 index if texts provided
        bm25_idx = BM25Index()
        if bm25_texts:
            fake_chunks = {
                cid: FakeEmbeddedChunk(
                    chunk_id=cid, filename="doc.pdf", page_number=1,
                    chunk_index=i, text=text,
                )
                for i, (cid, text) in enumerate(bm25_texts.items())
            }
            bm25_idx.build(fake_chunks)

        return HybridRetrievalService(
            retrieval_svc=mock_retrieval_svc,
            bm25_idx=bm25_idx,
            hybrid_enabled=hybrid_enabled,
            alpha=alpha,
        )

    def test_disabled_uses_pure_vector(self):
        """HYBRID_ENABLED=False must delegate entirely to vector retrieval."""
        chunks = [_make_retrieved_chunk("v1"), _make_retrieved_chunk("v2")]
        svc = self._make_service(chunks, hybrid_enabled=False)
        result = svc.retrieve(query_vector=[0.1]*384, top_k=5, query="pump pressure")
        assert len(result.chunks) == 2
        assert result.chunks[0].chunk_id == "v1"

    def test_empty_bm25_falls_back_to_vector(self):
        """No documents indexed yet → BM25 index empty → pure vector result."""
        chunks = [_make_retrieved_chunk("v1"), _make_retrieved_chunk("v2")]
        svc = self._make_service(chunks, bm25_texts=None, hybrid_enabled=True)
        result = svc.retrieve(query_vector=[0.1]*384, top_k=5, query="pump")
        assert len(result.chunks) == 2
        assert result.chunks[0].chunk_id == "v1"

    def test_empty_query_string_falls_back_to_vector(self):
        """Empty query → no BM25 tokens → fall back to pure vector."""
        chunks = [_make_retrieved_chunk("v1")]
        svc = self._make_service(
            chunks,
            bm25_texts={"v1": "pump P-101A discharge"},
            hybrid_enabled=True,
        )
        result = svc.retrieve(query_vector=[0.1]*384, top_k=5, query="")
        assert result.chunks[0].chunk_id == "v1"

    def test_exact_keyword_match_boosts_bm25_chunk(self):
        """
        Chunk 'bm25_only' is NOT in the top-k vector results but contains
        the exact tag 'MOV-204'. After RRF fusion it should appear in results.
        """
        # Vector only returns v1 (no MOV-204 chunk)
        vector_chunks = [_make_retrieved_chunk("v1", text="general maintenance")]
        bm25_texts = {
            "v1": "general maintenance procedures for rotating equipment",
            "bm25_only": "Open valve MOV-204 before line pressurization.",
        }
        svc = self._make_service(vector_chunks, bm25_texts=bm25_texts, alpha=0.5)
        result = svc.retrieve(query_vector=[0.1]*384, top_k=5, query="MOV-204 valve")
        chunk_ids = [c.chunk_id for c in result.chunks]
        assert "bm25_only" in chunk_ids, "BM25-only chunk should surface via hybrid fusion"

    def test_hybrid_chunk_in_both_ranks_first(self):
        """
        A chunk present in both vector and BM25 results should rank above
        a chunk present in only one list.
        """
        # c1 is rank 0 in vector, and also matches BM25
        # c2 is rank 1 in vector, not in BM25
        vector_chunks = [
            _make_retrieved_chunk("c1", text="pump P-101A discharge 12 bar"),
            _make_retrieved_chunk("c2", text="compressor C-201 surge valve", score=0.85),
        ]
        bm25_texts = {
            "c1": "pump P-101A discharge 12 bar",
            "c2": "compressor C-201 surge valve",
        }
        svc = self._make_service(vector_chunks, bm25_texts=bm25_texts, alpha=0.5)
        result = svc.retrieve(query_vector=[0.1]*384, top_k=2, query="P-101A pump discharge")
        # c1 should still be first (highest in both)
        assert result.chunks[0].chunk_id == "c1"

    def test_metadata_retrieval_mode_set(self):
        """Chunks returned by hybrid search should carry retrieval_mode metadata."""
        vector_chunks = [_make_retrieved_chunk("c1", text="pump P-101A discharge")]
        bm25_texts = {"c1": "pump P-101A discharge"}
        svc = self._make_service(vector_chunks, bm25_texts=bm25_texts, alpha=0.5)
        result = svc.retrieve(query_vector=[0.1]*384, top_k=5, query="P-101A")
        hybrid_chunks = [c for c in result.chunks if "retrieval_mode" in c.metadata]
        assert len(hybrid_chunks) > 0
        assert any("hybrid" in c.metadata["retrieval_mode"] for c in hybrid_chunks)

    def test_top_k_respected(self):
        """Result never exceeds top_k chunks."""
        vector_chunks = [_make_retrieved_chunk(f"v{i}") for i in range(10)]
        bm25_texts = {f"v{i}": f"pump P-101A test chunk {i}" for i in range(10)}
        svc = self._make_service(vector_chunks, bm25_texts=bm25_texts, alpha=0.5)
        result = svc.retrieve(query_vector=[0.1]*384, top_k=3, query="pump P-101A")
        assert len(result.chunks) <= 3

    def test_semantic_only_chunk_preserved(self):
        """
        A chunk that only matches semantically (no BM25 overlap) should still
        appear in hybrid results via the vector component of RRF.
        """
        # BM25 texts only include c2, so c1 is vector-only
        vector_chunks = [
            _make_retrieved_chunk("c1", text="abstract semantic description of a process"),
            _make_retrieved_chunk("c2", text="pump P-101A discharge pressure"),
        ]
        bm25_texts = {"c2": "pump P-101A discharge pressure"}
        svc = self._make_service(vector_chunks, bm25_texts=bm25_texts, alpha=0.7)
        result = svc.retrieve(query_vector=[0.1]*384, top_k=5, query="P-101A pump")
        chunk_ids = [c.chunk_id for c in result.chunks]
        assert "c1" in chunk_ids, "Semantic-only chunk should be included via vector RRF signal"

    def test_total_chunks_searched_propagated(self):
        """total_chunks_searched from vector retrieval should be propagated."""
        vector_chunks = [_make_retrieved_chunk("v1")]
        bm25_texts = {"v1": "pump P-101A data"}
        svc = self._make_service(vector_chunks, bm25_texts=bm25_texts, alpha=0.5)
        # The mock returns total_chunks_searched=100 (set in _make_retrieval_result)
        result = svc.retrieve(query_vector=[0.1]*384, top_k=5, query="P-101A")
        assert result.total_chunks_searched == 100
