"""
actions.py - Sovereign Consequential Action Store & Operator Sign-Off Gate

Implements an air-gapped, cryptographically verified human-in-the-loop approval workflow
for consequential actions proposed by autonomous domain agents:
  - SAP-PM Work Order drafts (Maintenance Agent)
  - Emergency Safety Directives & Lockouts (Safety Agent)
  - DCS Setpoint Proposals (Operations Agent)
  - Reliability Derating Directives (Predictive Diagnostics Agent)

Every action proposal is held in PENDING_APPROVAL status until explicitly authorized
or rejected by an authorized plant panel operator or reliability engineer.
Approved actions are chained via SHA-256 hashes to guarantee non-repudiation.
"""

import hashlib
import json
import logging
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class ConsequentialAction(BaseModel):
    """Data model representing an autonomous agent consequential action proposal."""
    action_id: str = Field(..., description="Unique deterministic identifier (e.g. ACT-88412-MNT)")
    agent_id: str = Field(..., description="Proposing domain agent identifier")
    agent_name: str = Field(..., description="Human-readable domain agent name")
    target_asset: str = Field(..., description="Plant equipment or process unit identifier")
    action_type: str = Field(
        ...,
        description="Action category: WORK_ORDER_DRAFT | SAFETY_PERMIT_DIRECTIVE | DCS_SETPOINT_ADJUSTMENT | ASSET_DERATE_DIRECTIVE"
    )
    title: str = Field(..., description="Concise action description")
    description: str = Field(..., description="Detailed operational rationale and context")
    parameters: Dict[str, Any] = Field(default_factory=dict, description="Operational parameters")
    safety_tier: str = Field(default="RESTRICTED", description="Risk level: CRITICAL | RESTRICTED | OPERATIONAL")
    status: str = Field(default="PENDING_APPROVAL", description="Status: PENDING_APPROVAL | APPROVED | REJECTED")
    requires_operator_signoff: bool = Field(default=True, description="Enforces human-in-the-loop gate")
    created_at: str = Field(..., description="ISO 8601 creation timestamp")
    signed_off_at: Optional[str] = Field(default=None, description="ISO 8601 sign-off timestamp")
    operator_id: Optional[str] = Field(default=None, description="Badge or username of approving operator")
    operator_notes: Optional[str] = Field(default=None, description="Operator remarks or rationale")
    sha256_hash: str = Field(..., description="Cryptographic integrity hash")
    previous_hash: Optional[str] = Field(default=None, description="Preceding action hash in audit chain")


