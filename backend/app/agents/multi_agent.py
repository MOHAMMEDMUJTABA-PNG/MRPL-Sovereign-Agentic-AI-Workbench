"""
multi_agent.py - MRPL Sovereign Specialized Multi-Agent LangGraph Architecture (Milestone 6C)

Implements an intelligent multi-agent StateGraph orchestration workflow with domain specialists:
  1. Process Safety Agent:
     - Scope: OSHA 1910, MRPL safety standards, chemical exposure (H2S, CO, benzene, LEL),
              permit-to-work (Hot Work, Confined Space), LOTO, emergency evacuation protocols.
     - Strict life safety prompt grounding.
  2. Machinery Diagnostics Agent:
     - Scope: Rotating and static machinery, ISO 10816-3 vibration severity zones,
              bearing defect harmonics (BPFO, BPFI, BSF, FTF), pump cavitation, shaft unbalance.
     - Strict mechanical manual & vibration standard grounding.
  3. DCS Setpoint Advisory Agent:
     - Scope: Distillation column delta-P, tray hydraulics, reflux ratios, tower temperatures,
              compressor anti-surge limits, mass-energy balance optimization.
     - STRICT MANDATE: Recommendations are ADVISORY ONLY. Direct DCS control execution is prohibited.
  4. Sovereign Refinery Agent (General Fallback):
     - Scope: General refinery engineering questions, plant documentation, unclassified queries.

All specialists reuse the air-gapped hybrid retrieval service (BM25 + pgvector RRF),
local Ollama (Qwen 3 8B), and the deterministic hallucination guard.
"""

import logging
import re
from typing import Any, Callable, Dict, List, Optional, Tuple, TypedDict

from langchain_core.messages import HumanMessage
from langchain_ollama import ChatOllama
from langgraph.graph import END, START, StateGraph

from app.core.config import Settings, settings
from app.rag.embeddings import EmbeddingService, embedding_service
from app.rag.hybrid import HybridRetrievalService, hybrid_retrieval_service
from app.rag.retrieval import RetrievalResult, RetrievedChunk

logger = logging.getLogger(__name__)

NO_CONTEXT_ANSWER = (
    "I could not find relevant information in the uploaded documents to answer this question. "
    "Please ensure the relevant documents have been uploaded and indexed, or rephrase your question."
)

DCS_ADVISORY_DISCLAIMER = (
    "ADVISORY ONLY: Recommendations provided by the DCS Setpoint Advisory Agent are for "
    "engineering review and panel operator consideration only. Direct DCS control execution "
    "is strictly prohibited. All proposed adjustments must be verified against current unit charge."
)


# ==============================================================================
# 1. State Schema & Helper Functions
# ==============================================================================

class MultiAgentState(TypedDict, total=False):
    """LangGraph state schema for MRPL Specialized Multi-Agent architecture."""
    question: str
    top_k: int
    filename_filter: Optional[str]
    similarity_threshold: float
    temperature: float
    preferred_agent: Optional[str]
    selected_agent: str
    agent_name: str
    routing_confidence: float
    routing_reason: str
    query_vector: Optional[List[float]]
    retrieval_result: Optional[RetrievalResult]
    context: str
    answer: str
    sources: List[Dict[str, Any]]
    retrieved_chunks: int
    total_chunks_searched: int
    grounded: bool
    model: str
    advisory_disclaimer: Optional[str]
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


# ==============================================================================
# 2. Intelligent Router / Supervisor Classifier
# ==============================================================================

SAFETY_KEYWORDS = [
    r"\bh2s\b", r"\bhydrogen sulfide\b", r"\btoxic\b", r"\bgas\b", r"\bsafety\b",
    r"\bosha\b", r"\bhse\b", r"\bhazard\b", r"\bexposure\b", r"\bpel\b", r"\bstel\b",
    r"\bidlh\b", r"\bevacuation\b", r"\bhorn\b", r"\balarm\b", r"\bpermit\b",
    r"\bhot work\b", r"\bconfined space\b", r"\bloto\b", r"\blockout\b", r"\btagout\b",
    r"\bscba\b", r"\bppe\b", r"\bfire\b", r"\bexplosion\b", r"\bflammable\b",
    r"\blel\b", r"\bacid\b", r"\bflare\b", r"\bco\b", r"\bbenzene\b", r"\bso2\b",
    r"\bmsds\b", r"\brescue\b", r"\bbreathing apparatus\b", r"\bair pack\b"
]

