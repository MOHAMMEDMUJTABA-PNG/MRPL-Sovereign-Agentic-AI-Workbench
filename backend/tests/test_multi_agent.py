"""
test_multi_agent.py - Comprehensive Unit Tests for Milestone 6C:
Specialized Multi-Agent LangGraph Architecture (MRPL)

Covers:
  1. Intelligent routing / supervisor classifier (classify_and_route_query)
  2. Keyword lists (SAFETY_KEYWORDS, MACHINERY_KEYWORDS, DCS_KEYWORDS)
  3. Specialist prompt construction engines
  4. LangGraph StateGraph graph construction (create_multi_agent_graph) - unit-level
  5. Hallucination guard (no_context_fallback path)
  6. build_sources deduplication helper
  7. Multi-agent FastAPI endpoints (/api/v1/agent/query, /api/v1/agent/multi-query)
  8. DCS advisory disclaimer injection
  9. Preferred-agent explicit override routing
  10. General fallback (no keyword match) routing
"""

import pytest
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient

from app.main import app
from app.agents.multi_agent import (
    DCS_ADVISORY_DISCLAIMER,
    NO_CONTEXT_ANSWER,
    MultiAgentState,
    build_sources,
    classify_and_route_query,
    build_process_safety_prompt,
    build_machinery_diagnostics_prompt,
    build_dcs_advisory_prompt,
    build_general_refinery_prompt,
    create_multi_agent_graph,
    SAFETY_KEYWORDS,
    MACHINERY_KEYWORDS,
    DCS_KEYWORDS,
)
from app.rag.retrieval import RetrievedChunk

client = TestClient(app)


# ==============================================================================
# 1. Routing Classifier Unit Tests
# ==============================================================================

