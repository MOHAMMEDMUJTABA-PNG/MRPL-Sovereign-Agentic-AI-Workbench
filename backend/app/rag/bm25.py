"""
bm25.py - BM25 Keyword Retrieval Engine for MRPL Sovereign AI

Implements BM25Okapi keyword search over the in-memory chunk corpus:
  - Exact keyword match for industrial tags (P-101A, MOV-204, ISO 10816-3, SKF 7314).
  - Tokenizer preserves alphanumeric compound terms, hyphens, and dots.
  - Thread-safe index rebuild triggered after new documents are ingested.
  - Integrates with RetrievalService to produce BM25 scores for hybrid fusion.

Dependencies: rank-bm25 (pure-Python, no cloud, no extra binaries).
"""

import logging
import re
import threading
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from rank_bm25 import BM25Plus

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Industrial-aware tokenizer
# ---------------------------------------------------------------------------

def _industrial_tokenize(text: str) -> List[str]:
    """
    Tokenize text preserving industrial identifiers such as:
      P-101A, MOV-204, ISO-10816-3, SKF-7314, H2S, CO2, DEG, CS-2
    Strategy:
      1. Lowercase the text.
      2. Split on whitespace and common punctuation EXCEPT hyphens within tokens.
      3. Preserve tokens that match industrial patterns (letters+digits+hyphens+dots).
      4. Also split compound tokens on whitespace boundaries for general recall.
    """
    lowered = text.lower()
    # Split on whitespace and common punctuation but keep alphanumeric-hyphen-dot tokens
    raw_tokens = re.split(r'[^\w\-\.]+', lowered)
    tokens = []
    for tok in raw_tokens:
        tok = tok.strip('.-')
        if tok and len(tok) >= 2:
            tokens.append(tok)
    return tokens


# ---------------------------------------------------------------------------
# BM25 Index
# ---------------------------------------------------------------------------

@dataclass
class BM25Candidate:
    """A chunk with its BM25 relevance score for a given query."""
    chunk_id: str
    filename: str
    page_number: int
    chunk_index: int
    text: str
    metadata: dict
    bm25_score: float


class BM25Index:
    """
    Thread-safe BM25 index over the in-memory fallback chunk corpus.

    Usage:
        index = BM25Index()
        index.build(chunks_dict)          # call after ingestion
        candidates = index.search(query, top_k=10)
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._bm25: Optional[BM25Okapi] = None
        self._chunk_ids: List[str] = []
        self._chunk_data: Dict[str, dict] = {}   # chunk_id -> {filename, page, idx, text, meta}
        self._tokenized_corpus: List[List[str]] = []

    def build(self, fallback_chunks: Dict[str, any]) -> None:
        """
        Build or rebuild the BM25 index from the current in-memory chunk corpus.
        Called whenever new documents are ingested.

        Args:
            fallback_chunks: dict of chunk_id -> EmbeddedChunk from VectorStoreService._fallback_chunks
        """
        with self._lock:
            if not fallback_chunks:
                logger.info("BM25: No chunks available yet; index is empty.")
                self._bm25 = None
                self._chunk_ids = []
                self._chunk_data = {}
                self._tokenized_corpus = []
                return

            chunk_ids = list(fallback_chunks.keys())
            tokenized = []
            chunk_data = {}

            for cid in chunk_ids:
                chunk = fallback_chunks[cid]
                tokens = _industrial_tokenize(chunk.text)
                tokenized.append(tokens)
                chunk_data[cid] = {
                    "filename": chunk.filename,
                    "page_number": chunk.page_number,
                    "chunk_index": chunk.chunk_index,
                    "text": chunk.text,
                    "metadata": chunk.metadata if isinstance(chunk.metadata, dict) else {},
                }

            self._bm25 = BM25Plus(tokenized)
            self._chunk_ids = chunk_ids
            self._chunk_data = chunk_data
            self._tokenized_corpus = tokenized
            logger.info(f"BM25 index built over {len(chunk_ids)} chunks.")

    def search(
        self,
        query: str,
        top_k: int = 20,
        filename_filter: Optional[str] = None,
    ) -> List[BM25Candidate]:
        """
        Search the BM25 index and return top-k results with raw BM25 scores.

        Args:
            query: Raw query string (industrial tags are preserved by the tokenizer).
            top_k: Maximum number of candidates to return.
            filename_filter: Restrict search to a specific document filename.

        Returns:
            List of BM25Candidate sorted by descending BM25 score.
        """
        with self._lock:
            if self._bm25 is None or not self._chunk_ids:
                logger.debug("BM25 index is empty; returning no results.")
                return []

            query_tokens = _industrial_tokenize(query)
            if not query_tokens:
                return []

            scores = self._bm25.get_scores(query_tokens)

            # Apply filename filter and build candidates
            candidates: List[BM25Candidate] = []
            for idx, cid in enumerate(self._chunk_ids):
                data = self._chunk_data[cid]
                if filename_filter and data["filename"] != filename_filter:
                    continue
                score = float(scores[idx])
                if score > 0.0:
                    candidates.append(BM25Candidate(
                        chunk_id=cid,
                        filename=data["filename"],
                        page_number=data["page_number"],
                        chunk_index=data["chunk_index"],
                        text=data["text"],
                        metadata=data["metadata"],
                        bm25_score=score,
                    ))

            # Sort by BM25 score descending and return top-k
            candidates.sort(key=lambda c: c.bm25_score, reverse=True)
            return candidates[:top_k]

    @property
    def corpus_size(self) -> int:
        return len(self._chunk_ids)

    @property
    def is_built(self) -> bool:
        return self._bm25 is not None


# Module-level singleton shared across ingestion and retrieval
bm25_index = BM25Index()
