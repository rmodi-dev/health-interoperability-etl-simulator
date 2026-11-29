"""Promotion: stg.lab_result -> core.lab_result, gated on DQA disposition.

A staged row is promoted to the curated core layer only when the DQA gate has
marked it "passed" (no error-severity findings). Idempotent: re-promoting an
already-promoted staged row returns the existing core row without inserting.

The caller owns the transaction (we never commit). The output LabResult is the
exact object Stage 4's fhir.writer.write_bundle consumes, so the pipeline
chains: stage -> gate -> promote -> project.

All data is SYNTHETIC.
"""

from __future__ import annotations

import uuid
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from health_interop.db.models import (
    UCUM_SYSTEM,
    LabOrder,
    LabResult,
    Patient,
    StagedLabResult,
)
from health_interop.db.models import Specimen as SpecimenModel


def _parse_range(text: str) -> tuple[Decimal | None, Decimal | None]:
    """Parse a HL7 OBX-7 style range "low-high" into two Decimals.

    Returns (None, None) for anything that is not exactly two parseable numbers
    (e.g. "<=16.0", "see note", empty). Absent bounds are acceptable in core.
    """
    if not text:
        return None, None
    parts = text.split("-")
    if len(parts) != 2:
        return None, None
    try:
        low = Decimal(parts[0].strip())
        high = Decimal(parts[1].strip())
    except InvalidOperation:
        return None, None
    return low, high


def promote(
    session: Session,
    *,
    staged: StagedLabResult,
    patient: Patient,
    lab_order: LabOrder,
    specimen: SpecimenModel | None = None,
) -> LabResult:
    """Promote a passed staged result into core. Returns the core LabResult.

    Raises:
        ValueError: if the staged row is not dispositioned "passed", or lacks a
            required observed_at timestamp (core.lab_result.observed_at is NOT NULL).
    """
    if staged.dqa_disposition != "passed":
        raise ValueError(
            f"cannot promote staged result with disposition "
            f"{staged.dqa_disposition!r}; gate must mark it 'passed' first"
        )
    if staged.observed_at is None:
        raise ValueError("staged result has no observed_at; cannot promote to core")

    existing = session.execute(
        select(LabResult).where(LabResult.staged_result_id == staged.id)
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    low, high = _parse_range(staged.reference_range_text or "")
    result = LabResult(
        id=uuid.uuid4(),
        staged_result_id=staged.id,
        patient_id=patient.id,
        lab_order_id=lab_order.id,
        specimen_id=specimen.id if specimen else None,
        test_code=staged.test_code,
        test_code_system=staged.test_code_system,
        test_display=staged.test_display,
        value_numeric=staged.value_numeric,
        value_text=staged.value_text,
        unit_code=staged.unit_code,
        unit_system=UCUM_SYSTEM if staged.unit_code else None,
        reference_low=low,
        reference_high=high,
        abnormal_flag=staged.abnormal_flag,
        result_status=staged.result_status,
        observed_at=staged.observed_at,
        issued_at=staged.issued_at,
    )
    session.add(result)
    session.flush()
    return result
