"""Tests for core promotion. Unit (pure parser) + integration (FK graph).

Integration tests build the FULL dependency chain before promoting, because
core.lab_result has four foreign keys (stg, patient, lab_order, specimen). This
is the FK trap that broke the writer tests at d3c2d61 - pre-empted here.

All clinical values are SYNTHETIC.
"""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from health_interop.core.promote import _parse_range, promote
from health_interop.db.models import (
    IngestMessage,
    LabOrder,
    LabResult,
    Patient,
    StagedLabResult,
)
from health_interop.db.models import Specimen as SpecimenModel

NOW = datetime(2026, 11, 26, 7, 30, tzinfo=UTC)


# --- pure parser: no DB -----------------------------------------------------


def test_parse_range_simple() -> None:
    assert _parse_range("12.0-16.0") == (Decimal("12.0"), Decimal("16.0"))


def test_parse_range_no_dash() -> None:
    assert _parse_range("12.0") == (None, None)


def test_parse_range_malformed() -> None:
    assert _parse_range("abc-def") == (None, None)


def test_parse_range_empty() -> None:
    assert _parse_range("") == (None, None)


# --- promotion: full FK graph ------------------------------------------------


def _graph(session: Session) -> tuple[StagedLabResult, Patient, LabOrder, SpecimenModel]:
    patient = Patient(
        id=uuid.uuid4(),
        identifier_system="urn:health-interop:synthetic:mrn",
        identifier_value=f"SYN-MRN-{uuid.uuid4().hex[:6]}",
        family_name="SYNTHETIC",
        given_name="Test",
        birth_date=date(1980, 1, 1),
        sex="M",
    )
    session.add(patient)
    session.flush()

    order = LabOrder(
        id=uuid.uuid4(),
        patient_id=patient.id,
        filler_order_id=f"FIL-{uuid.uuid4().hex[:6]}",
        source_system="SYNTH_LIS",
    )
    session.add(order)
    session.flush()

    specimen = SpecimenModel(
        id=uuid.uuid4(),
        lab_order_id=order.id,
        specimen_identifier=f"SPEC-{uuid.uuid4().hex[:6]}",
        type_code="BLD",
        collected_at=NOW,
    )
    session.add(specimen)
    session.flush()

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
        patient_identifier=patient.identifier_value,
        test_code="718-7",
        test_code_system="http://loinc.org",
        test_display="Hemoglobin",
        value_numeric=Decimal("13.5"),
        unit_code="g/dL",
        reference_range_text="12.0-16.0",
        abnormal_flag="N",
        result_status="final",
        observed_at=NOW,
        dqa_disposition="pending",
    )
    session.add(staged)
    session.flush()
    return staged, patient, order, specimen


def _core_count(session: Session, staged: StagedLabResult) -> int:
    return session.execute(
        select(func.count()).select_from(LabResult).where(LabResult.staged_result_id == staged.id)
    ).scalar_one()


@pytest.mark.integration
def test_promote_creates_core_result(db_session: Session) -> None:
    staged, patient, order, specimen = _graph(db_session)
    staged.dqa_disposition = "passed"
    result = promote(db_session, staged=staged, patient=patient, lab_order=order, specimen=specimen)
    assert result.staged_result_id == staged.id
    assert result.patient_id == patient.id
    assert result.lab_order_id == order.id
    assert result.specimen_id == specimen.id
    assert result.value_numeric == Decimal("13.5")
    assert result.result_status == "final"
    assert _core_count(db_session, staged) == 1


@pytest.mark.integration
def test_promote_is_idempotent(db_session: Session) -> None:
    staged, patient, order, specimen = _graph(db_session)
    staged.dqa_disposition = "passed"
    first = promote(db_session, staged=staged, patient=patient, lab_order=order, specimen=specimen)
    second = promote(db_session, staged=staged, patient=patient, lab_order=order, specimen=specimen)
    assert first.id == second.id
    assert _core_count(db_session, staged) == 1


@pytest.mark.integration
def test_promote_maps_reference_range(db_session: Session) -> None:
    staged, patient, order, specimen = _graph(db_session)
    staged.dqa_disposition = "passed"
    result = promote(db_session, staged=staged, patient=patient, lab_order=order, specimen=specimen)
    assert result.reference_low == Decimal("12.0")
    assert result.reference_high == Decimal("16.0")
    assert result.unit_system == "http://unitsofmeasure.org"


@pytest.mark.integration
def test_promote_refuses_quarantined(db_session: Session) -> None:
    staged, patient, order, specimen = _graph(db_session)
    staged.dqa_disposition = "quarantined"
    with pytest.raises(ValueError, match="must mark it 'passed'"):
        promote(
            db_session,
            staged=staged,
            patient=patient,
            lab_order=order,
            specimen=specimen,
        )


@pytest.mark.integration
def test_promote_refuses_pending(db_session: Session) -> None:
    staged, patient, order, specimen = _graph(db_session)
    # disposition left as "pending"
    with pytest.raises(ValueError, match="must mark it 'passed'"):
        promote(
            db_session,
            staged=staged,
            patient=patient,
            lab_order=order,
            specimen=specimen,
        )
