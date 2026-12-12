"""
agents.py - Sovereign Autonomous Agent Fleet & Operator Sign-Off API Router

Endpoints:
  GET  /api/v1/agents                       -> List all specialized autonomous agents
  GET  /api/v1/agents/{agent_id}            -> Get specific agent metadata
  POST /api/v1/agents/{agent_id}/run        -> Execute specialized domain agent workflow
  GET  /api/v1/agents/actions/pending       -> List all actions awaiting operator sign-off
  GET  /api/v1/agents/actions/{action_id}   -> Get specific action proposal
  POST /api/v1/agents/actions/{action_id}/approve -> Sign off & authorize consequential action
  POST /api/v1/agents/actions/{action_id}/reject  -> Reject consequential action proposal
"""

import logging
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.agents.actions import ConsequentialAction, operator_action_store
from app.agents.specialized import get_agent_by_id, get_agent_fleet, run_specialized_agent

logger = logging.getLogger(__name__)

router = APIRouter()


class RunAgentRequest(BaseModel):
    target_asset: Optional[str] = Field(default=None, description="Optional equipment or process unit identifier")
    telemetry_params: Optional[Dict[str, Any]] = Field(default_factory=dict, description="Real-time telemetry inputs")


class ActionApprovalRequest(BaseModel):
    operator_id: str = Field(default="PANEL_OPERATOR_01", description="Identifier or badge number of signing operator")
    operator_notes: Optional[str] = Field(default=None, description="Operational sign-off comments")


class ActionRejectionRequest(BaseModel):
    operator_id: str = Field(default="PANEL_OPERATOR_01", description="Identifier or badge number of rejecting operator")
    reason: Optional[str] = Field(default=None, description="Rationale for rejecting proposed action")


# ------------------------------------------------------------------------------
# Fleet Endpoints
# ------------------------------------------------------------------------------

@router.get(
    "",
    response_model=List[Dict[str, Any]],
    summary="List all specialized autonomous agents",
)
@router.get(
    "/",
    response_model=List[Dict[str, Any]],
    include_in_schema=False,
)
def list_agents() -> List[Dict[str, Any]]:
    """Return the registry of autonomous specialized agents in the sovereign enclave."""
    return get_agent_fleet()


@router.get(
    "/{agent_id}",
    response_model=Dict[str, Any],
    summary="Get specialized agent metadata",
)
def get_agent(agent_id: str) -> Dict[str, Any]:
    """Retrieve configuration and status for a single specialized agent."""
    agent = get_agent_by_id(agent_id)
    if not agent:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Agent '{agent_id}' not found in sovereign fleet.",
        )
    return agent


@router.post(
    "/{agent_id}/run",
    response_model=Dict[str, Any],
    summary="Execute specialized agent workflow",
)
def run_agent(agent_id: str, body: Optional[RunAgentRequest] = None) -> Dict[str, Any]:
    """
    Execute a specialized multi-step diagnostic workflow for the specified domain agent.
    Returns the step-by-step reasoning chain, calculation findings, and consequential action draft.
    """
    agent = get_agent_by_id(agent_id)
    if not agent:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Agent '{agent_id}' not found in sovereign fleet.",
        )

    target_asset = body.target_asset if body else None
    telemetry_params = body.telemetry_params if body else {}

    try:
        trace = run_specialized_agent(
            agent_id=agent_id,
            target_asset=target_asset,
            telemetry_params=telemetry_params,
        )
        return trace
    except Exception as err:
        logger.error(f"Execution failed for agent {agent_id}: {err}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Specialized agent execution error: {err}",
        )


# ------------------------------------------------------------------------------
# Human-in-the-Loop Consequential Action & Operator Sign-Off Endpoints
# ------------------------------------------------------------------------------

@router.get(
    "/actions/pending",
    response_model=List[ConsequentialAction],
    summary="List actions awaiting operator sign-off",
)
def list_pending_actions() -> List[ConsequentialAction]:
    """Retrieve all consequential action proposals currently held at the approval gate."""
    return operator_action_store.get_pending_actions()


@router.get(
    "/actions/{action_id}",
    response_model=ConsequentialAction,
    summary="Get consequential action details",
)
def get_action_details(action_id: str) -> ConsequentialAction:
    """Retrieve details and cryptographic audit hash for a consequential action."""
    action = operator_action_store.get_action(action_id)
    if not action:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Action '{action_id}' not found.",
        )
    return action


@router.post(
    "/actions/{action_id}/approve",
    response_model=ConsequentialAction,
    summary="Authorize and sign off on a consequential action",
)
def approve_action(action_id: str, body: Optional[ActionApprovalRequest] = None) -> ConsequentialAction:
    """
    Panel operator authorization gate. Signs off on a pending consequential action,
    updates status to APPROVED, and records cryptographic SHA-256 audit entry.
    """
    operator_id = body.operator_id if body else "PANEL_OPERATOR_01"
    notes = body.operator_notes if body else None

    action = operator_action_store.approve_action(
        action_id=action_id,
        operator_id=operator_id,
        operator_notes=notes,
    )
    if not action:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Action '{action_id}' not found.",
        )
    return action


@router.post(
    "/actions/{action_id}/reject",
    response_model=ConsequentialAction,
    summary="Reject a consequential action proposal",
)
def reject_action(action_id: str, body: Optional[ActionRejectionRequest] = None) -> ConsequentialAction:
    """
    Operator rejection gate. Rejects a pending consequential action proposal,
    updates status to REJECTED, and logs operator rationale to the audit trail.
    """
    operator_id = body.operator_id if body else "PANEL_OPERATOR_01"
    reason = body.reason if body else "Rejected by operator"

    action = operator_action_store.reject_action(
        action_id=action_id,
        operator_id=operator_id,
        reason=reason,
    )
    if not action:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Action '{action_id}' not found.",
        )
    return action
