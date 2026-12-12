"""
test_agent.py - Comprehensive Unit & Integration Tests for MRPL Sovereign AI LangGraph Agent

Tests:
1. LangGraph StateGraph compilation and structure
2. LangGraph tools registration and execution
3. Input validation (empty / whitespace queries)
4. Hallucination guard (no-context fallback when 0 chunks found)
5. Source citation deduplication and formatting
6. Grounded answer generation flow with mocked LLM
7. Grounded prompt structure (/no_think tag, strict rules, anti-hallucination)
8. FastAPI /api/v1/agent/query endpoint validation & responses
9. Integration tests for live pgvector + Ollama environment
"""

from typing import Any, Dict, List
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.agents import (
    NO_CONTEXT_ANSWER,
    AgentState,
    agent_graph,
    build_grounded_prompt,
    build_sources,
    create_agent_graph,
    execute_rag_search,
    get_available_tools,
    search_mrpl_knowledge_base,
)
from app.main import app
from app.rag.retrieval import RetrievalResult, RetrievedChunk

client = TestClient(app)


def _make_sample_chunk(
    chunk_id: str = "chunk_001",
    filename: str = "MRPL_Safety_SOP.pdf",
    page_number: int = 1,
    chunk_index: int = 0,
    text: str = "Hydrogen Sulfide (H2S) exposure limit is strictly 10 ppm for an 8-hour TWA.",
    similarity_score: float = 0.88765,
) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=chunk_id,
        filename=filename,
        page_number=page_number,
        chunk_index=chunk_index,
        text=text,
        similarity_score=similarity_score,
        metadata={"source": filename},
    )


# ======================================================================
# 1. StateGraph Compilation & Tool Tests
# ======================================================================

class TestAgentGraphBasics:
    def test_agent_graph_compiled(self):
        """Verify agent_graph singleton is properly compiled."""
        assert agent_graph is not None
        # Verify compiled graph has runnable invoke method
        assert hasattr(agent_graph, "invoke")

    def test_available_tools_registration(self):
        """Verify get_available_tools provides the LangChain tool."""
        tools = get_available_tools()
        assert len(tools) >= 1
        tool_names = [t.name for t in tools]
        assert "search_mrpl_knowledge_base" in tool_names

    def test_search_mrpl_knowledge_base_metadata(self):
        """Verify tool has accurate docstring and description for refinery domain."""
        assert search_mrpl_knowledge_base.name == "search_mrpl_knowledge_base"
        assert "MRPL" in search_mrpl_knowledge_base.description

    def test_execute_rag_search_empty_query(self):
        """Verify execute_rag_search handles empty query safely without exception."""
        result = execute_rag_search(query="")
        assert isinstance(result, RetrievalResult)
        assert result.found is False
        assert len(result.chunks) == 0


# ======================================================================
# 2. Input Validation & Hallucination Guard Unit Tests
# ======================================================================

