"""
test_specialized_agents.py - Comprehensive Unit & Endpoint Tests for Specialized Agents,
Operator Sign-Off Gate, and Startup BM25 Rebuild (Milestone 7).
"""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.agents.actions import ConsequentialAction, OperatorActionStore, operator_action_store
from app.agents.specialized import (
    analyze_bearing_harmonics,
    analyze_column_delta_p,
    check_osha_chemical_limits,
    evaluate_iso10816_vibration,
    forecast_weibull_mtbf,
    get_agent_by_id,
    get_agent_fleet,
    run_specialized_agent,
)
from app.models.chunk import EmbeddedChunk
from app.rag.bm25 import bm25_index
from app.rag.vector_store import vector_store_service

client = TestClient(app)


# ==============================================================================
# 1. Industrial Calculation Tools Tests
# ==============================================================================

class TestIndustrialCalculationTools:
    """Test vibration, chemical, hydraulic, and reliability calculation engines."""

    def test_iso10816_vibration_zones_class2(self):
        # Zone A: < 1.12 mm/s
        res_a = evaluate_iso10816_vibration(0.8, machine_class=2)
        assert res_a["zone"] == "A"
        assert res_a["severity"] == "Good"
        assert res_a["action_needed"] is False

        # Zone B: 1.12 - 2.8 mm/s
        res_b = evaluate_iso10816_vibration(2.2, machine_class=2)
        assert res_b["zone"] == "B"
        assert res_b["severity"] == "Acceptable"
        assert res_b["action_needed"] is False

        # Zone C: 2.8 - 7.1 mm/s
        res_c = evaluate_iso10816_vibration(5.4, machine_class=2)
        assert res_c["zone"] == "C"
        assert res_c["severity"] == "Restricted"
        assert res_c["action_needed"] is True

        # Zone D: > 7.1 mm/s
        res_d = evaluate_iso10816_vibration(8.9, machine_class=2)
        assert res_d["zone"] == "D"
        assert res_d["severity"] == "Dangerous"
        assert res_d["action_needed"] is True

    def test_iso10816_vibration_generic_class(self):
        res = evaluate_iso10816_vibration(12.5, machine_class=3)
        assert res["zone"] == "D"
        assert res["action_needed"] is True

    def test_bearing_harmonics_bpfo_detection(self):
        # 1480 RPM -> shaft running freq ~ 24.67 Hz. BPFO (6.02X) ~ 148.5 Hz.
        res = analyze_bearing_harmonics(rpm=1480.0, bearing_model="SKF 7314", dominant_freq_hz=148.2)
        assert "BPFO" in res["diagnosed_defect"]
        assert res["confidence_score_pct"] > 80.0
        assert res["shaft_running_freq_hz"] == 24.67

    def test_bearing_harmonics_shaft_unbalance(self):
        # 1480 RPM -> 1X peak ~ 24.67 Hz
        res = analyze_bearing_harmonics(rpm=1480.0, bearing_model="SKF 7314", dominant_freq_hz=24.7)
        assert "1X Shaft Unbalance" in res["diagnosed_defect"]
        assert res["confidence_score_pct"] > 80.0

    def test_osha_chemical_limits_h2s(self):
        # Safe: 5.0 ppm (< 10.0 ppm PEL)
        safe = check_osha_chemical_limits("H2S", 5.0)
        assert safe["violation"] is False
        assert safe["status"] == "SAFE_NORMAL"

        # PEL Exceeded: 12.0 ppm (> 10.0 ppm PEL)
        pel_exc = check_osha_chemical_limits("H2S", 12.0)
        assert pel_exc["violation"] is True
        assert pel_exc["status"] == "PEL_EXCEEDED"

        # STEL Violation: 25.0 ppm (>= 15.0 ppm STEL)
        stel_exc = check_osha_chemical_limits("H2S", 25.0)
        assert stel_exc["violation"] is True
        assert stel_exc["status"] == "STEL_VIOLATION"
        assert stel_exc["alarm_level"] == "HIGH"

        # IDLH Emergency: 120.0 ppm (>= 100.0 ppm IDLH)
        idlh = check_osha_chemical_limits("H2S", 120.0)
        assert idlh["violation"] is True
        assert idlh["status"] == "IDLH_EMERGENCY"
        assert "IMMEDIATE EVACUATION" in idlh["mandatory_action"]

    def test_column_delta_p_analysis(self):
        # Normal
        res_norm = analyze_column_delta_p("C-101", delta_p_kpa=43.0, baseline_kpa=42.0)
        assert res_norm["flooding_risk"] == "STABLE_HYDRAULICS"
        assert res_norm["recommended_reflux_cut_pct"] == 0.0

        # Critical Flooding Risk
        res_crit = analyze_column_delta_p("C-101", delta_p_kpa=62.0, baseline_kpa=42.0)
        assert res_crit["flooding_risk"] == "HIGH_FLOODING_RISK"
        assert res_crit["recommended_reflux_cut_pct"] > 10.0

    def test_weibull_mtbf_forecasting(self):
        res = forecast_weibull_mtbf(shape_beta=2.5, scale_eta=12000.0, operating_hours=9800.0)
        assert res["reliability_r_t"] < 1.0
        assert res["cumulative_failure_probability_pct"] > 0.0
        assert res["estimated_rul_hours"] > 0.0
        assert "Wear-Out Phase" in res["degradation_regime"]