class TestClassifyAndRouteQuery:
    """Unit tests for the intelligent supervisor routing classifier."""

    # --- Process Safety routing ---

    def test_routes_h2s_to_process_safety(self):
        agent_id, agent_name, conf, reason = classify_and_route_query(
            "What is the IDLH limit for H2S in the plant?"
        )
        assert agent_id == "process_safety"
        assert agent_name == "Process Safety Agent"
        assert conf >= 0.70

    def test_routes_osha_to_process_safety(self):
        agent_id, agent_name, conf, reason = classify_and_route_query(
            "What are the OSHA PEL requirements for toxic gas exposure in confined space?"
        )
        assert agent_id == "process_safety"
        assert conf >= 0.70

    def test_routes_hot_work_permit_to_process_safety(self):
        agent_id, agent_name, conf, reason = classify_and_route_query(
            "What is the procedure for issuing a hot work permit in the flare area?"
        )
        assert agent_id == "process_safety"

    def test_routes_evacuation_to_process_safety(self):
        agent_id, agent_name, conf, reason = classify_and_route_query(
            "What are the emergency evacuation procedures and alarm sounding protocol?"
        )
        assert agent_id == "process_safety"

    def test_routes_loto_to_process_safety(self):
        agent_id, agent_name, conf, reason = classify_and_route_query(
            "What is the LOTO lockout tagout procedure for pump P-101?"
        )
        assert agent_id == "process_safety"

    def test_routes_benzene_exposure_to_process_safety(self):
        agent_id, agent_name, conf, reason = classify_and_route_query(
            "What is the permissible benzene exposure limit for an 8-hour shift?"
        )
        assert agent_id == "process_safety"

    # --- Machinery Diagnostics routing ---

    def test_routes_vibration_to_machinery_diagnostics(self):
        agent_id, agent_name, conf, reason = classify_and_route_query(
            "What is the ISO 10816 vibration zone for 8.5 mm/s RMS velocity?"
        )
        assert agent_id == "machinery_diagnostics"
        assert agent_name == "Machinery Diagnostics Agent"
        assert conf >= 0.70

    def test_routes_bearing_to_machinery_diagnostics(self):
        agent_id, agent_name, conf, reason = classify_and_route_query(
            "How to diagnose BPFO outer race bearing defect in pump P-101?"
        )
        assert agent_id == "machinery_diagnostics"

    def test_routes_fft_to_machinery_diagnostics(self):
        agent_id, agent_name, conf, reason = classify_and_route_query(
            "What is the dominant FFT frequency for a cavitation fault in a centrifugal pump?"
        )
        assert agent_id == "machinery_diagnostics"

    def test_routes_misalignment_to_machinery_diagnostics(self):
        agent_id, agent_name, conf, reason = classify_and_route_query(
            "How to identify shaft misalignment from vibration spectrum analysis?"
        )
        assert agent_id == "machinery_diagnostics"

    def test_routes_weibull_to_machinery_diagnostics(self):
        agent_id, agent_name, conf, reason = classify_and_route_query(
            "How do I calculate Weibull MTBF for the compressor K-102?"
        )
        assert agent_id == "machinery_diagnostics"

    def test_routes_rpm_harmonic_to_machinery_diagnostics(self):
        agent_id, agent_name, conf, reason = classify_and_route_query(
            "What RPM and harmonic components indicate rotor unbalance?"
        )
        assert agent_id == "machinery_diagnostics"

    # --- DCS Setpoint Advisory routing ---

    def test_routes_setpoint_to_dcs_advisory(self):
        agent_id, agent_name, conf, reason = classify_and_route_query(
            "What setpoint adjustments are needed for the crude distillation column to prevent flooding?"
        )
        assert agent_id == "dcs_advisory"
        assert agent_name == "DCS Setpoint Advisory Agent"
        assert conf >= 0.70

    def test_routes_reflux_to_dcs_advisory(self):
        agent_id, agent_name, conf, reason = classify_and_route_query(
            "What reflux ratio should be maintained to optimise column throughput?"
        )
        assert agent_id == "dcs_advisory"

    def test_routes_delta_p_to_dcs_advisory(self):
        agent_id, agent_name, conf, reason = classify_and_route_query(
            "Column C-101 differential pressure is rising — what DCS loop change is recommended?"
        )
        assert agent_id == "dcs_advisory"

    def test_routes_anti_surge_to_dcs_advisory(self):
        agent_id, agent_name, conf, reason = classify_and_route_query(
            "What is the compressor anti-surge controller setpoint for K-102?"
        )
        assert agent_id == "dcs_advisory"

    def test_routes_reboiler_to_dcs_advisory(self):
        agent_id, agent_name, conf, reason = classify_and_route_query(
            "How should we adjust the reboiler steam flow controller to stabilize the tower?"
        )
        assert agent_id == "dcs_advisory"

    def test_routes_distillation_to_dcs_advisory(self):
        agent_id, agent_name, conf, reason = classify_and_route_query(
            "What is the mass balance optimisation approach for the distillation column?"
        )
        assert agent_id == "dcs_advisory"

    # --- General Refinery fallback routing ---

    def test_routes_general_query_to_fallback(self):
        # Use a query that has no safety/machinery/DCS keywords at all
        agent_id, agent_name, conf, reason = classify_and_route_query(
            "When was the MRPL facility inaugurated and who was the chairman at the time?"
        )
        assert agent_id == "general_refinery"
        assert agent_name == "Sovereign Refinery Agent"
        assert conf == 0.65

    def test_routes_history_query_to_fallback(self):
        agent_id, agent_name, conf, reason = classify_and_route_query(
            "When was Mangalore Refinery and Petrochemicals Limited established?"
        )
        assert agent_id == "general_refinery"

    def test_routes_empty_query_to_fallback(self):
        agent_id, agent_name, conf, reason = classify_and_route_query("")
        assert agent_id == "general_refinery"

    # --- Preferred-agent explicit override ---

    def test_explicit_override_process_safety(self):
        agent_id, _, conf, reason = classify_and_route_query(
            "Tell me about pumps", preferred_agent="process_safety"
        )
        assert agent_id == "process_safety"
        assert conf == 1.0
        assert "override" in reason.lower() or "explicit" in reason.lower()

    def test_explicit_override_process_safety_alias_safety(self):
        agent_id, _, conf, _ = classify_and_route_query(
            "Tell me about anything", preferred_agent="safety"
        )
        assert agent_id == "process_safety"
        assert conf == 1.0

    def test_explicit_override_machinery_diagnostics(self):
        agent_id, _, conf, _ = classify_and_route_query(
            "What is the reflux ratio?", preferred_agent="machinery_diagnostics"
        )
        assert agent_id == "machinery_diagnostics"
        assert conf == 1.0

    def test_explicit_override_machinery_alias_agent_maint(self):
        agent_id, _, conf, _ = classify_and_route_query(
            "Some query", preferred_agent="agent-maint"
        )
        assert agent_id == "machinery_diagnostics"
        assert conf == 1.0

    def test_explicit_override_dcs_advisory(self):
        agent_id, _, conf, _ = classify_and_route_query(
            "Some query", preferred_agent="dcs_advisory"
        )
        assert agent_id == "dcs_advisory"
        assert conf == 1.0

    def test_explicit_override_dcs_alias_operations(self):
        agent_id, _, conf, _ = classify_and_route_query(
            "Some query", preferred_agent="operations"
        )
        assert agent_id == "dcs_advisory"
        assert conf == 1.0

    def test_unknown_preferred_agent_falls_through_to_keyword_classification(self):
        # "unknown_agent" should not match any override -> falls to keyword matching
        agent_id, _, _, _ = classify_and_route_query(
            "vibration bearing BPFO pump diagnostics", preferred_agent="unknown_agent"
        )
        assert agent_id == "machinery_diagnostics"

    # --- Confidence scoring ---

    def test_confidence_increases_with_more_keyword_matches(self):
        _, _, conf_low, _ = classify_and_route_query("H2S toxic gas")
        _, _, conf_high, _ = classify_and_route_query(
            "H2S toxic gas OSHA STEL IDLH fire explosion LEL SCBA evacuation permit confined space"
        )
        assert conf_high >= conf_low

    def test_confidence_capped_at_0_98(self):
        query = " ".join([
            "H2S benzene CO SO2 OSHA STEL IDLH PEL flammable LEL fire explosion",
            "evacuation alarm horn SCBA PPE lockout tagout LOTO confined space hot work permit",
            "toxic hazard exposure rescue breathing apparatus acid flare msds hse"
        ])
        _, _, conf, _ = classify_and_route_query(query)
        assert conf <= 0.98