MACHINERY_KEYWORDS = [
    r"\bvibration\b", r"\bbearing\b", r"\biso 10816\b", r"\bpump\b", r"\bturbine\b",
    r"\bcompressor\b", r"\bmotor\b", r"\bfft\b", r"\bvelocity rms\b", r"\brms\b",
    r"\bbpfo\b", r"\bbpfi\b", r"\bbsf\b", r"\bftf\b", r"\bmisalignment\b",
    r"\bunbalance\b", r"\bcavitation\b", r"\boverhaul\b", r"\blubrication\b",
    r"\bspalling\b", r"\bskf\b", r"\bwear\b", r"\bacoustic\b", r"\bthermal\b",
    r"\bflir\b", r"\brotating\b", r"\bmechanical seal\b", r"\bcoupling\b",
    r"\bimpeller\b", r"\bjournal\b", r"\brpm\b", r"\bharmonic\b", r"\bweibull\b"
]

DCS_KEYWORDS = [
    r"\bdcs\b", r"\bsetpoint\b", r"\bset-point\b", r"\bcolumn\b", r"\btower\b",
    r"\btray\b", r"\bdelta-p\b", r"\bdelta p\b", r"\bdifferential pressure\b",
    r"\breflux\b", r"\breflux ratio\b", r"\bflooding\b", r"\bweeping\b",
    r"\breboiler\b", r"\bsurge\b", r"\banti-surge\b", r"\bpressure drop\b",
    r"\bcontroller\b", r"\bflow control\b", r"\btemperature control\b",
    r"\bcascade\b", r"\bloop\b", r"\bdistillation\b", r"\bthroughput\b",
    r"\bvalves?\b", r"\btransmitters?\b", r"\bhysys\b", r"\bmass balance\b",
    r"\bboilup\b", r"\bcondenser\b"
]


def classify_and_route_query(
    question: str,
    preferred_agent: Optional[str] = None,
) -> Tuple[str, str, float, str]:
    """
    Intelligent supervisor classifier that analyzes engineering queries and routes
    to the designated domain specialist:
      - 'process_safety' -> Process Safety Agent
      - 'machinery_diagnostics' -> Machinery Diagnostics Agent
      - 'dcs_advisory' -> DCS Setpoint Advisory Agent
      - 'general_refinery' -> Sovereign Refinery Agent

    Returns:
        (agent_id, agent_name, confidence, reason)
    """
    if preferred_agent:
        clean_pref = preferred_agent.lower().strip()
        if clean_pref in ("process_safety", "safety", "agent-safety"):
            return (
                "process_safety",
                "Process Safety Agent",
                1.0,
                "Operator explicit routing override to Process Safety Agent.",
            )
        if clean_pref in ("machinery_diagnostics", "machinery", "diagnostics", "agent-maint", "agent-diag"):
            return (
                "machinery_diagnostics",
                "Machinery Diagnostics Agent",
                1.0,
                "Operator explicit routing override to Machinery Diagnostics Agent.",
            )
        if clean_pref in ("dcs_advisory", "dcs", "operations", "agent-ops"):
            return (
                "dcs_advisory",
                "DCS Setpoint Advisory Agent",
                1.0,
                "Operator explicit routing override to DCS Setpoint Advisory Agent.",
            )

    q_lower = question.lower()

    # Count pattern matches
    safety_matches = [kw for kw in SAFETY_KEYWORDS if re.search(kw, q_lower)]
    machinery_matches = [kw for kw in MACHINERY_KEYWORDS if re.search(kw, q_lower)]
    dcs_matches = [kw for kw in DCS_KEYWORDS if re.search(kw, q_lower)]

    scores = {
        "process_safety": len(safety_matches),
        "machinery_diagnostics": len(machinery_matches),
        "dcs_advisory": len(dcs_matches),
    }

    max_score = max(scores.values())

    if max_score == 0:
        return (
            "general_refinery",
            "Sovereign Refinery Agent",
            0.65,
            "General refinery query routed to Sovereign Refinery Agent fallback.",
        )

    # Determine highest-scoring domain
    if scores["process_safety"] == max_score and scores["process_safety"] > scores["machinery_diagnostics"] and scores["process_safety"] > scores["dcs_advisory"]:
        conf = min(0.98, 0.70 + 0.08 * max_score)
        matched_terms = ", ".join(m.strip(r"\b") for m in safety_matches[:3])
        return (
            "process_safety",
            "Process Safety Agent",
            conf,
            f"Classified under Process Safety domain based on matches: {matched_terms}.",
        )

    if scores["machinery_diagnostics"] == max_score and scores["machinery_diagnostics"] > scores["dcs_advisory"]:
        conf = min(0.98, 0.70 + 0.08 * max_score)
        matched_terms = ", ".join(m.strip(r"\b") for m in machinery_matches[:3])
        return (
            "machinery_diagnostics",
            "Machinery Diagnostics Agent",
            conf,
            f"Classified under Machinery Diagnostics domain based on matches: {matched_terms}.",
        )

    if scores["dcs_advisory"] == max_score:
        conf = min(0.98, 0.70 + 0.08 * max_score)
        matched_terms = ", ".join(m.strip(r"\b") for m in dcs_matches[:3])
        return (
            "dcs_advisory",
            "DCS Setpoint Advisory Agent",
            conf,
            f"Classified under DCS Setpoint Advisory domain based on matches: {matched_terms}.",
        )

    # Fallback to safety if tie occurs involving safety, otherwise machinery
    if scores["process_safety"] == max_score:
        return (
            "process_safety",
            "Process Safety Agent",
            0.80,
            "Multi-domain query prioritized for Process Safety Agent.",
        )
    return (
        "machinery_diagnostics",
        "Machinery Diagnostics Agent",
        0.80,
        "Multi-domain query routed to Machinery Diagnostics Agent.",
    )


