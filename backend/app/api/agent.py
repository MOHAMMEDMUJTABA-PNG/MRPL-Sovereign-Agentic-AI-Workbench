"""
agent.py - MRPL Sovereign AI LangGraph Agent Query API Router

Exposes the LangGraph StateGraph agent as a FastAPI endpoint:
  POST /api/v1/agent/query -> executes sovereign agent graph with hallucination guard and source citations
"""

import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.agents.graph import AgentState, agent_graph
from app.agents.multi_agent import MultiAgentState, multi_agent_graph

logger = logging.getLogger(__name__)

router = APIRouter()


# ------------------------------------------------------------------
# Request / Response Schemas
# ------------------------------------------------------------------

class AgentQueryRequest(BaseModel):
    question: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="Natural-language question to answer from the MRPL sovereign document vault",
    )
    top_k: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Number of relevant document chunks to retrieve",
    )
    filename_filter: Optional[str] = Field(
        default=None,
        description="Restrict search to a specific document filename (e.g. 'Safety_Manual.pdf')",
    )
    similarity_threshold: float = Field(
        default=0.15,
        ge=0.0,
        le=1.0,
        description="Minimum cosine similarity score for chunk inclusion",
    )
    temperature: float = Field(
        default=0.2,
        ge=0.0,
        le=1.5,
        description="LLM sampling temperature (lower = more deterministic)",
    )
    preferred_agent: Optional[str] = Field(
        default=None,
        description="Explicit specialist override: 'process_safety' | 'machinery_diagnostics' | 'dcs_advisory'",
    )
    enable_specialist: bool = Field(
        default=True,
        description="If True, routes query via intelligent Supervisor to domain specialist; if False, uses single-agent fallback",
    )


class AgentSourceCitation(BaseModel):
    filename: str
    page_number: int
    chunk_id: str
    similarity_score: float
    excerpt: str


class AgentQueryResponse(BaseModel):
    question: str
    answer: str
    grounded: bool
    model: str
    sources: List[AgentSourceCitation]
    retrieved_chunks: int
    total_chunks_searched: int
    selected_agent: Optional[str] = None
    agent_name: Optional[str] = None
    routing_reason: Optional[str] = None
    advisory_disclaimer: Optional[str] = None


# ------------------------------------------------------------------
# Endpoints
# ------------------------------------------------------------------

@router.post(
    "/query",
    response_model=AgentQueryResponse,
    status_code=status.HTTP_200_OK,
    summary="Query MRPL knowledge base via LangGraph Sovereign Agent (with Multi-Agent Specialist Routing)",
    description=(
        "Executes a LangGraph workflow: validates query, classifies and routes to a domain specialist "
        "(Process Safety Agent, Machinery Diagnostics Agent, or DCS Setpoint Advisory Agent), "
        "retrieves chunks via hybrid RRF, applies the hallucination guard, and generates a grounded response."
    ),
)
async def query_agent(body: AgentQueryRequest) -> AgentQueryResponse:
    if body.enable_specialist:
        initial_multi_state: MultiAgentState = {
            "question": body.question,
            "top_k": body.top_k,
            "filename_filter": body.filename_filter,
            "similarity_threshold": body.similarity_threshold,
            "temperature": body.temperature,
            "preferred_agent": body.preferred_agent,
        }

        try:
            final_state: Dict[str, Any] = multi_agent_graph.invoke(initial_multi_state)
        except Exception as err:
            logger.error(f"Multi-agent graph execution failed: {err}", exc_info=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail={"error": "MULTI_AGENT_EXECUTION_ERROR", "message": str(err)},
            ) from err

        raw_sources = final_state.get("sources", [])
        formatted_sources = [
            AgentSourceCitation(
                filename=s["filename"],
                page_number=s["page_number"],
                chunk_id=s["chunk_id"],
                similarity_score=s["similarity_score"],
                excerpt=s["excerpt"],
            )
            for s in raw_sources
        ]

        return AgentQueryResponse(
            question=final_state.get("question", body.question),
            answer=final_state.get("answer", ""),
            grounded=final_state.get("grounded", False),
            model=final_state.get("model", "qwen3:8b"),
            sources=formatted_sources,
            retrieved_chunks=final_state.get("retrieved_chunks", len(formatted_sources)),
            total_chunks_searched=final_state.get("total_chunks_searched", 0),
            selected_agent=final_state.get("selected_agent"),
            agent_name=final_state.get("agent_name"),
            routing_reason=final_state.get("routing_reason"),
            advisory_disclaimer=final_state.get("advisory_disclaimer"),
        )

    # Legacy Single-Agent Fallback
    initial_state: AgentState = {
        "question": body.question,
        "top_k": body.top_k,
        "filename_filter": body.filename_filter,
        "similarity_threshold": body.similarity_threshold,
        "temperature": body.temperature,
    }

    try:
        final_state = agent_graph.invoke(initial_state)
    except Exception as err:
        logger.error(f"Agent graph execution failed: {err}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"error": "AGENT_EXECUTION_ERROR", "message": str(err)},
        ) from err

    raw_sources = final_state.get("sources", [])
    formatted_sources = [
        AgentSourceCitation(
            filename=s["filename"],
            page_number=s["page_number"],
            chunk_id=s["chunk_id"],
            similarity_score=s["similarity_score"],
            excerpt=s["excerpt"],
        )
        for s in raw_sources
    ]

    return AgentQueryResponse(
        question=final_state.get("question", body.question),
        answer=final_state.get("answer", ""),
        grounded=final_state.get("grounded", False),
        model=final_state.get("model", "qwen3:8b"),
        sources=formatted_sources,
        retrieved_chunks=final_state.get("retrieved_chunks", len(formatted_sources)),
        total_chunks_searched=final_state.get("total_chunks_searched", 0),
        selected_agent="general_refinery",
        agent_name="Sovereign Refinery Agent",
    )


@router.post(
    "/multi-query",
    response_model=AgentQueryResponse,
    status_code=status.HTTP_200_OK,
    summary="Direct multi-agent specialist query with supervisor routing",
)
async def query_multi_agent(body: AgentQueryRequest) -> AgentQueryResponse:
    """Explicitly executes the specialized multi-agent supervisor graph."""
    body.enable_specialist = True
    return await query_agent(body)



@router.post(
    "/query/stream",
    status_code=status.HTTP_200_OK,
    summary="Stream grounded answer token-by-token via Server-Sent Events (SSE)",
    description=(
        "Executes the sovereign LangGraph workflow with progressive token streaming: "
        "validates question, embeds and retrieves chunks via pgvector, applies the hallucination guard, "
        "and streams the grounded answer token-by-token from local Ollama (qwen3:8b). "
        "Never emits reasoning/think tokens. Emits final metadata with sources, grounded status, and chunks."
    ),
)
async def query_agent_stream(body: AgentQueryRequest):
    """
    Streams the LangGraph sovereign agent response as Server-Sent Events (SSE).
    
    Event stream format:
      event: token
      data: {"token": "..."}
      
      event: metadata
      data: {"grounded": true, "model": "qwen3:8b", "sources": [...], "retrieved_chunks": 3, "done": true}
      
      event: error
      data: {"message": "..."}
    """
    from fastapi.responses import StreamingResponse
    from app.agents.streaming import stream_agent_query

    return StreamingResponse(
        stream_agent_query(
            question=body.question,
            top_k=body.top_k,
            filename_filter=body.filename_filter,
            similarity_threshold=body.similarity_threshold,
            temperature=body.temperature,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )

