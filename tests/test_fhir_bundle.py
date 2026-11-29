"""Unit tests for the FHIR transaction Bundle assembler. No DB, no sockets.

ORM models are constructed in memory (no session) - SQLAlchemy allows this.
All clinical values are SYNTHETIC.
"""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from fhir.resources.R4B.bundle import Bundle
from fhir.resources.R4B.observation import Observation

from health_interop.db.models import LabOrder, LabResult, Patient, Specimen
from health_interop.fhir.bundle import build_transaction_bundle
from health_interop.fhir.mapper import build_observation

PATIENT_ID = uuid.uuid4()
ORDER_ID = uuid.uuid4()
SPECIMEN_ID = uuid.uuid4()
RESULT_ID = uuid.uuid4()
NOW = datetime(2026, 11, 26, 7, 30, tzinfo=UTC)


def _patient() -> Patient:
    return Patient(
        id=PATIENT_ID,
        identifier_system="urn:health-interop:synthetic:mrn",
        identifier_value="SYN-MRN-0001",
        family_name="SYNTHETIC",
        given_name="Test",
        birth_date=date(1980, 1, 1),
        sex="M",
    )


def _order() -> LabOrder:
    return LabOrder(
        id=ORDER_ID,
        patient_id=PATIENT_ID,
        filler_order_id="FIL-0001",
        source_system="SYNTH_LIS",
    )


def _specimen() -> Specimen:
    return Specimen(
        id=SPECIMEN_ID,
        lab_order_id=ORDER_ID,
        specimen_identifier="SPEC-0001",
        type_code="BLD",
        collected_at=NOW,
    )


def _result(with_specimen: bool = True) -> LabResult:
    return LabResult(
        id=RESULT_ID,
        staged_result_id=uuid.uuid4(),
        patient_id=PATIENT_ID,
        lab_order_id=ORDER_ID,
        specimen_id=SPECIMEN_ID if with_specimen else None,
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


def test_bundle_is_transaction_with_four_entries() -> None:
    bundle = build_transaction_bundle(
        result=_result(), patient=_patient(), lab_order=_order(), specimen=_specimen()
    )
    assert isinstance(bundle, Bundle)
    assert bundle.type == "transaction"
    assert bundle.entry is not None
    assert len(bundle.entry) == 4


def test_bundle_omits_specimen_when_absent() -> None:
    bundle = build_transaction_bundle(
        result=_result(with_specimen=False), patient=_patient(), lab_order=_order()
    )
    assert bundle.entry is not None
    assert len(bundle.entry) == 3


def test_entry_order_is_dependency_safe() -> None:
    bundle = build_transaction_bundle(
        result=_result(), patient=_patient(), lab_order=_order(), specimen=_specimen()
    )
    assert bundle.entry is not None
    types = [e.resource.__resource_type__ for e in bundle.entry if e.resource is not None]
    assert types == ["Patient", "Encounter", "Specimen", "Observation"]


def test_fullurls_are_urn_uuid() -> None:
    bundle = build_transaction_bundle(
        result=_result(), patient=_patient(), lab_order=_order(), specimen=_specimen()
    )
    assert bundle.entry is not None
    urls = {e.fullUrl for e in bundle.entry if e.fullUrl is not None}
    assert f"urn:uuid:{PATIENT_ID}" in urls
    assert f"urn:uuid:{RESULT_ID}" in urls


def test_observation_references_match_fullurls() -> None:
    bundle = build_transaction_bundle(
        result=_result(), patient=_patient(), lab_order=_order(), specimen=_specimen()
    )
    assert bundle.entry is not None
    obs_entry = bundle.entry[-1]
    assert obs_entry.resource is not None
    assert isinstance(obs_entry.resource, Observation)
    obs = obs_entry.resource
    assert obs.subject is not None
    assert obs.subject.reference == f"urn:uuid:{PATIENT_ID}"
    assert obs.encounter is not None
    assert obs.encounter.reference == f"urn:uuid:{ORDER_ID}"
    assert obs.specimen is not None
    assert obs.specimen.reference == f"urn:uuid:{SPECIMEN_ID}"


def test_entries_request_post_with_type_url() -> None:
    bundle = build_transaction_bundle(
        result=_result(), patient=_patient(), lab_order=_order(), specimen=_specimen()
    )
    assert bundle.entry is not None
    for entry in bundle.entry:
        assert entry.request is not None
        assert entry.request.method == "POST"
        assert entry.request.url == entry.resource.__resource_type__ if entry.resource else ""


def test_mapper_reference_style_default_is_relative() -> None:
    """Backward compatibility: existing 17 mapper tests rely on this."""
    obs = build_observation(
        result_id=RESULT_ID,
        test_code="718-7",
        value_numeric=Decimal("13.5"),
        result_status="F",
        observed_at=NOW,
        patient_id=PATIENT_ID,
    )
    assert obs.subject is not None
    assert obs.subject.reference == f"Patient/{PATIENT_ID}"


def test_bundle_serializes_to_json() -> None:
    bundle = build_transaction_bundle(
        result=_result(), patient=_patient(), lab_order=_order(), specimen=_specimen()
    )
    payload = bundle.model_dump(mode="json", exclude_none=True)
    assert payload["resourceType"] == "Bundle"
    assert payload["type"] == "transaction"
    assert "entry" in payload
    assert len(payload["entry"]) == 4
