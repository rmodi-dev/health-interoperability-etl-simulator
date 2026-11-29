"""End-to-end smoke test: staged row -> pipeline -> API serve.

Proves the full chain hangs together: gate -> curate -> promote -> project -> persist -> serve.
Uses the same _seed_staged() helper pattern. One transaction per test.

All clinical values are SYNTHETIC.
"""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from health_interop.db.models import FhirResource, IngestMessage, LabResult, StagedLabResult
from health_interop.pipeline.etl import run_pipeline

NOW = datetime(2026, 11, 26, 7, 30, tzinfo=UTC)


def _seed_staged(session: Session) -> StagedLabResult:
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
        patient_identifier="SYN-MRN-E2E-001",
        patient_assigning_authority="SYNTH",
        patient_family_name="SYNTHETIC",
        patient_given_name="EndToEnd",
        patient_birth_date=date(1990, 5, 15),
        patient_sex="F",
        filler_order_id="FIL-E2E-001",
        specimen_identifier="SPEC-E2E-001",
        test_code="2345-7",
        test_code_system="http://loinc.org",
        value_numeric=Decimal("95.0"),
        unit_code="mg/dL",
        result_status="final",
        observed_at=NOW,
        dqa_disposition="pending",
    )
    session.add(staged)
    session.flush()
    return staged


@pytest.mark.integration
def test_e2e_pipeline_and_api(client: TestClient, db_session: Session) -> None:
    # 1. Seed a pending staged row
    staged = _seed_staged(db_session)
    assert staged.dqa_disposition == "pending"

    # 2. Run the pipeline orchestrator
    outcome = run_pipeline(db_session, staged)
    assert outcome.disposition == "passed"
    assert outcome.core_result_id is not None
    assert outcome.fhir_rows_inserted == 4

    # 3. Assert DB state: 1 core result, 4 FHIR resources
    core_id = uuid.UUID(outcome.core_result_id)
    result = db_session.get(LabResult, core_id)
    assert result is not None
    assert result.test_code == "2345-7"
    assert result.value_numeric == Decimal("95.0")

    fhir_count = db_session.execute(select(func.count()).select_from(FhirResource)).scalar_one()
    assert fhir_count == 4

    # 4. Assert API serves the curated result
    resp = client.get(f"/results/{core_id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["test_code"] == "2345-7"
    assert data["value_numeric"] == 95.0
    assert data["patient"]["identifier_value"] == "SYN-MRN-E2E-001"

    # 5. Assert API serves the FHIR Observation (logical_id == core_result_id per bundle.py)
    obs_resp = client.get(f"/fhir/Observation/{core_id}")
    assert obs_resp.status_code == 200
    obs_data = obs_resp.json()
    assert obs_data["resourceType"] == "Observation"
    assert obs_data["code"]["coding"][0]["code"] == "2345-7"
    assert obs_data["valueQuantity"]["value"] == 95.0
