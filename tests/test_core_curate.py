"""Integration tests for curation (stg identifiers -> core parents).

FK graph exercised: Patient -> LabOrder -> Specimen, built in dependency order.
The core.lab_result FK is NOT touched here (that is promote's concern, 5.3).

All clinical values are SYNTHETIC.
"""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from health_interop.core.curate import curate_parents
from health_interop.db.models import IngestMessage, LabOrder, Patient, StagedLabResult
from health_interop.db.models import Specimen as SpecimenModel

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
        "dqa_disposition": "passed",
    }
    base.update(overrides)
    staged = StagedLabResult(id=uuid.uuid4(), **base)
    session.add(staged)
    session.flush()
    return staged


def _count(session: Session, model) -> int:
    return session.execute(select(func.count()).select_from(model)).scalar_one()


@pytest.mark.integration
def test_curate_creates_all_three_parents(db_session: Session) -> None:
    staged = _staged(db_session)
    patient, order, specimen = curate_parents(db_session, staged)
    assert patient.identifier_value == "SYN-MRN-0001"
    assert order.patient_id == patient.id
    # Specimen is optional, so guard before accessing attributes
    assert specimen is not None and specimen.lab_order_id == order.id
    assert _count(db_session, Patient) == 1
    assert _count(db_session, LabOrder) == 1
    assert _count(db_session, SpecimenModel) == 1


@pytest.mark.integration
def test_curate_is_idempotent(db_session: Session) -> None:
    staged = _staged(db_session)
    p1, o1, s1 = curate_parents(db_session, staged)
    p2, o2, s2 = curate_parents(db_session, staged)
    assert p1.id == p2.id
    assert o1.id == o2.id
    # Specimen is optional (SpecimenModel | None), so guard before accessing .id
    assert s1 is not None and s2 is not None
    assert s1.id == s2.id
    assert _count(db_session, Patient) == 1


@pytest.mark.integration
def test_curate_matches_existing_patient(db_session: Session) -> None:
    existing = Patient(
        id=uuid.uuid4(),
        identifier_system="SYNTH",
        identifier_value="SYN-MRN-0001",
        sex="M",
    )
    db_session.add(existing)
    db_session.flush()

    staged = _staged(db_session)
    patient, _, _ = curate_parents(db_session, staged)
    assert patient.id == existing.id
    assert _count(db_session, Patient) == 1  # not duplicated


@pytest.mark.integration
def test_curate_requires_patient_identifier(db_session: Session) -> None:
    staged = _staged(db_session, patient_identifier="")
    with pytest.raises(ValueError, match="no patient_identifier"):
        curate_parents(db_session, staged)


@pytest.mark.integration
def test_curate_requires_filler_order(db_session: Session) -> None:
    staged = _staged(db_session, filler_order_id="")
    with pytest.raises(ValueError, match="no filler_order_id"):
        curate_parents(db_session, staged)


@pytest.mark.integration
def test_curate_optional_specimen(db_session: Session) -> None:
    staged = _staged(db_session, specimen_identifier=None)
    patient, order, specimen = curate_parents(db_session, staged)
    assert specimen is None
    assert _count(db_session, SpecimenModel) == 0
    assert _count(db_session, LabOrder) == 1
