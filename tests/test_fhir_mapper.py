"""Unit tests for the FHIR R4B Observation mapper. No DB, no sockets.

All clinical values are SYNTHETIC.

Assertions avoid exact datetime/Decimal wire-format checks (fhir.resources stores
those as typed objects; their serialized form is not asserted here) - we check
presence and value-equivalence instead.
"""

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from fhir.resources.R4B.observation import Observation

from health_interop.db.models import LOINC_SYSTEM, UCUM_SYSTEM
from health_interop.fhir.mapper import build_observation

NOW = datetime(2026, 11, 26, 7, 30, tzinfo=UTC)
RESULT_ID = uuid.uuid4()
PATIENT_ID = uuid.uuid4()
ORDER_ID = uuid.uuid4()
SPECIMEN_ID = uuid.uuid4()


def _defaults(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "result_id": RESULT_ID,
        "test_code": "718-7",
        "test_display": "Hemoglobin",
        "value_numeric": Decimal("13.5"),
        "unit_code": "g/dL",
        "result_status": "F",
        "observed_at": NOW,
        "patient_id": PATIENT_ID,
        "patient_identifier_system": "urn:health-interop:synthetic:mrn",
        "patient_identifier_value": "SYN-MRN-0001",
        "lab_order_id": ORDER_ID,
        "filler_order_id": "FIL-0001",
        "specimen_id": SPECIMEN_ID,
        "specimen_identifier": "SPEC-0001",
    }
    base.update(overrides)
    return base


def test_build_observation_numeric() -> None:
    obs = build_observation(**_defaults())
    assert isinstance(obs, Observation)
    assert obs.status == "final"
    assert obs.code.coding is not None
    assert obs.code.coding[0].system == LOINC_SYSTEM
    assert obs.code.coding[0].code == "718-7"
    assert obs.code.coding[0].display == "Hemoglobin"
    assert obs.valueQuantity is not None
    assert obs.valueQuantity.value == Decimal("13.5")
    assert obs.valueQuantity.unit == "g/dL"
    assert obs.valueQuantity.system == UCUM_SYSTEM
    assert obs.valueQuantity.code == "g/dL"
    assert obs.valueString is None


def test_build_observation_text_value() -> None:
    obs = build_observation(**_defaults(value_numeric=None, value_text="POSITIVE"))
    assert obs.valueQuantity is None
    assert obs.valueString == "POSITIVE"


def test_build_observation_requires_value() -> None:
    with pytest.raises(ValueError, match="at least one of value_numeric or value_text"):
        build_observation(**_defaults(value_numeric=None, value_text=None))


def test_build_observation_requires_observed_at() -> None:
    with pytest.raises(ValueError, match="observed_at is required"):
        build_observation(**_defaults(observed_at=None))


def test_build_observation_requires_loinc() -> None:
    with pytest.raises(ValueError, match="test_code_system must be"):
        build_observation(**_defaults(test_code_system="http://example.org"))


def test_build_observation_status_mapping() -> None:
    for hl7, fhir in [
        ("F", "final"),
        ("C", "corrected"),
        ("P", "preliminary"),
        ("X", "entered-in-error"),
    ]:
        obs = build_observation(**_defaults(result_status=hl7))
        assert obs.status == fhir


def test_build_observation_unknown_status() -> None:
    obs = build_observation(**_defaults(result_status="Z"))
    assert obs.status == "unknown"


def test_build_observation_references() -> None:
    obs = build_observation(**_defaults())
    assert obs.subject is not None
    assert obs.subject.reference == f"Patient/{PATIENT_ID}"
    assert obs.subject.identifier is not None
    assert obs.subject.identifier.system == "urn:health-interop:synthetic:mrn"
    assert obs.subject.identifier.value == "SYN-MRN-0001"
    assert obs.encounter is not None
    assert obs.encounter.reference == f"Encounter/{ORDER_ID}"
    assert obs.encounter.identifier is not None
    assert obs.encounter.identifier.value == "FIL-0001"
    assert obs.specimen is not None
    assert obs.specimen.reference == f"Specimen/{SPECIMEN_ID}"
    assert obs.specimen.identifier is not None
    assert obs.specimen.identifier.value == "SPEC-0001"


def test_build_observation_no_patient() -> None:
    obs = build_observation(**_defaults(patient_id=None))
    assert obs.subject is None


def test_build_observation_effective_datetime_present() -> None:
    obs = build_observation(**_defaults())
    assert obs.effectiveDateTime is not None


def test_build_observation_issued_datetime_present() -> None:
    issued = datetime(2026, 11, 26, 8, 0, tzinfo=UTC)
    obs = build_observation(**_defaults(issued_at=issued))
    assert obs.issued is not None


def test_build_observation_reference_range() -> None:
    obs = build_observation(
        **_defaults(reference_low=Decimal("12.0"), reference_high=Decimal("16.0"))
    )
    assert obs.referenceRange is not None
    assert len(obs.referenceRange) == 1
    assert obs.referenceRange[0].low is not None
    assert obs.referenceRange[0].low.value == Decimal("12.0")
    assert obs.referenceRange[0].high is not None
    assert obs.referenceRange[0].high.value == Decimal("16.0")


def test_build_observation_no_reference_range_if_partial() -> None:
    obs = build_observation(**_defaults(reference_low=Decimal("12.0"), reference_high=None))
    assert obs.referenceRange is None


def test_build_observation_interpretation_normal() -> None:
    obs = build_observation(**_defaults(abnormal_flag="N"))
    assert obs.interpretation is not None
    assert obs.interpretation[0].coding is not None
    assert obs.interpretation[0].coding[0].code == "N"
    assert obs.interpretation[0].coding[0].display == "Normal"


def test_build_observation_interpretation_high() -> None:
    obs = build_observation(**_defaults(abnormal_flag="H"))
    assert obs.interpretation is not None
    assert obs.interpretation[0].coding is not None
    assert obs.interpretation[0].coding[0].code == "H"


def test_build_observation_no_interpretation_if_absent() -> None:
    obs = build_observation(**_defaults(abnormal_flag=None))
    assert obs.interpretation is None


def test_build_observation_serializes_to_json() -> None:
    obs = build_observation(**_defaults())
    payload = obs.model_dump(mode="json", exclude_none=True)
    assert payload["resourceType"] == "Observation"
    assert payload["status"] == "final"
    assert payload["code"]["coding"][0]["code"] == "718-7"
    assert "valueQuantity" in payload
    # Robust to Decimal->str or Decimal->float JSON rendering.
    assert Decimal(str(payload["valueQuantity"]["value"])) == Decimal("13.5")
