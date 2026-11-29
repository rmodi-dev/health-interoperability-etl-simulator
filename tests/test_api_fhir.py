"""Integration tests for the FHIR read endpoints.

FhirResource rows are inserted directly (payload JSONB, core_lab_result_id NULL)
so the read path is exercised in isolation, without the ingest->gate->promote
graph and without FK risk. One version per logical id keeps ordering
deterministic (Postgres now() is transaction-start).

All clinical values are SYNTHETIC.
"""

import hashlib
import json
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from health_interop.db.models import FhirResource

OBS_ID = uuid.uuid4()
PAT_ID = uuid.uuid4()


def _payload(resource_type: str, code: str) -> dict:
    return {
        "resourceType": resource_type,
        "status": "final",
        "code": {"coding": [{"system": "http://loinc.org", "code": code}]},
    }


def _insert(session: Session, resource_type: str, logical_id: uuid.UUID, code: str) -> None:
    payload = _payload(resource_type, code)
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    session.add(
        FhirResource(
            id=uuid.uuid4(),
            resource_type=resource_type,
            logical_id=str(logical_id),
            version_id=digest[:16],
            core_lab_result_id=None,
            payload=payload,
            payload_sha256=digest,
            profile_declared="http://hl7.org.au/fhir/core (inspired, not conformant)",
        )
    )
    session.flush()


@pytest.mark.integration
def test_get_observation_returns_persisted_payload(client: TestClient, db_session: Session) -> None:
    _insert(db_session, "Observation", OBS_ID, "718-7")
    response = client.get(f"/fhir/Observation/{OBS_ID}")
    assert response.status_code == 200
    data = response.json()
    assert data["resourceType"] == "Observation"
    assert data["code"]["coding"][0]["code"] == "718-7"


@pytest.mark.integration
def test_get_observation_404_when_absent(client: TestClient) -> None:
    response = client.get(f"/fhir/Observation/{uuid.uuid4()}")
    assert response.status_code == 404


@pytest.mark.integration
def test_list_observations_includes_persisted(client: TestClient, db_session: Session) -> None:
    _insert(db_session, "Observation", OBS_ID, "718-7")
    response = client.get("/fhir/Observation")
    assert response.status_code == 200
    codes = {o["code"]["coding"][0]["code"] for o in response.json()}
    assert "718-7" in codes


@pytest.mark.integration
def test_get_resource_by_type(client: TestClient, db_session: Session) -> None:
    _insert(db_session, "Patient", PAT_ID, "718-7")
    response = client.get(f"/fhir/Patient/{PAT_ID}")
    assert response.status_code == 200
    assert response.json()["resourceType"] == "Patient"
    # unsupported type -> 404
    bad = client.get(f"/fhir/Immunization/{PAT_ID}")
    assert bad.status_code == 404
