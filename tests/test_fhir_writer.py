"""Integration tests for the FHIR persistence writer.

The ORM object graph (Patient -> LabOrder -> Specimen -> IngestMessage ->
StagedLabResult -> LabResult) is built in-memory and flushed in dependency
order; the writer then projects and persists it. Marked `integration`: skips
when no database is reachable.

All clinical values are SYNTHETIC.
"""

import hashlib
import json
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from health_interop.db.models import (
    FhirResource,
    IngestMessage,
    LabOrder,
    LabResult,
    Patient,
    StagedLabResult,
)
from health_interop.db.models import Specimen as SpecimenModel
from health_interop.fhir.writer import write_bundle

NOW = datetime(2026, 11, 26, 7, 30, tzinfo=UTC)

# Type alias for the in-memory graph tuple.
Graph = tuple[LabResult, Patient, LabOrder, SpecimenModel]


def _graph(session: Session) -> Graph:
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

    # LabResult.staged_result_id is a FK to stg.lab_result.id, so we must
    # create the upstream IngestMessage and StagedLabResult first.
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
        result_status="final",
        dqa_disposition="passed",
    )
    session.add(staged)
    session.flush()

    result = LabResult(
        id=uuid.uuid4(),
        staged_result_id=staged.id,
        patient_id=patient.id,
        lab_order_id=order.id,
        specimen_id=specimen.id,
        test_code="718-7",
        test_code_system="http://loinc.org",
        test_display="Hemoglobin",
        value_numeric=Decimal("13.5"),
        unit_code="g/dL",
        unit_system="http://unitsofmeasure.org",
        reference_low=Decimal("12.0"),
        reference_high=Decimal("16.0"),
        abnormal_flag="N",
        result_status="final",
        observed_at=NOW,
    )
    session.add(result)
    session.flush()
    return result, patient, order, specimen


def _write(session: Session, graph: Graph) -> int:
    result, patient, order, specimen = graph
    return write_bundle(
        session,
        result=result,
        patient=patient,
        lab_order=order,
        specimen=specimen,
    )


@pytest.mark.integration
def test_write_bundle_persists_four_resources(db_session: Session) -> None:
    graph = _graph(db_session)
    result, _, _, _ = graph
    inserted = _write(db_session, graph)
    assert inserted == 4
    obs = (
        db_session.execute(
            select(FhirResource).where(
                FhirResource.resource_type == "Observation",
                FhirResource.core_lab_result_id == result.id,
            )
        )
        .scalars()
        .one()
    )
    assert obs.logical_id == str(result.id)
    assert obs.profile_declared is not None


@pytest.mark.integration
def test_write_bundle_is_idempotent(db_session: Session) -> None:
    graph = _graph(db_session)
    first = _write(db_session, graph)
    second = _write(db_session, graph)
    assert first == 4
    assert second == 0


@pytest.mark.integration
def test_all_four_resource_types_present(db_session: Session) -> None:
    graph = _graph(db_session)
    result, patient, order, specimen = graph
    _write(db_session, graph)
    types = set(
        db_session.execute(
            select(FhirResource.resource_type).where(
                FhirResource.logical_id.in_(
                    [
                        str(patient.id),
                        str(order.id),
                        str(specimen.id),
                        str(result.id),
                    ]
                )
            )
        ).scalars()
    )
    assert types == {"Patient", "Encounter", "Specimen", "Observation"}


@pytest.mark.integration
def test_payload_sha256_matches_stored_content(db_session: Session) -> None:
    """Content-addressed versioning proof: digest recomputes from stored payload."""
    graph = _graph(db_session)
    result, _, _, _ = graph
    _write(db_session, graph)
    row = (
        db_session.execute(
            select(FhirResource).where(
                FhirResource.resource_type == "Observation",
                FhirResource.core_lab_result_id == result.id,
            )
        )
        .scalars()
        .one()
    )
    body = json.dumps(row.payload, sort_keys=True, separators=(",", ":"))
    assert hashlib.sha256(body.encode("utf-8")).hexdigest() == row.payload_sha256
    assert row.version_id == row.payload_sha256[:16]