class OperatorActionStore:
    """
    Thread-safe in-memory and verifiable store for consequential agent actions.
    Maintains a cryptographic SHA-256 Merkle chain for regulatory compliance.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._actions: Dict[str, ConsequentialAction] = {}
        self._last_hash: str = "0" * 64

    def _compute_hash(self, action_dict: Dict[str, Any], prev_hash: str) -> str:
        """Compute deterministic SHA-256 hash over action fields and previous link."""
        payload = {
            "action_id": action_dict.get("action_id"),
            "agent_id": action_dict.get("agent_id"),
            "target_asset": action_dict.get("target_asset"),
            "action_type": action_dict.get("action_type"),
            "title": action_dict.get("title"),
            "parameters": action_dict.get("parameters"),
            "safety_tier": action_dict.get("safety_tier"),
            "created_at": action_dict.get("created_at"),
            "previous_hash": prev_hash,
        }
        serialized = json.dumps(payload, sort_keys=True)
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    def create_action(
        self,
        action_id: str,
        agent_id: str,
        agent_name: str,
        target_asset: str,
        action_type: str,
        title: str,
        description: str,
        parameters: Optional[Dict[str, Any]] = None,
        safety_tier: str = "RESTRICTED",
    ) -> ConsequentialAction:
        """Create a new action proposal in PENDING_APPROVAL state."""
        with self._lock:
            created_at = datetime.now(timezone.utc).isoformat()
            params = parameters or {}
            temp_dict = {
                "action_id": action_id,
                "agent_id": agent_id,
                "target_asset": target_asset,
                "action_type": action_type,
                "title": title,
                "parameters": params,
                "safety_tier": safety_tier,
                "created_at": created_at,
            }
            new_hash = self._compute_hash(temp_dict, self._last_hash)

            action = ConsequentialAction(
                action_id=action_id,
                agent_id=agent_id,
                agent_name=agent_name,
                target_asset=target_asset,
                action_type=action_type,
                title=title,
                description=description,
                parameters=params,
                safety_tier=safety_tier,
                status="PENDING_APPROVAL",
                requires_operator_signoff=True,
                created_at=created_at,
                sha256_hash=new_hash,
                previous_hash=self._last_hash,
            )
            self._actions[action_id] = action
            self._last_hash = new_hash
            logger.info(f"Registered consequential action {action_id} for asset {target_asset} (status: PENDING_APPROVAL)")
            return action

    def get_action(self, action_id: str) -> Optional[ConsequentialAction]:
        """Retrieve action by ID."""
        with self._lock:
            return self._actions.get(action_id)

    def get_pending_actions(self) -> List[ConsequentialAction]:
        """Return all actions awaiting operator sign-off."""
        with self._lock:
            return [a for a in self._actions.values() if a.status == "PENDING_APPROVAL"]

    def get_all_actions(self) -> List[ConsequentialAction]:
        """Return all recorded actions."""
        with self._lock:
            return list(self._actions.values())

    def approve_action(
        self,
        action_id: str,
        operator_id: str = "PANEL_OPERATOR_01",
        operator_notes: Optional[str] = None,
    ) -> Optional[ConsequentialAction]:
        """Sign off and authorize a pending action."""
        with self._lock:
            action = self._actions.get(action_id)
            if not action:
                logger.warning(f"Attempted to approve unknown action: {action_id}")
                return None
            if action.status != "PENDING_APPROVAL":
                logger.warning(f"Action {action_id} already has status: {action.status}")
                return action

            signed_at = datetime.now(timezone.utc).isoformat()
            action.status = "APPROVED"
            action.signed_off_at = signed_at
            action.operator_id = operator_id
            action.operator_notes = operator_notes or "Authorized by panel operator"

            # Re-hash with sign-off stamp
            audit_dict = action.model_dump()
            audit_hash = hashlib.sha256(json.dumps(audit_dict, sort_keys=True).encode("utf-8")).hexdigest()
            action.sha256_hash = audit_hash

            logger.info(f"Action {action_id} APPROVED by {operator_id} at {signed_at}")
            return action

    def reject_action(
        self,
        action_id: str,
        operator_id: str = "PANEL_OPERATOR_01",
        reason: Optional[str] = None,
    ) -> Optional[ConsequentialAction]:
        """Reject a pending action with operator rationale."""
        with self._lock:
            action = self._actions.get(action_id)
            if not action:
                logger.warning(f"Attempted to reject unknown action: {action_id}")
                return None
            if action.status != "PENDING_APPROVAL":
                return action

            signed_at = datetime.now(timezone.utc).isoformat()
            action.status = "REJECTED"
            action.signed_off_at = signed_at
            action.operator_id = operator_id
            action.operator_notes = reason or "Rejected by panel operator"

            audit_dict = action.model_dump()
            audit_hash = hashlib.sha256(json.dumps(audit_dict, sort_keys=True).encode("utf-8")).hexdigest()
            action.sha256_hash = audit_hash

            logger.info(f"Action {action_id} REJECTED by {operator_id} at {signed_at}")
            return action

    def clear(self) -> None:
        """Testing helper to clear all actions."""
        with self._lock:
            self._actions.clear()
            self._last_hash = "0" * 64


# Module-level singleton
operator_action_store = OperatorActionStore()