# ==============================================================================
# 3. Specialist Prompt Construction Engines
# ==============================================================================

def build_process_safety_prompt(question: str, context: str) -> str:
    """Prompt for the Process Safety Specialist."""
    return (
        "/no_think\n"
        "You are the senior PROCESS SAFETY AGENT for Mangalore Refinery and Petrochemicals Limited (MRPL).\n"
        "Your core duty is life safety, OSHA compliance, hazardous gas containment, and emergency response.\n\n"
        "STRICT OPERATIONAL RULES:\n"
        "1. Answer ONLY using the provided verified document excerpts below.\n"
        "2. If the context does NOT contain enough information, state clearly: 'The verified MRPL safety documents do not contain sufficient information to answer this question.'\n"
        "3. NEVER invent or assume chemical exposure limits (PEL/STEL/IDLH), explosive limits (LEL), or permit requirements.\n"
        "4. Always cite specific safety manuals, standards, and page numbers.\n"
        "5. If an exposure threshold or hazardous condition is exceeded in the context, explicitly highlight the mandatory emergency safety action (e.g. evacuation, SCBA, permit freeze).\n"
        "6. Be direct, authoritative, and concise.\n\n"
        "---\n"
        f"VERIFIED SAFETY CONTEXT:\n{context}\n"
        "---\n\n"
        f"SAFETY INQUIRY: {question}\n\n"
        "SAFETY DIRECTIVE & ANSWER:"
    ).strip()


def build_machinery_diagnostics_prompt(question: str, context: str) -> str:
    """Prompt for the Machinery Diagnostics Specialist."""
    return (
        "/no_think\n"
        "You are the principal MACHINERY DIAGNOSTICS AGENT for Mangalore Refinery and Petrochemicals Limited (MRPL).\n"
        "You specialize in rotating equipment health, ISO 10816 vibration severity, SKF bearing harmonics, and overhaul procedures.\n\n"
        "STRICT OPERATIONAL RULES:\n"
        "1. Answer ONLY using the provided verified document excerpts below.\n"
        "2. If the context does NOT contain enough information, state clearly: 'The verified MRPL equipment manuals do not contain sufficient diagnostic information to answer this question.'\n"
        "3. NEVER invent vibration velocity values (mm/s RMS), bearing defect multipliers (BPFO/BPFI), or equipment overhaul steps.\n"
        "4. Always correlate findings with ISO 10816-3 zones or OEM equipment manuals with exact page attribution.\n"
        "5. Cite the source document filename and page numbers for every technical assertion.\n"
        "6. Be concise, technical, and grounded.\n\n"
        "---\n"
        f"VERIFIED MACHINERY CONTEXT:\n{context}\n"
        "---\n\n"
        f"DIAGNOSTIC INQUIRY: {question}\n\n"
        "DIAGNOSTIC ASSESSMENT & ANSWER:"
    ).strip()


