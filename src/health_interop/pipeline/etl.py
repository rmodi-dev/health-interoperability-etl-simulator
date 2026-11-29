"""Pipeline orchestrator: one callable that chains the full ETL.

gate -> curate -> promote -> project -> persist

Each sub-step is idempotent, so the whole chain is idempotent. The caller owns
the transaction (we never commit).

All data is SYNTHETIC.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from health_interop.core.curate import curate_parents
from health_interop.core.promote import promote
from health_interop.db.models import LabResult, StagedLabResult
from health_interop.dq.gate import run_gate
from health_interop.fhir.writer import write_bundle


@dataclass(frozen=True)
class PipelineOutcome:
    """Result of one pipeline run, for logging/telemetry by the caller."""

    disposition: str
    finding_count: int
    core_result_id: str | None
    fhir_rows_inserted: int


def run_pipeline(session: Session, staged: StagedLabResult) -> PipelineOutcome:
    """Run the full ETL pipeline on one staged result.

    Returns:
        PipelineOutcome with disposition, finding count, core result ID (if promoted),
        and FHIR rows inserted.
    """
    # 1. Gate: evaluate rules, persist findings, set disposition
    gate_outcome = run_gate(session, staged)

    # 2. If quarantined, stop here
    if gate_outcome.disposition != "passed":
        return PipelineOutcome(
            disposition=gate_outcome.disposition,
            finding_count=gate_outcome.finding_count,
            core_result_id=None,
            fhir_rows_inserted=0,
        )

    # 3. Curate: upsert core parents (Patient, LabOrder, Specimen)
    patient, order, specimen = curate_parents(session, staged)

    # 4. Promote: insert core.lab_result (idempotent)
    result: LabResult = promote(
        session,
        staged=staged,
        patient=patient,
        lab_order=order,
        specimen=specimen,
    )

    # 5. Project + Persist: build FHIR bundle, write to fhir.resource
    fhir_rows = write_bundle(
        session,
        result=result,
        patient=patient,
        lab_order=order,
        specimen=specimen,
    )

    return PipelineOutcome(
        disposition=gate_outcome.disposition,
        finding_count=gate_outcome.finding_count,
        core_result_id=str(result.id),
        fhir_rows_inserted=fhir_rows,
    )