# ==============================================================================
# 2. Consequential Action Store & Cryptographic Gate Tests
# ==============================================================================

class TestOperatorActionStore:
    """Test human-in-the-loop approval workflow and cryptographic hash chaining."""

    def test_action_creation_pending_status(self):
        store = OperatorActionStore()
        action = store.create_action(
            action_id="ACT-TEST-001",
            agent_id="agent-maint",
            agent_name="Maintenance Agent",
            target_asset="Pump P-101",
            action_type="WORK_ORDER_DRAFT",
            title="Replace DE Bearing",
            description="Bearing vibration exceeds ISO Zone D limit.",
            parameters={"priority": "HIGH"},
            safety_tier="RESTRICTED",
        )
        assert action.action_id == "ACT-TEST-001"
        assert action.status == "PENDING_APPROVAL"
        assert len(action.sha256_hash) == 64
        assert action.requires_operator_signoff is True

        pending = store.get_pending_actions()
        assert len(pending) == 1
        assert pending[0].action_id == "ACT-TEST-001"

    def test_action_approval_workflow(self):
        store = OperatorActionStore()
        store.create_action(
            action_id="ACT-TEST-002",
            agent_id="agent-safety",
            agent_name="Safety Agent",
            target_asset="Acid Flare Header",
            action_type="SAFETY_PERMIT_DIRECTIVE",
            title="Area Lockout Directive",
            description="High H2S detected.",
        )
        approved = store.approve_action(
            action_id="ACT-TEST-002",
            operator_id="LEAD_OPERATOR_42",
            operator_notes="Emergency shutdown protocol authorized.",
        )
        assert approved is not None
        assert approved.status == "APPROVED"
        assert approved.operator_id == "LEAD_OPERATOR_42"
        assert approved.signed_off_at is not None
        assert approved.operator_notes == "Emergency shutdown protocol authorized."
        assert len(store.get_pending_actions()) == 0

    def test_action_rejection_workflow(self):
        store = OperatorActionStore()
        store.create_action(
            action_id="ACT-TEST-003",
            agent_id="agent-ops",
            agent_name="Operations Agent",
            target_asset="Column C-101",
            action_type="DCS_SETPOINT_ADJUSTMENT",
            title="Reflux Cut Proposal",
            description="Reduce reflux by 15%.",
        )
        rejected = store.reject_action(
            action_id="ACT-TEST-003",
            operator_id="PANEL_OPERATOR_02",
            reason="Charge rate already reduced manually.",
        )
        assert rejected is not None
        assert rejected.status == "REJECTED"
        assert rejected.operator_id == "PANEL_OPERATOR_02"
        assert "Charge rate already reduced" in rejected.operator_notes
        assert len(store.get_pending_actions()) == 0

    def test_cryptographic_hash_chaining(self):
        store = OperatorActionStore()
        a1 = store.create_action("ACT-CHAIN-1", "agent-maint", "Maint", "P-101", "WORK_ORDER_DRAFT", "T1", "D1")
        a2 = store.create_action("ACT-CHAIN-2", "agent-maint", "Maint", "P-102", "WORK_ORDER_DRAFT", "T2", "D2")
        assert a2.previous_hash == a1.sha256_hash


