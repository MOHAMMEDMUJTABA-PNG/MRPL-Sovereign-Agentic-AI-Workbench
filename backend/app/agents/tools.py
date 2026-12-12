"""
tools.py - MRPL Sovereign AI LangGraph Agent Tools

Wraps the existing RAG retrieval pipeline and vector search as modular tools
for LangGraph agents. Operates strictly air-gapped without external network calls.
"""

import logging
from typing import Any, Dict, List, Optional

from langchain_core.tools import tool

from app.rag.embeddings import EmbeddingService, embedding_service
from app.rag.retrieval import RetrievalResult, RetrievalService, retrieval_service

logger = logging.getLogger(__name__)


def execute_rag_search(
    query: str,
    top_k: int = 5,
    filename_filter: Optional[str] = None,
    similarity_threshold: float = 0.15,
    embed_svc: Optional[EmbeddingService] = None,
    retrieval_svc: Optional[RetrievalService] = None,
) -> RetrievalResult:
    """
    Execute semantic vector retrieval against the MRPL pgvector store using
    the existing embedding and retrieval service singletons.

    Args:
        query: User query text.
        top_k: Number of relevant chunks to retrieve.
        filename_filter: Optional specific document filename to restrict search.
        similarity_threshold: Minimum cosine similarity score.
        embed_svc: Optional custom EmbeddingService instance.
        retrieval_svc: Optional custom RetrievalService instance.

    Returns:
        RetrievalResult containing matched chunks, metadata, and citation helper.
    """
    embed_service = embed_svc or embedding_service
    retrieval_service_inst = retrieval_svc or retrieval_service

    if not query or not query.strip():
        logger.warning("execute_rag_search called with empty query.")
        return RetrievalResult(query=query, top_k=top_k, chunks=[], total_chunks_searched=0)

    query_vector = embed_service.embed_query(query)
    return retrieval_service_inst.retrieve(
        query_vector=query_vector,
        top_k=top_k,
        filename_filter=filename_filter,
        similarity_threshold=similarity_threshold,
        query=query,
    )


@tool
def search_mrpl_knowledge_base(
    query: str,
    top_k: int = 5,
    filename_filter: Optional[str] = None,
) -> str:
    """
    Search the MRPL sovereign document vault for refinery technical specifications,
    standard operating procedures (SOPs), safety standards, and engineering manuals.
    Returns grounded context excerpts with source citations (filename and page numbers).
    """
    result = execute_rag_search(
        query=query,
        top_k=top_k,
        filename_filter=filename_filter,
    )
    if not result.found:
        return "No relevant document excerpts found in the MRPL knowledge base for this query."
    return result.build_context()


def get_available_tools() -> List[Any]:
    """Return list of standard LangGraph/LangChain tools for the MRPL agent."""
    return [search_mrpl_knowledge_base]
