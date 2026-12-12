"""
graph.py - MRPL Sovereign AI LangGraph Agent StateGraph

Implements an air-gapped LangGraph workflow for sovereign knowledge retrieval and generation:
  1. receive_and_validate: validates user question; handles empty/whitespace inputs.
  2. embed_and_retrieve: embeds query and retrieves top-k relevant chunks via pgvector.
  3. routing (hallucination guard):
     - If relevant chunks found -> generate_grounded_answer
     - If no relevant chunks found -> no_context_fallback (deterministic guard)
  4. generate_grounded_answer: constructs grounded prompt and executes local Qwen 3 8B via ChatOllama.
  5. format_response: aggregates citations, grounded flag, metadata, and final response.
"""

import logging
from typing import Any, Callable, Dict, List, Optional, TypedDict

from langchain_core.messages import HumanMessage
from langchain_ollama import ChatOllama
from langgraph.graph import END, START, StateGraph

from app.core.config import Settings, settings
from app.rag.embeddings import EmbeddingService, embedding_service
from app.rag.hybrid import HybridRetrievalService, hybrid_retrieval_service
from app.rag.retrieval import RetrievalResult, RetrievalService, RetrievedChunk, retrieval_service

logger = logging.getLogger(__name__)

NO_CONTEXT_ANSWER = (
    "I could not find relevant information in the uploaded documents to answer this question. "
    "Please ensure the relevant documents have been uploaded and indexed, or rephrase your question."
)


class AgentState(TypedDict, total=False):
    """LangGraph agent state schema for MRPL Sovereign AI."""
    question: str
    top_k: int
    filename_filter: Optional[str]
    similarity_threshold: float
    temperature: float
    query_vector: Optional[List[float]]
    retrieval_result: Optional[RetrievalResult]
    context: str
    answer: str
    sources: List[Dict[str, Any]]
    retrieved_chunks: int
    total_chunks_searched: int
    grounded: bool
    model: str
    error: Optional[str]


def build_sources(chunks: List[RetrievedChunk]) -> List[Dict[str, Any]]:
    """Deduplicate and format source citations from retrieved chunks."""
    seen = set()
    sources: List[Dict[str, Any]] = []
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


def build_grounded_prompt(question: str, context: str) -> str:
    """Build strict grounded prompt for MRPL refinery questions."""
    return (
        "/no_think\n"
        "You are an expert assistant for Mangalore Refinery and Petrochemicals Limited (MRPL).\n"
        "You answer questions strictly using the provided document excerpts.\n\n"
        "RULES:\n"
        "- Answer ONLY from the provided context below.\n"
        "- If the context does not contain enough information to answer, say so clearly.\n"
        "- Do NOT invent facts, figures, or sources not present in the context.\n"
        "- Cite the source (filename and page number) when referencing specific information.\n"
        "- Be concise and factual.\n\n"
        "---\n"
        f"DOCUMENT CONTEXT:\n{context}\n"
        "---\n\n"
        f"QUESTION: {question}\n\n"
        "ANSWER:"
    ).strip()