# ==============================================================================
# 3. Specialized Multi-Agent Workflows & Fleet Tests
# ==============================================================================

class TestSpecializedAgentExecution:
    """Test execution of specialized domain agents."""

    def test_fleet_registry(self):
        fleet = get_agent_fleet()
        assert len(fleet) == 4
        ids = [a["id"] for a in fleet]
        assert "agent-maint" in ids
        assert "agent-safety" in ids
        assert "agent-ops" in ids
        assert "agent-diag" in ids

    def test_get_agent_by_id(self):
        agent = get_agent_by_id("agent-safety")
        assert agent is not None
        assert agent["name"] == "Safety Agent"
        assert "OSHA" in agent["tools"][0]

        unknown = get_agent_by_id("agent-unknown")
        assert unknown is None

    def test_run_maintenance_agent(self):
        trace = run_specialized_agent(
            agent_id="agent-maint",
            target_asset="Centrifugal Pump P-101",
            telemetry_params={"velocity_rms": 8.6, "rpm": 1480.0, "dominant_freq_hz": 148.2},
        )
        assert trace["agentId"] == "agent-maint"
        assert trace["targetAsset"] == "Centrifugal Pump P-101"
        assert len(trace["steps"]) == 5
        assert trace["consequentialAction"] is not None
        assert trace["consequentialAction"]["action_type"] == "WORK_ORDER_DRAFT"
        assert trace["consequentialAction"]["status"] == "PENDING_APPROVAL"

    def test_run_safety_agent(self):
        trace = run_specialized_agent(
            agent_id="agent-safety",
            target_asset="FCCU Flare Header",
            telemetry_params={"concentration_ppm": 14.5},
        )
        assert trace["agentId"] == "agent-safety"
        assert len(trace["steps"]) == 5
        assert trace["consequentialAction"]["action_type"] == "SAFETY_PERMIT_DIRECTIVE"
        assert trace["consequentialAction"]["safety_tier"] == "CRITICAL"

    def test_run_operations_agent(self):
        trace = run_specialized_agent(
            agent_id="agent-ops",
            target_asset="Crude Column C-101",
            telemetry_params={"delta_p_kpa": 55.0, "baseline_kpa": 42.0},
        )
        assert trace["agentId"] == "agent-ops"
        assert len(trace["steps"]) == 5
        assert trace["consequentialAction"]["action_type"] == "DCS_SETPOINT_ADJUSTMENT"

    def test_run_diagnostics_agent(self):
        trace = run_specialized_agent(
            agent_id="agent-diag",
            target_asset="Compressor K-102",
            telemetry_params={"operating_hours": 10500.0},
        )
        assert trace["agentId"] == "agent-diag"
        assert len(trace["steps"]) == 5
        assert trace["consequentialAction"]["action_type"] == "ASSET_DERATE_DIRECTIVE"


# ==============================================================================
# 4. FastAPI Specialized Agents & Sign-Off Endpoints Tests
# ==============================================================================