# ==============================================================================
# 2. Keyword Lists Integrity Tests
# ==============================================================================

class TestKeywordListIntegrity:
    """Validate the keyword lists have expected domain coverage."""

    def test_safety_keywords_contains_critical_terms(self):
        critical = [r"\bh2s\b", r"\bosha\b", r"\bidlh\b", r"\bevacuation\b", r"\bloto\b"]
        for kw in critical:
            assert kw in SAFETY_KEYWORDS, f"Missing safety keyword: {kw}"

    def test_machinery_keywords_contains_critical_terms(self):
        critical = [r"\bvibration\b", r"\bbearing\b", r"\biso 10816\b", r"\bfft\b", r"\bweibull\b"]
        for kw in critical:
            assert kw in MACHINERY_KEYWORDS, f"Missing machinery keyword: {kw}"

    def test_dcs_keywords_contains_critical_terms(self):
        critical = [r"\bdcs\b", r"\bsetpoint\b", r"\breflux\b", r"\bflooding\b", r"\bdistillation\b"]
        for kw in critical:
            assert kw in DCS_KEYWORDS, f"Missing DCS keyword: {kw}"

    def test_no_overlap_in_core_unique_terms(self):
        safety_unique = {r"\bidlh\b", r"\bscba\b", r"\bloto\b"}
        machinery_unique = {r"\bbpfo\b", r"\bbpfi\b", r"\bweibull\b", r"\biso 10816\b"}
        dcs_unique = {r"\breflux ratio\b", r"\bboilup\b", r"\bhysys\b"}
        assert not (safety_unique & machinery_unique)
        assert not (safety_unique & dcs_unique)
        assert not (machinery_unique & dcs_unique)


# ==============================================================================
# 3. Specialist Prompt Construction Tests
# ==============================================================================

