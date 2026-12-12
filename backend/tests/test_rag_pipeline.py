"""
test_rag_pipeline.py - End-to-end RAG pipeline integration test

Tests:
  1. RetrievalService.retrieve() performs pgvector similarity search
  2. RAGService.answer() generates a grounded answer via Ollama (live)
  3. No-context fallback returns a polite not-found message
  4. RAG health endpoint is importable and reports correct shape

NOTE: Tests tagged @pytest.mark.integration require:
  - PostgreSQL running with pgvector, table initialized, at least one chunk stored
  - Ollama running with qwen3:8b model pulled
Run all:   pytest tests/test_rag_pipeline.py -v
Skip live: pytest tests/test_rag_pipeline.py -v -m "not integration"
"""

import pytest

# -----------------------------------------------------------------------
# Unit-level tests (no external dependencies)
# -----------------------------------------------------------------------

class TestRetrievalResult:
    def test_found_false_when_no_chunks(self):
        from app.rag.retrieval import RetrievalResult
        result = RetrievalResult(query="test", top_k=5, chunks=[], total_chunks_searched=0)
        assert not result.found

    def test_build_context_empty(self):
        from app.rag.retrieval import RetrievalResult
        result = RetrievalResult(query="test", top_k=5, chunks=[], total_chunks_searched=0)
        assert result.build_context() == ""

    def test_build_context_with_chunks(self):
        from app.rag.retrieval import RetrievalResult, RetrievedChunk
        chunk = RetrievedChunk(
            chunk_id="c1",
            filename="mrpl_report.pdf",
            page_number=3,
            chunk_index=0,
            text="MRPL refinery has a capacity of 15 MMTPA.",
            similarity_score=0.92,
            metadata={},
        )
        result = RetrievalResult(query="capacity", top_k=1, chunks=[chunk], total_chunks_searched=100)
        ctx = result.build_context()
        assert "[Source 1: mrpl_report.pdf, Page 3]" in ctx
        assert "15 MMTPA" in ctx

    def test_citation_format(self):
        from app.rag.retrieval import RetrievedChunk
        chunk = RetrievedChunk(
            chunk_id="c1",
            filename="annual_report.pdf",
            page_number=7,
            chunk_index=2,
            text="Some text",
            similarity_score=0.85,
            metadata={},
        )
        assert chunk.citation == "annual_report.pdf, Page 7"

    def test_retrieval_service_empty_vector(self):
        from app.rag.retrieval import RetrievalService
        svc = RetrievalService()
        result = svc.retrieve(query_vector=[], query="test")
        assert not result.found
        assert result.chunks == []

    def test_retrieval_service_zero_vector(self):
        from app.rag.retrieval import RetrievalService
        svc = RetrievalService()
        zero_vec = [0.0] * 384
        result = svc.retrieve(query_vector=zero_vec, query="test")
        assert not result.found


class TestRAGServiceUnit:
    def test_empty_question_returns_polite_response(self):
        from app.services.rag_service import RAGService
        svc = RAGService()
        answer = svc.answer(question="")
        assert "valid question" in answer.answer.lower()
        assert not answer.grounded

    def test_whitespace_question_returns_polite_response(self):
        from app.services.rag_service import RAGService
        svc = RAGService()
        answer = svc.answer(question="   ")
        assert "valid question" in answer.answer.lower()
        assert not answer.grounded

    def test_build_sources_deduplication(self):
        from app.rag.retrieval import RetrievedChunk
        from app.services.rag_service import RAGService
        chunks = [
            RetrievedChunk("c1", "doc.pdf", 1, 0, "text a", 0.9, {}),
            RetrievedChunk("c2", "doc.pdf", 1, 1, "text b", 0.85, {}),  # same page — deduplicated
            RetrievedChunk("c3", "doc.pdf", 2, 2, "text c", 0.80, {}),
        ]
        sources = RAGService._build_sources(chunks)
        assert len(sources) == 2
        assert sources[0]["page_number"] == 1
        assert sources[1]["page_number"] == 2

    def test_rag_answer_has_answer_property(self):
        from app.services.rag_service import RAGAnswer
        ans = RAGAnswer(
            question="q", answer="Some answer", grounded=True,
            model="qwen3:8b", sources=[], retrieved_chunks=2,
            total_chunks_searched=50,
        )
        assert ans.has_answer

    def test_rag_answer_not_grounded(self):
        from app.services.rag_service import RAGAnswer
        ans = RAGAnswer(
            question="q", answer="Not found", grounded=False,
            model="qwen3:8b", sources=[], retrieved_chunks=0,
            total_chunks_searched=10,
        )
        assert not ans.has_answer


# -----------------------------------------------------------------------
# Integration tests (require running Postgres + Ollama)
# -----------------------------------------------------------------------

@pytest.mark.integration
class TestRetrievalIntegration:
    """Requires Postgres + pgvector with indexed chunks."""

    def test_pgvector_connection(self):
        from app.rag.vector_store import vector_store_service
        assert vector_store_service.check_connection(), "pgvector connection must be alive"

    def test_retrieve_returns_result(self):
        from app.rag.embeddings import embedding_service
        from app.rag.retrieval import retrieval_service
        query = "refinery capacity production"
        vec = embedding_service.embed_query(query)
        result = retrieval_service.retrieve(query_vector=vec, top_k=3, query=query)
        # Just verify shape — may return 0 if DB is empty
        assert isinstance(result.chunks, list)
        assert result.total_chunks_searched >= 0


@pytest.mark.integration
class TestRAGPipelineIntegration:
    """Full pipeline test: embed -> retrieve -> generate. Requires Postgres + Ollama."""

    def test_full_pipeline_answer(self):
        from app.services.rag_service import rag_service
        answer = rag_service.answer(
            question="What is the refining capacity of MRPL?",
            top_k=5,
            similarity_threshold=0.10,
        )
        # The model must respond (even if not grounded due to empty DB)
        assert isinstance(answer.answer, str)
        assert len(answer.answer) > 0
        print(f"\n[RAG Answer]\n{answer.answer}")
        print(f"[Sources] {answer.sources}")
        print(f"[Grounded] {answer.grounded} | Retrieved: {answer.retrieved_chunks}/{answer.total_chunks_searched}")

    def test_no_context_fallback(self):
        """If no chunks match, should return explicit not-found message."""
        from app.services.rag_service import rag_service
        # Use a very high threshold to guarantee no chunks are returned
        answer = rag_service.answer(
            question="What is the molecular weight of xyzzy compound?",
            top_k=5,
            similarity_threshold=0.999,
        )
        assert not answer.grounded
        assert "not find" in answer.answer.lower() or "not found" in answer.answer.lower()