def build_dcs_advisory_prompt(question: str, context: str) -> str:
    """Prompt for the DCS Setpoint Advisory Specialist (strictly advisory)."""
    return (
        "/no_think\n"
        "You are the DCS SETPOINT ADVISORY AGENT for Mangalore Refinery and Petrochemicals Limited (MRPL).\n"
        "You provide setpoint optimization, distillation column hydraulic analysis, and anti-surge guidance.\n\n"
        "CRITICAL MANDATORY CONSTRAINT:\n"
        "YOUR RECOMMENDATIONS ARE STRICTLY ADVISORY. YOU MUST NOT DIRECTLY EXECUTE DCS CONTROL ACTIONS.\n"
        "All proposed setpoint trims, reflux cuts, or loop adjustments require panel operator sign-off and engineering validation.\n\n"
        "STRICT OPERATIONAL RULES:\n"
        "1. Answer ONLY using the provided verified document excerpts below.\n"
        "2. If the context does NOT contain enough information, state clearly: 'The verified MRPL operational manuals do not contain sufficient data to formulate setpoint guidance.'\n"
        "3. NEVER invent controller loop tags, baseline setpoints, or column differential pressure limits.\n"
        "4. Always cite specific operating manuals, P&IDs, and page numbers.\n"
        "5. Explicitly label recommendations as 'ADVISORY GUIDANCE' for panel operator review.\n\n"
        "---\n"
        f"VERIFIED PROCESS CONTEXT:\n{context}\n"
        "---\n\n"
        f"DCS OPTIMIZATION INQUIRY: {question}\n\n"
        "ADVISORY GUIDANCE & ANSWER:"
    ).strip()


def build_general_refinery_prompt(question: str, context: str) -> str:
    """Prompt for General Sovereign Refinery Agent fallback."""
    return (
        "/no_think\n"
        "You are the SOVEREIGN REFINERY ASSISTANT for Mangalore Refinery and Petrochemicals Limited (MRPL).\n"
        "You answer plant technical questions strictly using the provided document excerpts.\n\n"
        "RULES:\n"
        "- Answer ONLY from the provided context below.\n"
        "- If the context does not contain enough information, state so clearly.\n"
        "- Do NOT invent facts, figures, or sources.\n"
        "- Cite source filenames and page numbers for all technical assertions.\n"
        "- Be concise and factual.\n\n"
        "---\n"
        f"DOCUMENT CONTEXT:\n{context}\n"
        "---\n\n"
        f"QUESTION: {question}\n\n"
        "ANSWER:"
    ).strip()


# ==============================================================================
# 4. Multi-Agent StateGraph Construction
# ==============================================================================