class TestSpecialistPromptBuilders:
    """Validate specialist prompt builders inject correct scope, rules, and context."""

    def test_process_safety_prompt_contains_life_safety_scope(self):
        prompt = build_process_safety_prompt(
            question="What is the H2S PEL?",
            context="[Source 1: safety_manual.pdf, Page 4]\nH2S PEL TWA = 10 ppm."
        )
        assert "PROCESS SAFETY AGENT" in prompt
        assert "OSHA" in prompt
        assert "NEVER invent" in prompt
        assert "H2S PEL" in prompt
        assert "[Source 1: safety_manual.pdf, Page 4]" in prompt
        assert "SAFETY DIRECTIVE" in prompt
        assert "/no_think" in prompt

    def test_machinery_diagnostics_prompt_contains_vibration_scope(self):
        prompt = build_machinery_diagnostics_prompt(
            question="What is Zone D vibration?",
            context="[Source 1: iso_standard.pdf, Page 7]\nZone D: > 7.1 mm/s, immediate shutdown."
        )
        assert "MACHINERY DIAGNOSTICS AGENT" in prompt
        assert "ISO 10816" in prompt
        assert "NEVER invent" in prompt
        assert "Zone D vibration" in prompt
        assert "DIAGNOSTIC ASSESSMENT" in prompt
        assert "/no_think" in prompt

    def test_dcs_advisory_prompt_contains_advisory_only_mandate(self):
        prompt = build_dcs_advisory_prompt(
            question="What reflux ratio to apply?",
            context="[Source 1: ops_manual.pdf, Page 12]\nNominal reflux ratio = 3.5."
        )
        assert "DCS SETPOINT ADVISORY AGENT" in prompt
        assert "STRICTLY ADVISORY" in prompt
        assert "MUST NOT DIRECTLY EXECUTE" in prompt
        assert "ADVISORY GUIDANCE" in prompt
        assert "reflux ratio" in prompt
        assert "/no_think" in prompt

    def test_general_refinery_prompt_contains_fallback_scope(self):
        prompt = build_general_refinery_prompt(
            question="What is MRPL crude throughput?",
            context="[Source 1: annual_report.pdf, Page 1]\nMRPL processes 15 MMTPA."
        )
        assert "SOVEREIGN REFINERY ASSISTANT" in prompt
        assert "Do NOT invent" in prompt or "NEVER" in prompt
        assert "MRPL crude throughput" in prompt
        assert "/no_think" in prompt

    def test_safety_prompt_empty_context_still_valid(self):
        prompt = build_process_safety_prompt("H2S limit?", context="")
        assert "SAFETY INQUIRY" in prompt
        assert "H2S limit?" in prompt

    def test_dcs_prompt_has_no_execute_instruction(self):
        prohibited_phrases = ["execute command", "write to PLC", "send to DCS", "activate valve"]
        prompt = build_dcs_advisory_prompt("Adjust reflux.", context="")
        for phrase in prohibited_phrases:
            assert phrase.lower() not in prompt.lower()


# ==============================================================================
# 4. build_sources Deduplication Helper Tests
# ==============================================================================

class TestBuildSources:
    """Test the build_sources() deduplication and formatting helper."""

    def _make_chunk(self, chunk_id, filename, page, score, text="Sample text"):
        c = MagicMock(spec=RetrievedChunk)
        c.chunk_id = chunk_id
        c.filename = filename
        c.page_number = page
        c.similarity_score = score
        c.text = text
        return c

    def test_single_chunk_produces_one_source(self):
        chunk = self._make_chunk("c1", "manual.pdf", 5, 0.87)
        sources = build_sources([chunk])
        assert len(sources) == 1
        assert sources[0]["filename"] == "manual.pdf"
        assert sources[0]["page_number"] == 5
        assert sources[0]["similarity_score"] == 0.87

    def test_duplicate_filename_page_deduplicated(self):
        c1 = self._make_chunk("c1", "manual.pdf", 5, 0.87)
        c2 = self._make_chunk("c2", "manual.pdf", 5, 0.75)  # same file+page
        c3 = self._make_chunk("c3", "manual.pdf", 6, 0.60)  # different page
        sources = build_sources([c1, c2, c3])
        assert len(sources) == 2

    def test_long_text_excerpt_truncated_to_200_chars(self):
        long_text = "X" * 500
        chunk = self._make_chunk("c1", "doc.pdf", 1, 0.5, text=long_text)
        sources = build_sources([chunk])
        assert sources[0]["excerpt"].endswith("...")
        assert len(sources[0]["excerpt"]) <= 203

    def test_short_text_excerpt_not_truncated(self):
        short_text = "Short excerpt."
        chunk = self._make_chunk("c1", "doc.pdf", 1, 0.9, text=short_text)
        sources = build_sources([chunk])
        assert "..." not in sources[0]["excerpt"]
        assert sources[0]["excerpt"] == "Short excerpt."

    def test_empty_chunks_returns_empty_list(self):
        assert build_sources([]) == []

    def test_similarity_score_rounded_to_4_decimals(self):
        chunk = self._make_chunk("c1", "doc.pdf", 1, 0.876543)
        sources = build_sources([chunk])
        assert sources[0]["similarity_score"] == 0.8765


# ==============================================================================
# 5. Multi-Agent Graph Unit Tests (mocked services)
# ==============================================================================

