"""
rag_service.py - MRPL Sovereign AI RAG Generation Service

Orchestrates the full RAG pipeline:
  1. Embed the user query using local SentenceTransformers
  2. Retrieve top-k relevant document chunks via BM25 + pgvector hybrid (RRF)
  3. Build a grounded context string
  4. Send prompt + context to Qwen 3 8B via local Ollama API
  5. Return structured answer with source citations

Strictly local: no external APIs are used.
"""

import json
import logging
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.core.config import Settings, settings
from app.rag.embeddings import EmbeddingService, embedding_service
from app.rag.hybrid import HybridRetrievalService, hybrid_retrieval_service
from app.rag.retrieval import RetrievalResult, RetrievalService, RetrievedChunk

logger = logging.getLogger(__name__)

_NO_CONTEXT_ANSWER = (
    "I could not find relevant information in the uploaded documents to answer this question. "
    "Please ensure the relevant documents have been uploaded and indexed, or rephrase your question."
)


@dataclass
class RAGAnswer:
    """Structured answer from the RAG pipeline with source citations."""
    question: str
    answer: str
    sources: List[Dict[str, Any]]
    model: str
    total_chunks_searched: int
    retrieved_chunks: int
    grounded: bool

    @property
    def has_answer(self) -> bool:
        return self.grounded and bool(self.answer.strip())


