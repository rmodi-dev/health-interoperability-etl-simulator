"""Integration tests for the FastAPI API.

Uses FastAPI's TestClient with the test DB fixture.
All clinical values are SYNTHETIC.
"""

import uuid
from collections.abc import Generator
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from health_interop.api.app import app, get_session
from health_interop.db.models import IngestMessage, LabOrder, LabResult, Patient, StagedLabResult
from health_interop.db.models import Specimen as SpecimenModel

NOW = datetime(2026, 11, 26, 7, 30, tzinfo=UTC)


@pytest.fixture
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """Test client with overridden session dependency."""

    def override_get_session() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_session] = override_get_session
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def _seed_graph(session: Session) -> LabResult:
    patient = Patient(
        id=uuid.uuid4(),
        identifier_system="urn:health-interop:synthetic:mrn",
        identifier_value="SYN-MRN-API-001",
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
        filler_order_id="FIL-API-001",
        source_system="SYNTH_LIS",
    )
    session.add(order)
    session.flush()

    specimen = SpecimenModel(
        id=uuid.uuid4(),
        lab_order_id=order.id,
        specimen_identifier="SPEC-API-001",
        type_code="BLD",
        collected_at=NOW,
    )
    session.add(specimen)
    session.flush()

    raw = IngestMessage(
        id=uuid.uuid4(),
        channel="hl7_mllp",
        source_system="SYNTH_LIS",
        external_control_id="CTRL-API-001",
        payload="MSH|^~\\&|SYNTH_LIS|LAB|SYNTH_EMR|CLINIC|20261126080000||ORU^R01|CTRL-API-001|P|2.5.1\r",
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
        value_numeric=Decimal("13.5"),
        unit_code="g/dL",
        result_status="final",
        observed_at=NOW,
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
        result_status="final",
        observed_at=NOW,
    )
    session.add(result)
    session.flush()
    return result


@pytest.mark.integration
def test_health_check(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.integration
def test_get_curated_result_found(client: TestClient, db_session: Session) -> None:
    result = _seed_graph(db_session)
    response = client.get(f"/results/{result.id}")
    assert response.status_code == 200
    data = response.json()
    assert data["result_id"] == str(result.id)
    assert data["test_code"] == "718-7"
    assert data["value_numeric"] == 13.5
    assert data["patient"]["identifier_value"] == "SYN-MRN-API-001"
    assert data["lab_order"]["filler_order_id"] == "FIL-API-001"
    assert data["specimen"]["specimen_identifier"] == "SPEC-API-001"


@pytest.mark.integration
def test_get_curated_result_not_found(client: TestClient) -> None:
    fake_id = uuid.uuid4()
    response = client.get(f"/results/{fake_id}")
    assert response.status_code == 404