class TestMultiAgentGraphNodes:
    """Test multi-agent graph nodes using mock embedding and retrieval services."""

    def _make_mock_retrieval_result(self, found=True, num_chunks=2):
        mock_result = MagicMock()
        mock_result.found = found
        mock_result.total_chunks_searched = 50
        if found:
            chunks = []
            for i in range(num_chunks):
                c = MagicMock(spec=RetrievedChunk)
                c.chunk_id = f"chunk_{i}"
                c.filename = "test_manual.pdf"
                c.page_number = i + 1
                c.similarity_score = 0.85 - i * 0.1
                c.text = f"Technical content for test chunk {i}."
                chunks.append(c)
            mock_result.chunks = chunks
            mock_result.build_context.return_value = "Technical context from documents."
        else:
            mock_result.chunks = []
            mock_result.build_context.return_value = ""
        return mock_result

    def test_graph_routes_safety_query_to_safety_agent(self):
        mock_embed_svc = MagicMock()
        mock_embed_svc.embed_query.return_value = [0.1] * 384
        mock_retrieval_svc = MagicMock()
        mock_retrieval_svc.retrieve.return_value = self._make_mock_retrieval_result(found=True)
        mock_llm = MagicMock()
        mock_llm.invoke.return_value = MagicMock(
            content="H2S IDLH is 100 ppm. Immediate evacuation required per MRPL safety manual."
        )

        graph = create_multi_agent_graph(
            llm=mock_llm, embed_svc=mock_embed_svc, retrieval_svc=mock_retrieval_svc
        )
        result = graph.invoke({
            "question": "What is the IDLH for H2S toxic gas and evacuation procedure?",
            "top_k": 3, "similarity_threshold": 0.1, "temperature": 0.2,
        })

        assert result["selected_agent"] == "process_safety"
        assert result["agent_name"] == "Process Safety Agent"
        assert result["grounded"] is True
        assert result["answer"] != ""
        assert isinstance(result["sources"], list)

    def test_graph_routes_vibration_query_to_machinery_diagnostics(self):
        mock_embed_svc = MagicMock()
        mock_embed_svc.embed_query.return_value = [0.2] * 384
        mock_retrieval_svc = MagicMock()
        mock_retrieval_svc.retrieve.return_value = self._make_mock_retrieval_result(found=True)
        mock_llm = MagicMock()
        mock_llm.invoke.return_value = MagicMock(
            content="Vibration Zone D (>7.1 mm/s) exceeds ISO 10816-3 limit."
        )

        graph = create_multi_agent_graph(
            llm=mock_llm, embed_svc=mock_embed_svc, retrieval_svc=mock_retrieval_svc
        )
        result = graph.invoke({
            "question": "What vibration RMS value corresponds to ISO 10816 Zone D for pump bearings?",
            "top_k": 3, "similarity_threshold": 0.1, "temperature": 0.2,
        })

        assert result["selected_agent"] == "machinery_diagnostics"
        assert result["agent_name"] == "Machinery Diagnostics Agent"
        assert result["grounded"] is True

    def test_graph_routes_dcs_query_to_dcs_advisory_with_disclaimer(self):
        mock_embed_svc = MagicMock()
        mock_embed_svc.embed_query.return_value = [0.3] * 384
        mock_retrieval_svc = MagicMock()
        mock_retrieval_svc.retrieve.return_value = self._make_mock_retrieval_result(found=True)
        mock_llm = MagicMock()
        mock_llm.invoke.return_value = MagicMock(
            content="ADVISORY GUIDANCE: Reduce reflux ratio by 10%."
        )

        graph = create_multi_agent_graph(
            llm=mock_llm, embed_svc=mock_embed_svc, retrieval_svc=mock_retrieval_svc
        )
        result = graph.invoke({
            "question": "What reflux ratio setpoint should be used to prevent distillation column flooding?",
            "top_k": 3, "similarity_threshold": 0.1, "temperature": 0.2,
        })

        assert result["selected_agent"] == "dcs_advisory"
        assert result["agent_name"] == "DCS Setpoint Advisory Agent"
        assert result["advisory_disclaimer"] == DCS_ADVISORY_DISCLAIMER
        assert result["grounded"] is True

    def test_graph_hallucination_guard_no_context(self):
        mock_embed_svc = MagicMock()
        mock_embed_svc.embed_query.return_value = [0.1] * 384
        mock_retrieval_svc = MagicMock()
        mock_retrieval_svc.retrieve.return_value = self._make_mock_retrieval_result(found=False)
        mock_llm = MagicMock()

        graph = create_multi_agent_graph(
            llm=mock_llm, embed_svc=mock_embed_svc, retrieval_svc=mock_retrieval_svc
        )
        result = graph.invoke({
            "question": "What is the H2S PEL?", "top_k": 3, "similarity_threshold": 0.8,
        })

        assert result["grounded"] is False
        assert result["answer"] == NO_CONTEXT_ANSWER
        assert result["sources"] == []
        mock_llm.invoke.assert_not_called()

    def test_graph_empty_question_validation_guard(self):
        mock_embed_svc = MagicMock()
        mock_retrieval_svc = MagicMock()
        mock_llm = MagicMock()

        graph = create_multi_agent_graph(
            llm=mock_llm, embed_svc=mock_embed_svc, retrieval_svc=mock_retrieval_svc
        )
        result = graph.invoke({"question": ""})

        assert result["grounded"] is False
        assert result["error"] == "EMPTY_QUESTION"
        mock_embed_svc.embed_query.assert_not_called()
        mock_retrieval_svc.retrieve.assert_not_called()
        mock_llm.invoke.assert_not_called()

    def test_graph_whitespace_question_validation_guard(self):
        mock_embed_svc = MagicMock()
        mock_retrieval_svc = MagicMock()
        mock_llm = MagicMock()

        graph = create_multi_agent_graph(
            llm=mock_llm, embed_svc=mock_embed_svc, retrieval_svc=mock_retrieval_svc
        )
        result = graph.invoke({"question": "   \t\n  "})
        assert result["grounded"] is False
        assert result["error"] == "EMPTY_QUESTION"

    def test_graph_preferred_agent_override(self):
        mock_embed_svc = MagicMock()
        mock_embed_svc.embed_query.return_value = [0.1] * 384
        mock_retrieval_svc = MagicMock()
        mock_retrieval_svc.retrieve.return_value = self._make_mock_retrieval_result(found=True)
        mock_llm = MagicMock()
        mock_llm.invoke.return_value = MagicMock(content="Machinery analysis result.")

        graph = create_multi_agent_graph(
            llm=mock_llm, embed_svc=mock_embed_svc, retrieval_svc=mock_retrieval_svc
        )
        result = graph.invoke({
            "question": "What are the column distillation setpoints?",
            "preferred_agent": "machinery_diagnostics",
            "top_k": 3, "similarity_threshold": 0.1,
        })

        assert result["selected_agent"] == "machinery_diagnostics"
        assert result["routing_confidence"] == 1.0

    def test_graph_routing_reason_populated(self):
        mock_embed_svc = MagicMock()
        mock_embed_svc.embed_query.return_value = [0.1] * 384
        mock_retrieval_svc = MagicMock()
        mock_retrieval_svc.retrieve.return_value = self._make_mock_retrieval_result(found=True)
        mock_llm = MagicMock()
        mock_llm.invoke.return_value = MagicMock(content="Answer text.")

        graph = create_multi_agent_graph(
            llm=mock_llm, embed_svc=mock_embed_svc, retrieval_svc=mock_retrieval_svc
        )
        result = graph.invoke({
            "question": "What is the H2S PEL for safety?",
            "top_k": 3, "similarity_threshold": 0.1,
        })

        assert result.get("routing_reason", "") != ""

    def test_graph_general_fallback_has_no_advisory_disclaimer(self):
        mock_embed_svc = MagicMock()
        mock_embed_svc.embed_query.return_value = [0.1] * 384
        mock_retrieval_svc = MagicMock()
        mock_retrieval_svc.retrieve.return_value = self._make_mock_retrieval_result(found=True)
        mock_llm = MagicMock()
        mock_llm.invoke.return_value = MagicMock(content="MRPL was established in 1988.")

        graph = create_multi_agent_graph(
            llm=mock_llm, embed_svc=mock_embed_svc, retrieval_svc=mock_retrieval_svc
        )
        result = graph.invoke({
            "question": "What year was MRPL established?",
            "top_k": 3, "similarity_threshold": 0.1,
        })

        assert result["selected_agent"] == "general_refinery"
        assert result.get("advisory_disclaimer") is None


