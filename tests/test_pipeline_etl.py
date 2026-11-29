"""Integration tests for the pipeline orchestrator.

Tests the full chain: gate -> curate -> promote -> project -> persist.
FK graph: IngestMessage -> StagedLabResult (flushed in order).

All clinical values are SYNTHETIC.
"""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from health_interop.db.models import (
    FhirResource,
    IngestMessage,
    LabResult,
    StagedLabResult,
)
from health_interop.pipeline.etl import run_pipeline

NOW = datetime(2026, 11, 26, 7, 30, tzinfo=UTC)


def _staged(session: Session, **overrides) -> StagedLabResult:
    raw = IngestMessage(
        id=uuid.uuid4(),
        channel="hl7_mllp",
        source_system="SYNTH_LIS",
        external_control_id=f"CTRL-{uuid.uuid4().hex[:6]}",
        payload="MSH|^~\\&|SYNTH_LIS|LAB|SYNTH_EMR|CLINIC|20261126080000||ORU^R01|CTRL-0001|P|2.5.1\r",
        payload_sha256="a" * 64,
        byte_length=100,
        transport_meta={},
        ingest_status="parsed",
    )
    session.add(raw)
    session.flush()

    base = {
        "raw_message_id": raw.id,
        "source_locator": "OBX-1",
        "patient_identifier": "SYN-MRN-0001",
        "patient_assigning_authority": "SYNTH",
        "patient_family_name": "SYNTHETIC",
        "patient_given_name": "Test",
        "patient_birth_date": date(1980, 1, 1),
        "patient_sex": "M",
        "filler_order_id": "FIL-0001",
        "specimen_identifier": "SPEC-0001",
        "test_code": "718-7",
        "test_code_system": "http://loinc.org",
        "value_numeric": Decimal("13.5"),
        "unit_code": "g/dL",
        "result_status": "final",
        "observed_at": NOW,
        "dqa_disposition": "pending",
    }
    base.update(overrides)
    staged = StagedLabResult(id=uuid.uuid4(), **base)
    session.add(staged)
    session.flush()
    return staged


def _count(session: Session, model) -> int:
    return session.execute(select(func.count()).select_from(model)).scalar_one()


@pytest.mark.integration
def test_pipeline_passes_clean_result(db_session: Session) -> None:
    staged = _staged(db_session)
    outcome = run_pipeline(db_session, staged)
    assert outcome.disposition == "passed"
    assert outcome.finding_count == 0
    assert outcome.core_result_id is not None
    assert outcome.fhir_rows_inserted == 4
    # DB state: 1 core result, 4 FHIR resources
    assert _count(db_session, LabResult) == 1
    assert _count(db_session, FhirResource) == 4


@pytest.mark.integration
def test_pipeline_quarantines_blocked_result(db_session: Session) -> None:
    staged = _staged(db_session, patient_identifier="")  # triggers DQA-001 (error)
    outcome = run_pipeline(db_session, staged)
    assert outcome.disposition == "quarantined"
    assert outcome.finding_count >= 1
    assert outcome.core_result_id is None
    assert outcome.fhir_rows_inserted == 0
    # DB state: no core result, no FHIR resources
    assert _count(db_session, LabResult) == 0
    assert _count(db_session, FhirResource) == 0