class RAGService:
    """
    End-to-end RAG pipeline service for MRPL Sovereign AI.

    Flow:
        User question
        -> EmbeddingService.embed_query()          (local SentenceTransformers)
        -> RetrievalService.retrieve()             (pgvector cosine similarity)
        -> Build grounded context string
        -> Ollama HTTP API (Qwen3:8b)              (local LLM)
        -> Return RAGAnswer with citations
    """

    def __init__(
        self,
        app_settings: Optional[Settings] = None,
        embed_svc: Optional[EmbeddingService] = None,
        retrieval_svc: Optional[HybridRetrievalService] = None,
    ):
        self.settings = app_settings or settings
        self.embed_svc = embed_svc or embedding_service
        # Default: hybrid BM25 + pgvector retrieval (falls back to vector-only automatically)
        self.retrieval_svc = retrieval_svc or hybrid_retrieval_service

    @property
    def ollama_url(self) -> str:
        return getattr(self.settings, "OLLAMA_URL", "http://127.0.0.1:11434")

    @property
    def ollama_model(self) -> str:
        return getattr(self.settings, "OLLAMA_MODEL", "qwen3:8b")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def answer(
        self,
        question: str,
        top_k: int = 5,
        filename_filter: Optional[str] = None,
        similarity_threshold: float = 0.15,
        temperature: float = 0.2,
        think: bool = False,
    ) -> RAGAnswer:
        """
        Answer a user question grounded in indexed document chunks.

        Args:
            question: Natural-language user question.
            top_k: Number of chunks to retrieve.
            filename_filter: Restrict search to a specific document.
            similarity_threshold: Minimum similarity score to include a chunk.
            temperature: LLM sampling temperature (lower = more deterministic).
            think: If True, use Qwen3 extended thinking (/no_think suppresses it).

        Returns:
            RAGAnswer with grounded answer text and source citations.
        """
        if not question or not question.strip():
            return RAGAnswer(
                question=question,
                answer="Please provide a valid question.",
                sources=[],
                model=self.ollama_model,
                total_chunks_searched=0,
                retrieved_chunks=0,
                grounded=False,
            )

        # --- Step 1: Embed the query ---
        logger.info(f"Embedding query: {question[:80]!r}")
        query_vector = self.embed_svc.embed_query(question)

        # --- Step 2: Retrieve relevant chunks (hybrid BM25 + pgvector RRF) ---
        logger.info(f"Retrieving top-{top_k} chunks via hybrid retrieval...")
        retrieval_result: RetrievalResult = self.retrieval_svc.retrieve(
            query_vector=query_vector,
            top_k=top_k,
            filename_filter=filename_filter,
            similarity_threshold=similarity_threshold,
            query=question,
        )

        # --- Step 3: Guard — no relevant context found ---
        if not retrieval_result.found:
            logger.warning("No relevant chunks found for query. Returning no-context answer.")
            return RAGAnswer(
                question=question,
                answer=_NO_CONTEXT_ANSWER,
                sources=[],
                model=self.ollama_model,
                total_chunks_searched=retrieval_result.total_chunks_searched,
                retrieved_chunks=0,
                grounded=False,
            )

        # --- Step 4: Build context and prompt ---
        context = retrieval_result.build_context(max_chars=6000)
        prompt = self._build_prompt(question=question, context=context, think=think)
        logger.info(f"Sending prompt to Ollama ({self.ollama_model}) with {len(retrieval_result.chunks)} context chunks...")

        # --- Step 5: Call Ollama ---
        answer_text = self._call_ollama(
            prompt=prompt,
            temperature=temperature,
        )

        # --- Step 6: Build sources list for citations ---
        sources = self._build_sources(retrieval_result.chunks)

        return RAGAnswer(
            question=question,
            answer=answer_text,
            sources=sources,
            model=self.ollama_model,
            total_chunks_searched=retrieval_result.total_chunks_searched,
            retrieved_chunks=len(retrieval_result.chunks),
            grounded=True,
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _build_prompt(self, question: str, context: str, think: bool) -> str:
        """
        Construct the RAG prompt with strict grounding instructions.
        Instructs the model to never hallucinate sources or invent facts.
        """
        no_think_tag = "" if think else "/no_think"
        return f"""{no_think_tag}
You are an expert assistant for Mangalore Refinery and Petrochemicals Limited (MRPL).
You answer questions strictly using the provided document excerpts.

RULES:
- Answer ONLY from the provided context below.
- If the context does not contain enough information to answer, say so clearly.
- Do NOT invent facts, figures, or sources not present in the context.
- Cite the source (filename and page number) when referencing specific information.
- Be concise and factual.

---
DOCUMENT CONTEXT:
{context}
---

QUESTION: {question}

ANSWER:""".strip()

    def _call_ollama(
        self,
        prompt: str,
        temperature: float = 0.2,
    ) -> str:
        """
        POST to the local Ollama /api/generate endpoint (non-streaming).
        Returns the generated text string or a fallback error message.
        """
        endpoint = f"{self.ollama_url.rstrip('/')}/api/generate"
        payload = json.dumps({
            "model": self.ollama_model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": 1024,
            },
        }).encode("utf-8")

        timeout = getattr(self.settings, "OLLAMA_TIMEOUT", 120)

        try:
            req = urllib.request.Request(
                endpoint,
                data=payload,
                method="POST",
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8")
                result = json.loads(body)
                return result.get("response", "").strip()

        except Exception as err:
            logger.error(f"Ollama API call failed: {err}", exc_info=True)
            return (
                f"The local language model ({self.ollama_model}) could not be reached. "
                f"Please ensure Ollama is running at {self.ollama_url}. Error: {err}"
            )

    @staticmethod
    def _build_sources(chunks: List[RetrievedChunk]) -> List[Dict[str, Any]]:
        """Deduplicate and format chunk citations for the API response."""
        seen = set()
        sources = []
        for chunk in chunks:
            key = (chunk.filename, chunk.page_number)
            if key not in seen:
                seen.add(key)
                sources.append({
                    "filename": chunk.filename,
                    "page_number": chunk.page_number,
                    "chunk_id": chunk.chunk_id,
                    "similarity_score": round(chunk.similarity_score, 4),
                    "excerpt": chunk.text[:200].strip() + ("..." if len(chunk.text) > 200 else ""),
                })
        return sources


# Singleton for application-wide use (uses HybridRetrievalService by default)
rag_service = RAGService()
