"""Integration tests for DQA gating. No fhir.resources, no core.lab_result.

FK chain built: IngestMessage -> StagedLabResult (flushed in order). We stop at
stg because the gate operates before promotion, so the staged_result_id FK that
caused earlier writer-test failures is never exercised here.

All clinical values are SYNTHETIC.
"""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from health_interop.db.models import DqaFinding, IngestMessage, StagedLabResult
from health_interop.dq.gate import run_gate

NOW = datetime(2026, 11, 26, 7, 30, tzinfo=UTC)


def _staged(session: Session) -> StagedLabResult:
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
        test_code="718-7",
        test_code_system="http://loinc.org",
        value_numeric=Decimal("13.5"),
        unit_code="g/dL",
        abnormal_flag="N",
        result_status="final",
        observed_at=NOW,
        dqa_disposition="pending",
    )
    session.add(staged)
    session.flush()
    return staged


def _finding_count(session: Session, staged: StagedLabResult) -> int:
    return session.execute(
        select(func.count()).select_from(DqaFinding).where(DqaFinding.staged_result_id == staged.id)
    ).scalar_one()


@pytest.mark.integration
def test_clean_result_passes_gate(db_session: Session) -> None:
    staged = _staged(db_session)
    outcome = run_gate(db_session, staged)
    assert outcome.disposition == "passed"
    assert outcome.blocking is False
    assert outcome.finding_count == 0
    assert _finding_count(db_session, staged) == 0
    assert staged.dqa_disposition == "passed"


@pytest.mark.integration
def test_blocking_finding_quarantines(db_session: Session) -> None:
    staged = _staged(db_session)
    staged.patient_identifier = ""  # triggers DQA-001 (error)
    outcome = run_gate(db_session, staged)
    assert outcome.disposition == "quarantined"
    assert outcome.blocking is True
    assert outcome.finding_count == 1
    assert _finding_count(db_session, staged) == 1
    assert staged.dqa_disposition == "quarantined"


@pytest.mark.integration
def test_warning_finding_passes_but_records(db_session: Session) -> None:
    staged = _staged(db_session)
    staged.test_code_system = "http://example.org"  # DQA-003 (warning)
    outcome = run_gate(db_session, staged)
    assert outcome.disposition == "passed"
    assert outcome.blocking is False
    assert outcome.finding_count == 1
    assert _finding_count(db_session, staged) == 1


@pytest.mark.integration
def test_gate_is_idempotent_no_duplicate_findings(db_session: Session) -> None:
    staged = _staged(db_session)
    staged.patient_identifier = ""
    staged.abnormal_flag = "ZZ"  # one error + one warning
    first = run_gate(db_session, staged)
    second = run_gate(db_session, staged)
    assert first.finding_count == 2
    assert second.finding_count == 2
    # delete-then-insert recompute: exactly 2 rows, not 4.
    assert _finding_count(db_session, staged) == 2


@pytest.mark.integration
def test_mixed_severities_quarantine_and_persist_both(db_session: Session) -> None:
    staged = _staged(db_session)
    staged.test_code = ""  # DQA-002 error
    staged.observed_at = datetime.now(UTC) + timedelta(days=1)  # DQA-006 warning
    outcome = run_gate(db_session, staged)
    assert outcome.disposition == "quarantined"
    assert outcome.finding_count == 2
    severities = set(
        db_session.execute(
            select(DqaFinding.severity).where(DqaFinding.staged_result_id == staged.id)
        ).scalars()
    )
    assert severities == {"error", "warning"}
