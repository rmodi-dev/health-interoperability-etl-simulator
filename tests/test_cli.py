"""Integration tests for the CLI pipeline runner.

Seeds staged rows with different dispositions, runs the CLI, asserts correct
ones get processed. FK graph: IngestMessage -> StagedLabResult (flushed in order).

All clinical values are SYNTHETIC.
"""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from health_interop.cli import run_pending
from health_interop.db.models import IngestMessage, LabResult, StagedLabResult

NOW = datetime(2026, 11, 26, 7, 30, tzinfo=UTC)


def _staged(session: Session, disposition: str = "pending") -> StagedLabResult:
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

    staged = StagedLabResult(
        id=uuid.uuid4(),
        raw_message_id=raw.id,
        source_locator="OBX-1",
        patient_identifier="SYN-MRN-0001",
        patient_assigning_authority="SYNTH",
        patient_family_name="SYNTHETIC",
        patient_given_name="Test",
        patient_birth_date=date(1980, 1, 1),
        patient_sex="M",
        filler_order_id="FIL-0001",
        specimen_identifier="SPEC-0001",
        test_code="718-7",
        test_code_system="http://loinc.org",
        value_numeric=Decimal("13.5"),
        unit_code="g/dL",
        result_status="final",
        observed_at=NOW,
        dqa_disposition=disposition,
    )
    session.add(staged)
    session.flush()
    return staged


@pytest.mark.integration
def test_run_pending_processes_only_pending_rows(db_session: Session) -> None:
    # Seed: 2 pending, 1 passed, 1 quarantined
    _staged(db_session, "pending")
    _staged(db_session, "pending")
    _staged(db_session, "passed")
    _staged(db_session, "quarantined")

    summary = run_pending(db_session)

    assert summary.total == 2
    assert summary.passed == 2
    assert summary.quarantined == 0
    assert summary.errors == 0

    # DB state: 2 core results (from the 2 pending)
    assert db_session.execute(select(func.count()).select_from(LabResult)).scalar_one() == 2


@pytest.mark.integration
def test_run_pending_skips_already_processed(db_session: Session) -> None:
    # Seed: 1 pending, run it, run again
    _staged(db_session, "pending")

    first = run_pending(db_session)
    assert first.total == 1
    assert first.passed == 1

    second = run_pending(db_session)
    assert second.total == 0  # no more pending