# ==============================================================================
# 6. FastAPI Multi-Agent Endpoints Tests
# ==============================================================================

class TestMultiAgentFastAPIEndpoints:
    """Test /api/v1/agent/query and /api/v1/agent/multi-query endpoints."""

    def test_query_endpoint_with_enable_specialist_true_returns_specialist_fields(self):
        payload = {
            "question": "What is the vibration zone D limit under ISO 10816 for rotating machinery?",
            "top_k": 3,
            "similarity_threshold": 0.05,
            "temperature": 0.1,
            "enable_specialist": True,
        }
        with patch("app.api.agent.multi_agent_graph") as mock_graph:
            mock_graph.invoke.return_value = {
                "question": payload["question"],
                "answer": "Zone D exceeds 7.1 mm/s RMS per ISO 10816-3.",
                "grounded": True,
                "model": "qwen3:8b",
                "sources": [],
                "retrieved_chunks": 2,
                "total_chunks_searched": 50,
                "selected_agent": "machinery_diagnostics",
                "agent_name": "Machinery Diagnostics Agent",
                "routing_reason": "Classified under Machinery Diagnostics domain.",
                "advisory_disclaimer": None,
                "error": None,
            }
            response = client.post("/api/v1/agent/query", json=payload)

        assert response.status_code == 200
        data = response.json()
        assert data["selected_agent"] == "machinery_diagnostics"
        assert data["agent_name"] == "Machinery Diagnostics Agent"
        assert data["routing_reason"] != ""
        assert data["grounded"] is True

    def test_multi_query_endpoint_always_uses_specialist(self):
        payload = {
            "question": "What is H2S STEL limit and evacuation procedure?",
            "top_k": 3,
            "similarity_threshold": 0.05,
            "temperature": 0.1,
        }
        with patch("app.api.agent.multi_agent_graph") as mock_graph:
            mock_graph.invoke.return_value = {
                "question": payload["question"],
                "answer": "H2S STEL is 15 ppm. Evacuate with SCBA immediately.",
                "grounded": True,
                "model": "qwen3:8b",
                "sources": [],
                "retrieved_chunks": 3,
                "total_chunks_searched": 50,
                "selected_agent": "process_safety",
                "agent_name": "Process Safety Agent",
                "routing_reason": "Safety domain match: H2S, evacuation.",
                "advisory_disclaimer": None,
                "error": None,
            }
            response = client.post("/api/v1/agent/multi-query", json=payload)

        assert response.status_code == 200
        data = response.json()
        assert data["selected_agent"] == "process_safety"
        assert data["agent_name"] == "Process Safety Agent"

    def test_dcs_response_includes_advisory_disclaimer(self):
        payload = {
            "question": "What reflux ratio setpoint should be used for column C-101?",
            "top_k": 3,
            "similarity_threshold": 0.05,
            "temperature": 0.1,
            "enable_specialist": True,
        }
        with patch("app.api.agent.multi_agent_graph") as mock_graph:
            mock_graph.invoke.return_value = {
                "question": payload["question"],
                "answer": "ADVISORY GUIDANCE: Maintain reflux ratio at 3.5 per ops manual page 18.",
                "grounded": True,
                "model": "qwen3:8b",
                "sources": [],
                "retrieved_chunks": 2,
                "total_chunks_searched": 50,
                "selected_agent": "dcs_advisory",
                "agent_name": "DCS Setpoint Advisory Agent",
                "routing_reason": "DCS domain match: reflux.",
                "advisory_disclaimer": DCS_ADVISORY_DISCLAIMER,
                "error": None,
            }
            response = client.post("/api/v1/agent/query", json=payload)

        assert response.status_code == 200
        data = response.json()
        assert data["advisory_disclaimer"] is not None
        assert "ADVISORY ONLY" in data["advisory_disclaimer"]

    def test_preferred_agent_override_in_api_payload(self):
        payload = {
            "question": "Any question",
            "preferred_agent": "process_safety",
            "enable_specialist": True,
        }
        with patch("app.api.agent.multi_agent_graph") as mock_graph:
            mock_graph.invoke.return_value = {
                "question": "Any question",
                "answer": "Safety answer.",
                "grounded": True,
                "model": "qwen3:8b",
                "sources": [],
                "retrieved_chunks": 1,
                "total_chunks_searched": 10,
                "selected_agent": "process_safety",
                "agent_name": "Process Safety Agent",
                "routing_reason": "Operator explicit routing override to Process Safety Agent.",
                "advisory_disclaimer": None,
                "error": None,
            }
            response = client.post("/api/v1/agent/query", json=payload)

        assert response.status_code == 200
        called_state = mock_graph.invoke.call_args[0][0]
        assert called_state["preferred_agent"] == "process_safety"

    def test_query_validation_empty_question_returns_422(self):
        payload = {"question": "", "enable_specialist": True}
        response = client.post("/api/v1/agent/query", json=payload)
        assert response.status_code == 422

    def test_query_validation_question_too_long_returns_422(self):
        payload = {"question": "X" * 2001, "enable_specialist": True}
        response = client.post("/api/v1/agent/query", json=payload)
        assert response.status_code == 422

    def test_query_endpoint_with_enable_specialist_false_uses_single_agent(self):
        payload = {
            "question": "What is MRPL?",
            "top_k": 3,
            "enable_specialist": False,
        }
        with patch("app.agents.graph.agent_graph") as mock_graph:
            mock_graph.invoke.return_value = {
                "question": payload["question"],
                "answer": "MRPL is Mangalore Refinery and Petrochemicals Limited.",
                "grounded": True,
                "model": "qwen3:8b",
                "sources": [],
                "retrieved_chunks": 2,
                "total_chunks_searched": 20,
                "error": None,
            }
            response = client.post("/api/v1/agent/query", json=payload)

        assert response.status_code == 200
        data = response.json()
        assert data["selected_agent"] == "general_refinery"