def create_agent_graph(
    llm: Optional[Any] = None,
    embed_svc: Optional[EmbeddingService] = None,
    retrieval_svc: Optional[HybridRetrievalService] = None,
    app_settings: Optional[Settings] = None,
) -> Any:
    """
    Construct and compile the LangGraph StateGraph for the MRPL Sovereign AI Agent.

    Args:
        llm: Optional LLM instance (defaults to local ChatOllama with Qwen 3 8B).
        embed_svc: Optional EmbeddingService instance (defaults to singleton).
        retrieval_svc: Optional HybridRetrievalService instance (defaults to hybrid singleton).
        app_settings: Optional Settings instance (defaults to singleton).

    Returns:
        Compiled LangGraph runnable StateGraph.
    """
    cfg = app_settings or settings
    embedding_svc = embed_svc or embedding_service
    # Default to hybrid BM25 + pgvector; falls back to pure vector automatically
    retrieval_service_inst = retrieval_svc or hybrid_retrieval_service
    model_name = getattr(cfg, "OLLAMA_MODEL", "qwen3:8b")
    ollama_url = getattr(cfg, "OLLAMA_URL", "http://127.0.0.1:11434")

    # ------------------------------------------------------------------
    # Node Definitions
    # ------------------------------------------------------------------

    def receive_and_validate(state: AgentState) -> Dict[str, Any]:
        """Validate question and generate query embedding."""
        question = state.get("question", "")
        if not question or not question.strip():
            logger.warning("Agent received empty or whitespace question.")
            return {
                "answer": "Please provide a valid question.",
                "grounded": False,
                "sources": [],
                "retrieved_chunks": 0,
                "total_chunks_searched": 0,
                "model": model_name,
                "error": "EMPTY_QUESTION",
            }

        top_k = state.get("top_k", 5)
        sim_threshold = state.get("similarity_threshold", 0.15)
        temperature = state.get("temperature", 0.2)

        try:
            query_vector = embedding_svc.embed_query(question)
        except Exception as err:
            logger.error(f"Embedding failed in agent: {err}", exc_info=True)
            return {
                "answer": f"Query embedding failed: {err}",
                "grounded": False,
                "sources": [],
                "retrieved_chunks": 0,
                "total_chunks_searched": 0,
                "model": model_name,
                "error": str(err),
            }

        return {
            "top_k": top_k,
            "similarity_threshold": sim_threshold,
            "temperature": temperature,
            "query_vector": query_vector,
            "model": model_name,
            "error": None,
        }

    def retrieve_context(state: AgentState) -> Dict[str, Any]:
        """Execute pgvector similarity search via the existing retrieval service."""
        query_vector = state.get("query_vector")
        question = state.get("question", "")
        top_k = state.get("top_k", 5)
        filename_filter = state.get("filename_filter")
        similarity_threshold = state.get("similarity_threshold", 0.15)

        if not query_vector:
            return {
                "retrieval_result": None,
                "retrieved_chunks": 0,
                "total_chunks_searched": 0,
            }

        try:
            result = retrieval_service_inst.retrieve(
                query_vector=query_vector,
                top_k=top_k,
                filename_filter=filename_filter,
                similarity_threshold=similarity_threshold,
                query=question,
            )
            return {
                "retrieval_result": result,
                "retrieved_chunks": len(result.chunks),
                "total_chunks_searched": result.total_chunks_searched,
            }
        except Exception as err:
            logger.error(f"Retrieval failed in agent: {err}", exc_info=True)
            return {
                "retrieval_result": None,
                "retrieved_chunks": 0,
                "total_chunks_searched": 0,
                "error": f"Retrieval error: {err}",
            }

    def generate_grounded_answer(state: AgentState) -> Dict[str, Any]:
        """Call local LLM with grounded context and extract cited sources."""
        result: Optional[RetrievalResult] = state.get("retrieval_result")
        question = state.get("question", "")
        temperature = state.get("temperature", 0.2)

        if not result or not result.found:
            return {
                "answer": NO_CONTEXT_ANSWER,
                "grounded": False,
                "sources": [],
                "context": "",
            }

        context = result.build_context(max_chars=6000)
        prompt = build_grounded_prompt(question=question, context=context)
        sources = build_sources(result.chunks)

        # Execute LLM call
        answer_text = ""
        try:
            active_llm = llm or ChatOllama(
                model=model_name,
                base_url=ollama_url,
                temperature=temperature,
            )
            resp = active_llm.invoke(prompt)
            if hasattr(resp, "content"):
                content = resp.content
                if isinstance(content, list):
                    answer_text = "".join(str(part) for part in content).strip()
                else:
                    answer_text = str(content).strip()
            else:
                answer_text = str(resp).strip()
        except Exception as err:
            logger.error(f"Ollama generation failed in agent: {err}", exc_info=True)
            answer_text = (
                f"The local language model ({model_name}) could not be reached. "
                f"Please ensure Ollama is running at {ollama_url}. Error: {err}"
            )

        return {
            "answer": answer_text,
            "grounded": True,
            "sources": sources,
            "context": context,
        }

    def no_context_fallback(state: AgentState) -> Dict[str, Any]:
        """Deterministic hallucination guard when no relevant chunks exist."""
        return {
            "answer": NO_CONTEXT_ANSWER,
            "grounded": False,
            "sources": [],
            "context": "",
        }

    def format_response(state: AgentState) -> Dict[str, Any]:
        """Final sanity check ensuring all required fields are present."""
        return {
            "question": state.get("question", ""),
            "answer": state.get("answer", NO_CONTEXT_ANSWER),
            "grounded": state.get("grounded", False),
            "sources": state.get("sources", []),
            "retrieved_chunks": state.get("retrieved_chunks", 0),
            "total_chunks_searched": state.get("total_chunks_searched", 0),
            "model": state.get("model", model_name),
            "error": state.get("error"),
        }

    # ------------------------------------------------------------------
    # Routing Conditions
    # ------------------------------------------------------------------

    def route_after_validation(state: AgentState) -> str:
        """Route to format if question is invalid, otherwise proceed to retrieval."""
        if state.get("error") == "EMPTY_QUESTION":
            return "format_response"
        return "retrieve_context"

    def route_after_retrieval(state: AgentState) -> str:
        """Hallucination guard: route to generation only if chunks were found."""
        result: Optional[RetrievalResult] = state.get("retrieval_result")
        if result and result.found:
            return "generate_grounded_answer"
        return "no_context_fallback"

    # ------------------------------------------------------------------
    # Graph Construction
    # ------------------------------------------------------------------

    builder = StateGraph(AgentState)

    builder.add_node("receive_and_validate", receive_and_validate)
    builder.add_node("retrieve_context", retrieve_context)
    builder.add_node("generate_grounded_answer", generate_grounded_answer)
    builder.add_node("no_context_fallback", no_context_fallback)
    builder.add_node("format_response", format_response)

    builder.add_edge(START, "receive_and_validate")
    builder.add_conditional_edges(
        "receive_and_validate",
        route_after_validation,
        {
            "retrieve_context": "retrieve_context",
            "format_response": "format_response",
        },
    )
    builder.add_conditional_edges(
        "retrieve_context",
        route_after_retrieval,
        {
            "generate_grounded_answer": "generate_grounded_answer",
            "no_context_fallback": "no_context_fallback",
        },
    )
    builder.add_edge("generate_grounded_answer", "format_response")
    builder.add_edge("no_context_fallback", "format_response")
    builder.add_edge("format_response", END)

    return builder.compile()


# Module-level default compiled graph singleton
agent_graph = create_agent_graph()