class TestAgentGraphWorkflow:
    def test_empty_question_handling(self):
        """Empty question must return polite message without executing retrieval or LLM."""
        state: AgentState = {"question": ""}
        result = agent_graph.invoke(state)
        assert result["grounded"] is False
        assert "valid question" in result["answer"].lower()
        assert len(result["sources"]) == 0
        assert result["retrieved_chunks"] == 0

    def test_whitespace_question_handling(self):
        """Pure whitespace question must return polite message and grounded=False."""
        state: AgentState = {"question": "    \n   "}
        result = agent_graph.invoke(state)
        assert result["grounded"] is False
        assert "valid question" in result["answer"].lower()
        assert len(result["sources"]) == 0

    def test_hallucination_guard_no_context_found(self):
        """
        Hallucination Guard Test:
        When vector search finds 0 matching chunks, the agent MUST immediately
        return the explicit NO_CONTEXT_ANSWER without LLM hallucination.
        """
        mock_retrieval_svc = MagicMock()
        mock_retrieval_svc.retrieve.return_value = RetrievalResult(
            query="unknown technology query",
            top_k=5,
            chunks=[],
            total_chunks_searched=100,
        )

        # Mock LLM to verify it is NEVER called
        mock_llm = MagicMock()

        test_graph = create_agent_graph(
            llm=mock_llm,
            retrieval_svc=mock_retrieval_svc,
        )

        state: AgentState = {
            "question": "What is the quantum computing protocol in Phase 3?",
            "top_k": 5,
        }
        result = test_graph.invoke(state)

        assert result["grounded"] is False
        assert result["answer"] == NO_CONTEXT_ANSWER
        assert result["sources"] == []
        assert result["retrieved_chunks"] == 0
        assert result["total_chunks_searched"] == 100
        # CRITICAL: LLM must NEVER be invoked when no context exists
        mock_llm.invoke.assert_not_called()

    def test_grounded_answer_generation_flow(self):
        """
        Full grounded flow:
        Retrieves matching chunks -> calls LLM -> returns cited answer and sources.
        """
        chunk1 = _make_sample_chunk(
            chunk_id="c1",
            filename="MRPL_Phase3_Specs.pdf",
            page_number=4,
            text="The CDU unit design capacity is 300,000 barrels per day.",
            similarity_score=0.9234,
        )
        chunk2 = _make_sample_chunk(
            chunk_id="c2",
            filename="MRPL_Phase3_Specs.pdf",
            page_number=4,
            text="Crude distillation unit (CDU) operating temperature is 350 deg C.",
            similarity_score=0.8812,
        )

        mock_retrieval_svc = MagicMock()
        mock_retrieval_svc.retrieve.return_value = RetrievalResult(
            query="What is the CDU design capacity?",
            top_k=5,
            chunks=[chunk1, chunk2],
            total_chunks_searched=50,
        )

        # Mock LLM returning response
        mock_llm = MagicMock()
        mock_response = MagicMock()
        mock_response.content = "The CDU unit design capacity is 300,000 barrels per day (MRPL_Phase3_Specs.pdf, Page 4)."
        mock_llm.invoke.return_value = mock_response

        test_graph = create_agent_graph(
            llm=mock_llm,
            retrieval_svc=mock_retrieval_svc,
        )

        state: AgentState = {
            "question": "What is the CDU design capacity?",
            "top_k": 5,
        }
        result = test_graph.invoke(state)

        assert result["grounded"] is True
        assert "300,000 barrels" in result["answer"]
        assert result["retrieved_chunks"] == 2
        # Verify deduplication: chunk1 and chunk2 are on the same page, so sources should have 1 entry
        assert len(result["sources"]) == 1
        assert result["sources"][0]["filename"] == "MRPL_Phase3_Specs.pdf"
        assert result["sources"][0]["page_number"] == 4
        assert result["sources"][0]["similarity_score"] == 0.9234
        # Verify LLM was invoked once
        mock_llm.invoke.assert_called_once()

    def test_llm_unreachable_error_handling(self):
        """When local LLM is down, agent returns informative error without crashing."""
        chunk = _make_sample_chunk()
        mock_retrieval_svc = MagicMock()
        mock_retrieval_svc.retrieve.return_value = RetrievalResult(
            query="test",
            top_k=5,
            chunks=[chunk],
            total_chunks_searched=10,
        )

        mock_llm = MagicMock()
        mock_llm.invoke.side_effect = ConnectionRefusedError("Connection refused by localhost:11434")

        test_graph = create_agent_graph(
            llm=mock_llm,
            retrieval_svc=mock_retrieval_svc,
        )

        result = test_graph.invoke({"question": "What is H2S limit?"})
        assert result["grounded"] is True
        assert "could not be reached" in result["answer"]


# ======================================================================
# 3. Prompt & Citation Formatting Tests
# ======================================================================