# ==============================================================================
# 7. DCS Advisory Safety Guard Tests
# ==============================================================================

class TestDCSAdvisoryConstraints:
    """Validate DCS Setpoint Advisory Agent never poses as an executor."""

    def test_dcs_disclaimer_constant_is_advisory_only(self):
        assert "ADVISORY ONLY" in DCS_ADVISORY_DISCLAIMER
        assert (
            "strictly prohibited" in DCS_ADVISORY_DISCLAIMER.lower()
            or "prohibited" in DCS_ADVISORY_DISCLAIMER.lower()
        )

    def test_dcs_prompt_does_not_contain_execute_command(self):
        prohibited_phrases = ["execute command", "write to PLC", "send to DCS", "activate valve"]
        prompt = build_dcs_advisory_prompt("Adjust reflux.", context="")
        for phrase in prohibited_phrases:
            assert phrase.lower() not in prompt.lower()

    def test_dcs_advisory_disclaimer_not_in_safety_response(self):
        mock_embed_svc = MagicMock()
        mock_embed_svc.embed_query.return_value = [0.1] * 384
        mock_result = MagicMock()
        mock_result.found = True
        mock_result.total_chunks_searched = 20
        mock_result.chunks = []
        mock_result.build_context.return_value = "Safety context."
        mock_retrieval_svc = MagicMock()
        mock_retrieval_svc.retrieve.return_value = mock_result
        mock_llm = MagicMock()
        mock_llm.invoke.return_value = MagicMock(content="Evacuation required.")

        graph = create_multi_agent_graph(
            llm=mock_llm, embed_svc=mock_embed_svc, retrieval_svc=mock_retrieval_svc
        )
        result = graph.invoke({
            "question": "What is IDLH for H2S toxic gas?",
            "top_k": 3, "similarity_threshold": 0.1,
        })
        assert result.get("advisory_disclaimer") is None