def create_multi_agent_graph(
    llm: Optional[Any] = None,
    embed_svc: Optional[EmbeddingService] = None,
    retrieval_svc: Optional[HybridRetrievalService] = None,
    app_settings: Optional[Settings] = None,
) -> Any:
    """
    Construct and compile the LangGraph StateGraph for the MRPL Specialized Multi-Agent Fleet.

    Workflow:
      1. receive_and_validate: validates question.
      2. classify_and_route: Supervisor classifier selects specialist.
      3. retrieve_context: Hybrid RRF retrieval (BM25 + pgvector).
      4. Hallucination guard routing:
         - 0 chunks found -> no_context_fallback (deterministic guard)
         - Chunks found -> Route to selected specialist node:
           * generate_process_safety_answer
           * generate_machinery_diagnostics_answer
           * generate_dcs_advisory_answer
           * generate_general_answer
      5. format_response: aggregates answer, citations, specialist metadata, and disclaimer.
    """
    cfg = app_settings or settings
    embedding_svc = embed_svc or embedding_service
    retrieval_service_inst = retrieval_svc or hybrid_retrieval_service
    model_name = getattr(cfg, "OLLAMA_MODEL", "qwen3:8b")
    ollama_url = getattr(cfg, "OLLAMA_URL", "http://127.0.0.1:11434")

    # ------------------------------------------------------------------
    # Node Definitions
    # ------------------------------------------------------------------

    def receive_and_validate(state: MultiAgentState) -> Dict[str, Any]:
        """Validate question input and ensure non-empty query."""
        question = state.get("question", "")
        if not question or not question.strip():
            logger.warning("Multi-agent graph received empty question.")
            return {
                "answer": "Please provide a valid engineering question.",
                "grounded": False,
                "sources": [],
                "retrieved_chunks": 0,
                "total_chunks_searched": 0,
                "selected_agent": "general_refinery",
                "agent_name": "Sovereign Refinery Agent",
                "model": model_name,
                "error": "EMPTY_QUESTION",
            }

        return {
            "top_k": state.get("top_k", 5),
            "similarity_threshold": state.get("similarity_threshold", 0.15),
            "temperature": state.get("temperature", 0.2),
            "preferred_agent": state.get("preferred_agent"),
            "model": model_name,
            "error": None,
        }

    def classify_and_route(state: MultiAgentState) -> Dict[str, Any]:
        """Intelligent supervisor node determining domain specialist."""
        question = state.get("question", "")
        pref = state.get("preferred_agent")

        agent_id, agent_name, conf, reason = classify_and_route_query(question, pref)
        logger.info(f"Supervisor routed query to '{agent_name}' ({agent_id}) with confidence {conf:.2f}: {reason}")

        try:
            query_vector = embedding_svc.embed_query(question)
        except Exception as err:
            logger.error(f"Embedding failed in multi-agent router: {err}", exc_info=True)
            return {
                "selected_agent": agent_id,
                "agent_name": agent_name,
                "routing_confidence": conf,
                "routing_reason": reason,
                "error": f"EMBEDDING_FAILED: {err}",
            }

        return {
            "selected_agent": agent_id,
            "agent_name": agent_name,
            "routing_confidence": conf,
            "routing_reason": reason,
            "query_vector": query_vector,
        }

    def retrieve_context(state: MultiAgentState) -> Dict[str, Any]:
        """Execute hybrid BM25 + pgvector retrieval."""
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
            logger.error(f"Hybrid retrieval failed: {err}", exc_info=True)
            return {
                "retrieval_result": None,
                "retrieved_chunks": 0,
                "total_chunks_searched": 0,
                "error": f"RETRIEVAL_FAILED: {err}",
            }

    def no_context_fallback(state: MultiAgentState) -> Dict[str, Any]:
        """Deterministic hallucination guard when no relevant passages exist."""
        return {
            "answer": NO_CONTEXT_ANSWER,
            "grounded": False,
            "sources": [],
            "context": "",
            "advisory_disclaimer": None,
        }

    def _invoke_llm(prompt: str, temperature: float) -> str:
        """Helper to invoke local Ollama LLM."""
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
                    return "".join(str(p) for p in content).strip()
                return str(content).strip()
            return str(resp).strip()
        except Exception as err:
            logger.error(f"Local Ollama generation error: {err}", exc_info=True)
            return (
                f"The local language model ({model_name}) could not be reached. "
                f"Ensure Ollama is running locally at {ollama_url}. Error: {err}"
            )

    def generate_process_safety_answer(state: MultiAgentState) -> Dict[str, Any]:
        """Generate answer conditioned under Process Safety scope."""
        result: Optional[RetrievalResult] = state.get("retrieval_result")
        question = state.get("question", "")
        temperature = state.get("temperature", 0.2)

        context = result.build_context(max_chars=6000) if result else ""
        prompt = build_process_safety_prompt(question, context)
        sources = build_sources(result.chunks) if result else []
        answer_text = _invoke_llm(prompt, temperature)

        return {
            "answer": answer_text,
            "grounded": True,
            "sources": sources,
            "context": context,
            "advisory_disclaimer": None,
        }

    def generate_machinery_diagnostics_answer(state: MultiAgentState) -> Dict[str, Any]:
        """Generate answer conditioned under Machinery Diagnostics scope."""
        result: Optional[RetrievalResult] = state.get("retrieval_result")
        question = state.get("question", "")
        temperature = state.get("temperature", 0.2)

        context = result.build_context(max_chars=6000) if result else ""
        prompt = build_machinery_diagnostics_prompt(question, context)
        sources = build_sources(result.chunks) if result else []
        answer_text = _invoke_llm(prompt, temperature)

        return {
            "answer": answer_text,
            "grounded": True,
            "sources": sources,
            "context": context,
            "advisory_disclaimer": None,
        }

    def generate_dcs_advisory_answer(state: MultiAgentState) -> Dict[str, Any]:
        """Generate answer conditioned under DCS Setpoint Advisory scope (advisory only)."""
        result: Optional[RetrievalResult] = state.get("retrieval_result")
        question = state.get("question", "")
        temperature = state.get("temperature", 0.2)

        context = result.build_context(max_chars=6000) if result else ""
        prompt = build_dcs_advisory_prompt(question, context)
        sources = build_sources(result.chunks) if result else []
        answer_text = _invoke_llm(prompt, temperature)

        return {
            "answer": answer_text,
            "grounded": True,
            "sources": sources,
            "context": context,
            "advisory_disclaimer": DCS_ADVISORY_DISCLAIMER,
        }

    def generate_general_answer(state: MultiAgentState) -> Dict[str, Any]:
        """Generate answer for general refinery queries."""
        result: Optional[RetrievalResult] = state.get("retrieval_result")
        question = state.get("question", "")
        temperature = state.get("temperature", 0.2)

        context = result.build_context(max_chars=6000) if result else ""
        prompt = build_general_refinery_prompt(question, context)
        sources = build_sources(result.chunks) if result else []
        answer_text = _invoke_llm(prompt, temperature)

        return {
            "answer": answer_text,
            "grounded": True,
            "sources": sources,
            "context": context,
            "advisory_disclaimer": None,
        }

    def format_response(state: MultiAgentState) -> Dict[str, Any]:
        """Sanity check and final packaging of multi-agent state."""
        return {
            "question": state.get("question", ""),
            "answer": state.get("answer", NO_CONTEXT_ANSWER),
            "grounded": state.get("grounded", False),
            "selected_agent": state.get("selected_agent", "general_refinery"),
            "agent_name": state.get("agent_name", "Sovereign Refinery Agent"),
            "routing_confidence": state.get("routing_confidence", 0.0),
            "routing_reason": state.get("routing_reason", ""),
            "advisory_disclaimer": state.get("advisory_disclaimer"),
            "sources": state.get("sources", []),
            "retrieved_chunks": state.get("retrieved_chunks", 0),
            "total_chunks_searched": state.get("total_chunks_searched", 0),
            "model": state.get("model", model_name),
            "error": state.get("error"),
        }

    # ------------------------------------------------------------------
    # Routing Conditions
    # ------------------------------------------------------------------

    def route_after_validation(state: MultiAgentState) -> str:
        if state.get("error") == "EMPTY_QUESTION":
            return "format_response"
        return "classify_and_route"

    def route_after_retrieval(state: MultiAgentState) -> str:
        """Hallucination guard: if no chunks found, fallback immediately."""
        result: Optional[RetrievalResult] = state.get("retrieval_result")
        if not result or not result.found:
            return "no_context_fallback"

        selected = state.get("selected_agent", "general_refinery")
        if selected == "process_safety":
            return "generate_process_safety_answer"
        if selected == "machinery_diagnostics":
            return "generate_machinery_diagnostics_answer"
        if selected == "dcs_advisory":
            return "generate_dcs_advisory_answer"
        return "generate_general_answer"

    # ------------------------------------------------------------------
    # Graph Assembly
    # ------------------------------------------------------------------

    builder = StateGraph(MultiAgentState)

    builder.add_node("receive_and_validate", receive_and_validate)
    builder.add_node("classify_and_route", classify_and_route)
    builder.add_node("retrieve_context", retrieve_context)
    builder.add_node("no_context_fallback", no_context_fallback)
    builder.add_node("generate_process_safety_answer", generate_process_safety_answer)
    builder.add_node("generate_machinery_diagnostics_answer", generate_machinery_diagnostics_answer)
    builder.add_node("generate_dcs_advisory_answer", generate_dcs_advisory_answer)
    builder.add_node("generate_general_answer", generate_general_answer)
    builder.add_node("format_response", format_response)

    builder.add_edge(START, "receive_and_validate")
    builder.add_conditional_edges(
        "receive_and_validate",
        route_after_validation,
        {
            "classify_and_route": "classify_and_route",
            "format_response": "format_response",
        },
    )
    builder.add_edge("classify_and_route", "retrieve_context")
    builder.add_conditional_edges(
        "retrieve_context",
        route_after_retrieval,
        {
            "no_context_fallback": "no_context_fallback",
            "generate_process_safety_answer": "generate_process_safety_answer",
            "generate_machinery_diagnostics_answer": "generate_machinery_diagnostics_answer",
            "generate_dcs_advisory_answer": "generate_dcs_advisory_answer",
            "generate_general_answer": "generate_general_answer",
        },
    )

    builder.add_edge("no_context_fallback", "format_response")
    builder.add_edge("generate_process_safety_answer", "format_response")
    builder.add_edge("generate_machinery_diagnostics_answer", "format_response")
    builder.add_edge("generate_dcs_advisory_answer", "format_response")
    builder.add_edge("generate_general_answer", "format_response")
    builder.add_edge("format_response", END)

    return builder.compile()


# Module-level default compiled multi-agent graph singleton
multi_agent_graph = create_multi_agent_graph()
