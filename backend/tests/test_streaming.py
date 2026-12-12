"""
test_streaming.py - Unit and Integration Tests for SSE Streaming & ThinkTagFilter
"""

import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from app.agents.streaming import ThinkTagFilter, format_sse, stream_agent_query
from app.rag.retrieval import RetrievalResult, RetrievedChunk


# =====================================================================
# 1. ThinkTagFilter Unit Tests
# =====================================================================

class TestThinkTagFilter:
    def test_no_think_tags(self):
        filter = ThinkTagFilter()
        tokens = ["The ", "permissible ", "exposure ", "limit ", "is ", "10 ppm."]
        emitted = []
        for t in tokens:
            emitted.extend(filter.process_token(t))
        emitted.extend(filter.flush())
        assert "".join(emitted) == "The permissible exposure limit is 10 ppm."

    def test_single_token_complete_think(self):
        filter = ThinkTagFilter()
        raw = "<think>Let me calculate the safety envelope.</think>The PEL is 10 ppm."
        emitted = filter.process_token(raw)
        emitted.extend(filter.flush())
        assert "".join(emitted) == "The PEL is 10 ppm."

    def test_token_by_token_with_think(self):
        filter = ThinkTagFilter()
        stream = [
            "<think>",
            "Step 1: Check ",
            "refinery SOP. ",
            "Page 1 says 10 ppm.",
            "</think>",
            "\n\n",
            "The ",
            "permissible ",
            "limit is 10 ppm."
        ]
        emitted = []
        for token in stream:
            emitted.extend(filter.process_token(token))
        emitted.extend(filter.flush())
        result = "".join(emitted)
        assert "Step 1" not in result
        assert "Check refinery" not in result
        assert result == "The permissible limit is 10 ppm."

    def test_split_tag_across_token_boundaries(self):
        filter = ThinkTagFilter()
        stream = [
            "Intro: ",
            "<th",
            "ink>",
            "Hidden thinking process",
            "</th",
            "ink>",
            "Final Answer"
        ]
        emitted = []
        for token in stream:
            emitted.extend(filter.process_token(token))
        emitted.extend(filter.flush())
        result = "".join(emitted)
        assert "Hidden thinking" not in result
        assert result == "Intro: Final Answer"

    def test_thought_tag_variant(self):
        filter = ThinkTagFilter()
        raw = "<thought>Internal model monologue</thought>Verified answer."
        emitted = filter.process_token(raw)
        emitted.extend(filter.flush())
        assert "".join(emitted) == "Verified answer."


# =====================================================================
# 2. format_sse Helper Test
# =====================================================================

def test_format_sse():
    event = format_sse("token", {"token": "hello"})
    assert event.startswith("event: token\n")
    assert 'data: {"token": "hello"}\n\n' in event


# =====================================================================
# 3. stream_agent_query Generator Tests
# =====================================================================

def test_stream_agent_query_empty_question():
    import asyncio

    async def _run():
        events = []
        async for event in stream_agent_query(question="   "):
            events.append(event)
        return events

    events = asyncio.run(_run())
    full_output = "".join(events)
    assert "event: token" in full_output
    assert "Please provide a valid question." in full_output
    assert "event: metadata" in full_output
    assert '"grounded": false' in full_output


def test_stream_agent_query_hallucination_guard():
    import asyncio

    mock_retrieval_svc = MagicMock()
    mock_retrieval_svc.retrieve.return_value = RetrievalResult(
        query="Random ungrounded question",
        top_k=5,
        chunks=[],
        total_chunks_searched=12,
    )
    mock_embed_svc = MagicMock()
    mock_embed_svc.embed_query.return_value = [0.1] * 384

    async def _run():
        events = []
        async for event in stream_agent_query(
            question="What is the capital of Mars?",
            embed_svc=mock_embed_svc,
            retrieval_svc=mock_retrieval_svc,
        ):
            events.append(event)
        return events

    events = asyncio.run(_run())
    full_output = "".join(events)
    assert "event: token" in full_output
    tokens = [
        json.loads(line[len("data: "):])["token"]
        for line in full_output.split("\n")
        if line.startswith("data: ") and '"token"' in line
    ]
    reconstructed = "".join(tokens)
    assert "I could not find relevant information" in reconstructed
    assert "event: metadata" in full_output
    assert '"grounded": false' in full_output
    assert '"sources": []' in full_output


def test_stream_agent_query_grounded_mock():
    import asyncio

    chunk = RetrievedChunk(
        chunk_id="chk-1",
        filename="mrpl_sop.pdf",
        page_number=1,
        chunk_index=0,
        text="Permissible exposure limit for H2S is 10 ppm TWA.",
        similarity_score=0.88,
        metadata={},
    )
    mock_retrieval_svc = MagicMock()
    mock_retrieval_svc.retrieve.return_value = RetrievalResult(
        query="What is H2S limit?",
        top_k=5,
        chunks=[chunk],
        total_chunks_searched=5,
    )
    mock_embed_svc = MagicMock()
    mock_embed_svc.embed_query.return_value = [0.1] * 384


    mock_lines = [
        json.dumps({"response": "<think>Checking chunk...</think>The PEL "}),
        json.dumps({"response": "is 10 ppm."}),
        json.dumps({"response": "", "done": True}),
    ]

    class FakeAiterLines:
        async def __aiter__(self):
            for l in mock_lines:
                yield l

    class FakeStreamResponse:
        status_code = 200
        def aiter_lines(self):
            return FakeAiterLines()

    class FakeClient:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            pass
        def stream(self, method, url, **kwargs):
            class StreamCtx:
                async def __aenter__(self):
                    return FakeStreamResponse()
                async def __aexit__(self, *args):
                    pass
            return StreamCtx()

    async def _run():
        with patch("httpx.AsyncClient", return_value=FakeClient()):
            events = []
            async for event in stream_agent_query(
                question="What is H2S limit?",
                embed_svc=mock_embed_svc,
                retrieval_svc=mock_retrieval_svc,
            ):
                events.append(event)
            return events

    events = asyncio.run(_run())
    full_output = "".join(events)
    assert "Checking chunk" not in full_output
    assert "The PEL " in full_output
    assert "is 10 ppm." in full_output
    assert "event: metadata" in full_output
    assert '"grounded": true' in full_output
    assert "mrpl_sop.pdf" in full_output



# =====================================================================
# 4. FastAPI Endpoint Integration Test
# =====================================================================

def test_stream_endpoint_via_testclient():
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    # Test with empty query
    resp = client.post(
        "/api/v1/agent/query/stream",
        json={"question": "   "}
    )
    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers["content-type"]
    body = resp.text
    assert "event: token" in body
    assert "Please provide a valid question." in body
    assert "event: metadata" in body
