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
PAT_A = uuid.uuid4()
PAT_B = uuid.uuid4()


def _insert(session: Session, resource_type: str, logical_id: uuid.UUID, payload: dict) -> None:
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
    payload = {
        "resourceType": "Observation",
        "status": "final",
        "code": {"coding": [{"system": "http://loinc.org", "code": "718-7"}]},
    }
    _insert(db_session, "Observation", OBS_ID, payload)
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
    payload = {
        "resourceType": "Observation",
        "status": "final",
        "code": {"coding": [{"system": "http://loinc.org", "code": "718-7"}]},
    }
    _insert(db_session, "Observation", OBS_ID, payload)
    response = client.get("/fhir/Observation")
    assert response.status_code == 200
    codes = {o["code"]["coding"][0]["code"] for o in response.json()}
    assert "718-7" in codes


@pytest.mark.integration
def test_list_observations_filter_by_patient(client: TestClient, db_session: Session) -> None:
    obs_a = uuid.uuid4()
    obs_b = uuid.uuid4()
    payload_a = {
        "resourceType": "Observation",
        "status": "final",
        "code": {"coding": [{"code": "718-7"}]},
        "subject": {"reference": f"Patient/{PAT_A}"},
    }
    payload_b = {
        "resourceType": "Observation",
        "status": "final",
        "code": {"coding": [{"code": "2345-7"}]},
        "subject": {"reference": f"Patient/{PAT_B}"},
    }
    _insert(db_session, "Observation", obs_a, payload_a)
    _insert(db_session, "Observation", obs_b, payload_b)

    # Filter by PAT_A -> only obs_a
    response = client.get(f"/fhir/Observation?patient={PAT_A}")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["code"]["coding"][0]["code"] == "718-7"

    # Filter by PAT_B -> only obs_b
    response = client.get(f"/fhir/Observation?patient={PAT_B}")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["code"]["coding"][0]["code"] == "2345-7"

    # Filter by unknown patient -> empty
    response = client.get(f"/fhir/Observation?patient={uuid.uuid4()}")
    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.integration
def test_get_resource_by_type(client: TestClient, db_session: Session) -> None:
    pat_payload = {"resourceType": "Patient", "status": "active"}
    _insert(db_session, "Patient", PAT_A, pat_payload)
    response = client.get(f"/fhir/Patient/{PAT_A}")
    assert response.status_code == 200
    assert response.json()["resourceType"] == "Patient"
    # unsupported type -> 404
    bad = client.get(f"/fhir/Immunization/{PAT_A}")
    assert bad.status_code == 404