# ==============================================================================
# 8. State Schema Tests
# ==============================================================================

class TestMultiAgentStateSchema:
    """Validate MultiAgentState TypedDict schema completeness."""

    def test_state_accepts_all_expected_fields(self):
        state: MultiAgentState = {
            "question": "Test question",
            "top_k": 5,
            "filename_filter": None,
            "similarity_threshold": 0.15,
            "temperature": 0.2,
            "preferred_agent": "process_safety",
            "selected_agent": "process_safety",
            "agent_name": "Process Safety Agent",
            "routing_confidence": 0.92,
            "routing_reason": "Safety keyword match.",
            "query_vector": [0.1] * 384,
            "retrieval_result": None,
            "context": "Retrieved context.",
            "answer": "The answer.",
            "sources": [{"filename": "doc.pdf", "page_number": 1}],
            "retrieved_chunks": 2,
            "total_chunks_searched": 50,
            "grounded": True,
            "model": "qwen3:8b",
            "advisory_disclaimer": None,
            "error": None,
        }
        assert state["question"] == "Test question"
        assert state["selected_agent"] == "process_safety"
        assert state["grounded"] is True

    def test_state_can_be_partial_total_false(self):
        partial_state: MultiAgentState = {"question": "Partial state test"}
        assert partial_state["question"] == "Partial state test"
