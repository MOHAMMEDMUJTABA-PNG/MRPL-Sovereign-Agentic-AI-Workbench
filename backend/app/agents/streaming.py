"""
streaming.py - MRPL Sovereign AI Streaming Generation Engine

Provides Server-Sent Events (SSE) streaming for the LangGraph agent:
  - Reuses the existing LangGraph validation, embedding, retrieval, and hallucination guard.
  - Implements ThinkTagFilter to guarantee zero reasoning/chain-of-thought tokens are leaked.
  - Streams tokens asynchronously from local Ollama (Qwen 3 8B) with air-gapped timeouts.
  - Yields SSE events formatted for browser streaming consumers:
      event: token\ndata: {"token": "..."}\n\n
      event: metadata\ndata: {"grounded": true, "model": "qwen3:8b", "sources": [...], "done": true}\n\n
"""

import json
import logging
from typing import Any, AsyncGenerator, Dict, List, Optional

import httpx

from app.agents.graph import NO_CONTEXT_ANSWER, build_grounded_prompt, build_sources
from app.core.config import Settings, settings
from app.rag.embeddings import EmbeddingService, embedding_service
from app.rag.retrieval import RetrievalResult, RetrievalService, retrieval_service

logger = logging.getLogger(__name__)


class ThinkTagFilter:
    """
    Stream filter state machine that removes <think>...</think> and <thought>...</thought>
    reasoning blocks from token streams.

    Guarantees:
      1. Zero reasoning tokens are emitted.
      2. Handles tag fragments split across token boundaries (e.g. '<th' + 'ink>').
      3. Strips any leading whitespace after the closing tag.
    """

    START_TAGS = ["<think>", "<thought>"]
    END_TAGS = ["</think>", "</thought>"]

    def __init__(self):
        self.in_think = False
        self.buffer = ""
        self.strip_after_think = False

    def process_token(self, token: str) -> List[str]:
        """
        Ingest a single token chunk and return zero or more sanitized tokens to emit.
        """
        output: List[str] = []
        self.buffer += token

        while self.buffer:
            if not self.in_think:
                # If we just exited a think block, strip all leading whitespace
                if self.strip_after_think:
                    self.buffer = self.buffer.lstrip("\r\n \t")
                    if self.buffer:
                        self.strip_after_think = False
                    else:
                        # Entire token was whitespace after think tag; drop and return
                        break

                # Check if buffer starts with or contains any start tag
                tag_found = False
                for start_tag in self.START_TAGS:
                    idx = self.buffer.find(start_tag)
                    if idx != -1:
                        # Everything before the start tag is valid content
                        prefix = self.buffer[:idx]
                        if prefix:
                            output.append(prefix)
                        self.buffer = self.buffer[idx + len(start_tag):]
                        self.in_think = True
                        tag_found = True
                        break

                if tag_found:
                    continue

                # Check if buffer ends with a partial start tag (e.g. '<', '<th', '<think')
                has_partial = False
                for start_tag in self.START_TAGS:
                    for i in range(1, len(start_tag)):
                        if self.buffer.endswith(start_tag[:i]):
                            # Hold the partial tag in buffer, emit the safe prefix
                            safe_len = len(self.buffer) - i
                            if safe_len > 0:
                                output.append(self.buffer[:safe_len])
                                self.buffer = self.buffer[safe_len:]
                            has_partial = True
                            break
                    if has_partial:
                        break

                if not has_partial:
                    output.append(self.buffer)
                    self.buffer = ""
                break

            else:
                # Currently inside a thinking block; look for end tag
                tag_found = False
                for end_tag in self.END_TAGS:
                    idx = self.buffer.find(end_tag)
                    if idx != -1:
                        # Found end tag; discard everything up to and including end tag
                        self.buffer = self.buffer[idx + len(end_tag):]
                        self.in_think = False
                        self.strip_after_think = True
                        tag_found = True
                        break

                if tag_found:
                    continue

                # Check if buffer ends with a partial end tag
                has_partial = False
                for end_tag in self.END_TAGS:
                    for i in range(1, len(end_tag)):
                        if self.buffer.endswith(end_tag[:i]):
                            has_partial = True
                            break
                    if has_partial:
                        break

                if not has_partial:
                    # All current buffer is thinking text; discard
                    self.buffer = ""
                break

        return output


    def flush(self) -> List[str]:
        """Flush any remaining non-thinking tokens in the buffer at stream end."""
        output = []
        if not self.in_think and self.buffer:
            output.append(self.buffer)
            self.buffer = ""
        return output


def format_sse(event_type: str, data: Dict[str, Any]) -> str:
    """Format SSE payload."""
    return f"event: {event_type}\ndata: {json.dumps(data)}\n\n"


