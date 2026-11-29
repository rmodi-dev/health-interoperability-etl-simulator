"""DQA gating: evaluate rules against a staged row, persist findings, decide disposition.

This is the write-side of Stage 5.1's pure rules. It is idempotent: prior
findings for the staged row are cleared and re-derived, so re-running the gate
never duplicates findings. The caller owns the transaction (we never commit).

Disposition vocabulary (stg.lab_result.dqa_disposition):
* "quarantined" -> at least one error-severity finding; blocks promotion to core
* "passed"      -> no error-severity findings (warnings/info may exist)

All data is SYNTHETIC.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import delete
from sqlalchemy.orm import Session

from health_interop.db.models import DqaFinding, StagedLabResult
from health_interop.dq.rules import evaluate, has_blocking


@dataclass(frozen=True)
class GateOutcome:
    """Result of one gate run, for logging/telemetry by the caller."""

    disposition: str
    finding_count: int
    blocking: bool


def run_gate(session: Session, staged: StagedLabResult) -> GateOutcome:
    """Evaluate rules, persist findings, set dqa_disposition. Returns outcome.

    Idempotent: findings for this staged row are recomputed (delete-then-insert),
    so repeated calls converge to the same state.
    """
    findings = evaluate(staged)
    blocking = has_blocking(findings)

    # Recompute: drop this row's prior findings, then write the current set.
    session.execute(delete(DqaFinding).where(DqaFinding.staged_result_id == staged.id))
    for f in findings:
        session.add(
            DqaFinding(
                id=uuid.uuid4(),
                raw_message_id=staged.raw_message_id,
                staged_result_id=staged.id,
                rule_code=f.rule_code,
                rule_title=f.rule_title,
                dama_dimension=f.dama_dimension,
                severity=f.severity,
                field_name=f.field_name,
                observed_value=f.observed_value,
                detail=f.detail,
            )
        )

    disposition = "quarantined" if blocking else "passed"
    staged.dqa_disposition = disposition
    session.flush()

    return GateOutcome(
        disposition=disposition,
        finding_count=len(findings),
        blocking=blocking,
    )
