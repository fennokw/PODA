"""Versioned, request-local cognitive handoff; never a grant or hidden state."""
from __future__ import annotations
from dataclasses import dataclass
import json

@dataclass(frozen=True)
class TaskHandoff:
    payload: str

    @classmethod
    def capture(cls, resolution):
        receipts = {r["id"]: r for o in resolution.objectives for r in o.get("receipts", [])}
        receipts.update({r["id"]: r for r in resolution.observations or []})
        data = {
            "schema": 1, "request_id": resolution.request_id,
            "objective_id": resolution.objective_id, "objective_revision": resolution.objective_revision,
            "intent": resolution.resolved_intent, "operation": resolution.operation_mode,
            "constraints": resolution.constraints, "referents": resolution.referents,
            "target": resolution.target_label, "unresolved": resolution.unresolved_references,
            "refresh_required": resolution.required_state_refresh,
            "evidence_ids": [r["id"] for r in resolution.evidence],
            "receipts": [{"id": k, "outcome": r.get("outcome"), "tool": r.get("tool")} for k,r in receipts.items()],
            "rule": "Historical and provisional state only. Refresh current authorization and verify outcomes; no permission transfers."
        }
        return cls(json.dumps(data, ensure_ascii=False, default=str, sort_keys=True))

    def as_dict(self):
        return json.loads(self.payload)