class TestFastAPIAgentsEndpoints:
    """Test REST API routes under /api/v1/agents."""

    def test_get_agents_fleet_endpoint(self):
        response = client.get("/api/v1/agents")
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 4

    def test_get_agent_detail_endpoint(self):
        response = client.get("/api/v1/agents/agent-maint")
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == "agent-maint"
        assert data["name"] == "Maintenance Agent"

    def test_get_agent_detail_not_found(self):
        response = client.get("/api/v1/agents/non-existent-agent")
        assert response.status_code == 404

    def test_run_agent_endpoint(self):
        payload = {
            "target_asset": "Pump P-101",
            "telemetry_params": {"velocity_rms": 7.8, "rpm": 1480.0},
        }
        response = client.post("/api/v1/agents/agent-maint/run", json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["agentId"] == "agent-maint"
        assert len(data["steps"]) == 5
        assert "consequentialAction" in data

    def test_pending_actions_and_signoff_endpoints(self):
        # 1. Run agent to generate pending action
        run_res = client.post("/api/v1/agents/agent-maint/run", json={})
        assert run_res.status_code == 200
        action = run_res.json()["consequentialAction"]
        action_id = action["action_id"]

        # 2. Get pending actions
        pending_res = client.get("/api/v1/agents/actions/pending")
        assert pending_res.status_code == 200
        pending_list = pending_res.json()
        assert any(a["action_id"] == action_id for a in pending_list)

        # 3. Get specific action detail
        detail_res = client.get(f"/api/v1/agents/actions/{action_id}")
        assert detail_res.status_code == 200
        assert detail_res.json()["action_id"] == action_id

        # 4. Approve action
        approve_payload = {
            "operator_id": "TEST_PANEL_OP",
            "operator_notes": "Test sign-off approval.",
        }
        approve_res = client.post(f"/api/v1/agents/actions/{action_id}/approve", json=approve_payload)
        assert approve_res.status_code == 200
        approved_data = approve_res.json()
        assert approved_data["status"] == "APPROVED"
        assert approved_data["operator_id"] == "TEST_PANEL_OP"

    def test_reject_action_endpoint(self):
        # 1. Run safety agent to generate an action
        run_res = client.post("/api/v1/agents/agent-safety/run", json={})
        action = run_res.json()["consequentialAction"]
        action_id = action["action_id"]

        # 2. Reject action
        reject_payload = {
            "operator_id": "TEST_PANEL_OP",
            "reason": "Sensor channel under routine maintenance.",
        }
        reject_res = client.post(f"/api/v1/agents/actions/{action_id}/reject", json=reject_payload)
        assert reject_res.status_code == 200
        rejected_data = reject_res.json()
        assert rejected_data["status"] == "REJECTED"


# ==============================================================================
# 5. Startup BM25 Rebuild Tests
# ==============================================================================

class TestBM25StartupRebuild:
    """Test vector store get_all_chunks and BM25 startup indexing."""

    def test_get_all_chunks_fallback_store(self):
        # Seed test chunk into fallback
        test_chunk = EmbeddedChunk(
            chunk_id="chunk_startup_test",
            chunk_index=0,
            page_chunk_index=0,
            filename="sop_turbine_k101.pdf",
            page_number=1,
            text="Turbine K-101 steam inlet valve trip mechanism protocol.",
            char_count=56,
            word_count=8,
            embedding=[0.05] * 384,
            vector_dim=384,
            model_name="sentence-transformers/all-MiniLM-L6-v2",
            metadata={"source_type": "text", "citation": "sop_turbine_k101.pdf, Page 1"},
        )
        vector_store_service._fallback_chunks["chunk_startup_test"] = test_chunk

        all_chunks = vector_store_service.get_all_chunks()
        assert any(c.chunk_id == "chunk_startup_test" for c in all_chunks)

        # Rebuild BM25 with all chunks
        chunk_map = {c.chunk_id: c for c in all_chunks}
        bm25_index.build(chunk_map)
        assert bm25_index.corpus_size >= 1

        # Search for keyword from chunk
        candidates = bm25_index.search("Turbine K-101 steam inlet valve", top_k=3)
        assert len(candidates) >= 1
        assert any(c.chunk_id == "chunk_startup_test" for c in candidates)