async def stream_agent_query(
    question: str,
    top_k: int = 5,
    filename_filter: Optional[str] = None,
    similarity_threshold: float = 0.15,
    temperature: float = 0.2,
    embed_svc: Optional[EmbeddingService] = None,
    retrieval_svc: Optional[RetrievalService] = None,
    app_settings: Optional[Settings] = None,
) -> AsyncGenerator[str, None]:
    """
    Asynchronous generator executing the grounded LangGraph agent flow and streaming
    tokens progressively via Server-Sent Events (SSE).

    Flow:
      1. Validate question.
      2. Compute query embedding.
      3. Retrieve relevant chunks via pgvector.
      4. Hallucination Guard:
         - If no chunks found: stream NO_CONTEXT_ANSWER tokens, then metadata with grounded=False.
         - If chunks found: stream grounded tokens from Ollama qwen3:8b, filter thinking tags,
           then metadata with grounded=True and citations.
    """
    cfg = app_settings or settings
    embedding_svc = embed_svc or embedding_service
    retrieval_service_inst = retrieval_svc or retrieval_service
    model_name = getattr(cfg, "OLLAMA_MODEL", "qwen3:8b")
    ollama_url = getattr(cfg, "OLLAMA_URL", "http://127.0.0.1:11434")

    # Step 1: Validation
    if not question or not question.strip():
        yield format_sse("token", {"token": "Please provide a valid question."})
        yield format_sse("metadata", {
            "question": question,
            "grounded": False,
            "model": model_name,
            "sources": [],
            "retrieved_chunks": 0,
            "total_chunks_searched": 0,
            "done": True,
            "error": "EMPTY_QUESTION",
        })
        return

    # Step 2: Embedding
    try:
        query_vector = embedding_svc.embed_query(question)
    except Exception as err:
        logger.error(f"Streaming query embedding failed: {err}", exc_info=True)
        yield format_sse("error", {"message": f"Query embedding failed: {err}"})
        yield format_sse("metadata", {
            "question": question,
            "grounded": False,
            "model": model_name,
            "sources": [],
            "retrieved_chunks": 0,
            "total_chunks_searched": 0,
            "done": True,
            "error": str(err),
        })
        return

    # Step 3: Retrieval
    try:
        retrieval_result: RetrievalResult = retrieval_service_inst.retrieve(
            query_vector=query_vector,
            top_k=top_k,
            filename_filter=filename_filter,
            similarity_threshold=similarity_threshold,
            query=question,
        )
    except Exception as err:
        logger.error(f"Streaming retrieval failed: {err}", exc_info=True)
        yield format_sse("error", {"message": f"Retrieval error: {err}"})
        yield format_sse("metadata", {
            "question": question,
            "grounded": False,
            "model": model_name,
            "sources": [],
            "retrieved_chunks": 0,
            "total_chunks_searched": 0,
            "done": True,
            "error": str(err),
        })
        return

    # Step 4: Hallucination Guard Check
    if not retrieval_result.found:
        logger.info(f"Streaming hallucination guard triggered: 0 chunks found for query '{question[:40]}'")
        # Stream the deterministic refusal answer in short chunks to simulate progressive output
        words = NO_CONTEXT_ANSWER.split(" ")
        for i, word in enumerate(words):
            chunk = word if i == 0 else " " + word
            yield format_sse("token", {"token": chunk})

        yield format_sse("metadata", {
            "question": question,
            "grounded": False,
            "model": model_name,
            "sources": [],
            "retrieved_chunks": 0,
            "total_chunks_searched": retrieval_result.total_chunks_searched,
            "done": True,
        })
        return

    # Step 5: Grounded Generation with Ollama Streaming
    context = retrieval_result.build_context(max_chars=6000)
    prompt = build_grounded_prompt(question=question, context=context)
    sources = build_sources(retrieval_result.chunks)

    ollama_endpoint = f"{ollama_url.rstrip('/')}/api/generate"
    payload = {
        "model": model_name,
        "prompt": prompt,
        "stream": True,
        "options": {
            "temperature": temperature,
            "num_predict": 1024,
        },
    }

    think_filter = ThinkTagFilter()
    full_answer_parts: List[str] = []

    try:
        async with httpx.AsyncClient(timeout=180.0) as client:
            async with client.stream("POST", ollama_endpoint, json=payload) as response:
                if response.status_code != 200:
                    error_body = await response.aread()
                    error_msg = f"Ollama HTTP {response.status_code}: {error_body.decode(errors='replace')}"
                    logger.error(error_msg)
                    yield format_sse("error", {"message": error_msg})
                    yield format_sse("metadata", {
                        "question": question,
                        "grounded": False,
                        "model": model_name,
                        "sources": sources,
                        "retrieved_chunks": len(retrieval_result.chunks),
                        "total_chunks_searched": retrieval_result.total_chunks_searched,
                        "done": True,
                        "error": error_msg,
                    })
                    return

                async for line in response.aiter_lines():
                    if not line or not line.strip():
                        continue
                    try:
                        chunk_data = json.loads(line)
                    except json.JSONDecodeError:
                        continue

                    raw_token = chunk_data.get("response", "")
                    if raw_token:
                        clean_tokens = think_filter.process_token(raw_token)
                        for token in clean_tokens:
                            full_answer_parts.append(token)
                            yield format_sse("token", {"token": token})

                    if chunk_data.get("done", False):
                        break

                # Flush any remaining buffer in think filter
                remaining = think_filter.flush()
                for token in remaining:
                    full_answer_parts.append(token)
                    yield format_sse("token", {"token": token})

    except httpx.TimeoutException:
        logger.error("Ollama streaming timed out.")
        timeout_msg = f"\n\n[Inference timeout from local Ollama after 180s.]"
        yield format_sse("token", {"token": timeout_msg})
    except Exception as err:
        logger.error(f"Streaming error calling Ollama: {err}", exc_info=True)
        err_msg = (
            f"\n\n[Local model {model_name} error at {ollama_url}: {err}]"
        )
        yield format_sse("token", {"token": err_msg})

    # Step 6: Final Metadata Event
    yield format_sse("metadata", {
        "question": question,
        "grounded": True,
        "model": model_name,
        "sources": sources,
        "retrieved_chunks": len(retrieval_result.chunks),
        "total_chunks_searched": retrieval_result.total_chunks_searched,
        "done": True,
    })