class TestPromptAndCitations:
    def test_build_grounded_prompt_structure(self):
        """Verify prompt adheres to sovereignty rules: /no_think, context injection, strict rules."""
        prompt = build_grounded_prompt(
            question="What is the flash point of diesel?",
            context="[Source 1: Diesel_Specs.pdf, Page 2]\nFlash point minimum is 66 C.",
        )
        assert prompt.startswith("/no_think")
        assert "Mangalore Refinery and Petrochemicals Limited" in prompt
        assert "RULES:" in prompt
        assert "Do NOT invent facts" in prompt
        assert "Flash point minimum is 66 C." in prompt
        assert "What is the flash point of diesel?" in prompt

    def test_build_sources_deduplication(self):
        """Verify chunks on identical (filename, page) are deduplicated into single citation."""
        c1 = _make_sample_chunk(chunk_id="1", filename="A.pdf", page_number=1, text="First snippet")
        c2 = _make_sample_chunk(chunk_id="2", filename="A.pdf", page_number=1, text="Second snippet on same page")
        c3 = _make_sample_chunk(chunk_id="3", filename="B.pdf", page_number=2, text="Different document")

        sources = build_sources([c1, c2, c3])
        assert len(sources) == 2
        assert sources[0]["filename"] == "A.pdf"
        assert sources[0]["page_number"] == 1
        assert sources[1]["filename"] == "B.pdf"
        assert sources[1]["page_number"] == 2


# ======================================================================
# 4. FastAPI Agent Endpoint Tests (/api/v1/agent/query)
# ======================================================================

class TestAgentFastAPIEndpoint:
    def test_query_endpoint_validation_empty_body(self):
        """Empty question field triggers HTTP 422 Unprocessable Entity."""
        resp = client.post("/api/v1/agent/query", json={"question": ""})
        assert resp.status_code == 422

    def test_query_endpoint_validation_top_k_bounds(self):
        """top_k out of range (0 or >20) triggers HTTP 422."""
        resp_low = client.post("/api/v1/agent/query", json={"question": "valid?", "top_k": 0})
        assert resp_low.status_code == 422

        resp_high = client.post("/api/v1/agent/query", json={"question": "valid?", "top_k": 25})
        assert resp_high.status_code == 422

    @patch("app.api.agent.agent_graph.invoke")
    def test_query_endpoint_success_grounded(self, mock_invoke):
        """POST /api/v1/agent/query returns properly structured AgentQueryResponse."""
        mock_invoke.return_value = {
            "question": "What is the H2S threshold?",
            "answer": "The H2S threshold is 10 ppm.",
            "grounded": True,
            "model": "qwen3:8b",
            "sources": [
                {
                    "filename": "Safety.pdf",
                    "page_number": 1,
                    "chunk_id": "c1",
                    "similarity_score": 0.8954,
                    "excerpt": "H2S threshold is 10 ppm...",
                }
            ],
            "retrieved_chunks": 1,
            "total_chunks_searched": 25,
        }

        resp = client.post(
            "/api/v1/agent/query",
            json={"question": "What is the H2S threshold?", "top_k": 3, "enable_specialist": False},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["question"] == "What is the H2S threshold?"
        assert data["answer"] == "The H2S threshold is 10 ppm."
        assert data["grounded"] is True
        assert data["model"] == "qwen3:8b"
        assert len(data["sources"]) == 1
        assert data["sources"][0]["filename"] == "Safety.pdf"
        assert data["sources"][0]["page_number"] == 1
        assert data["retrieved_chunks"] == 1
        assert data["total_chunks_searched"] == 25

    @patch("app.api.agent.agent_graph.invoke")
    def test_query_endpoint_no_context(self, mock_invoke):
        """POST /api/v1/agent/query returns grounded=False when no chunks found."""
        mock_invoke.return_value = {
            "question": "Unindexed query",
            "answer": NO_CONTEXT_ANSWER,
            "grounded": False,
            "model": "qwen3:8b",
            "sources": [],
            "retrieved_chunks": 0,
            "total_chunks_searched": 50,
        }

        resp = client.post(
            "/api/v1/agent/query",
            json={"question": "Unindexed query", "enable_specialist": False},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["grounded"] is False
        assert data["answer"] == NO_CONTEXT_ANSWER
        assert data["sources"] == []
        assert data["retrieved_chunks"] == 0


# ======================================================================
# 5. Live Integration Tests (marked @pytest.mark.integration)
# ======================================================================

@pytest.mark.integration
class TestAgentLiveIntegration:
    def test_live_agent_graph_invoke(self):
        """Test full live agent graph query against live Postgres and Ollama."""
        state: AgentState = {
            "question": "What are MRPL refinery safety requirements?",
            "top_k": 3,
        }
        result = agent_graph.invoke(state)
        assert "answer" in result
        assert isinstance(result["sources"], list)
        assert "grounded" in result
