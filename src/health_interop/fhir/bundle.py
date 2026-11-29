"""FHIR R4B transaction Bundle assembler.

Builds the atomic submission payload for the pipeline: Patient + Encounter
(from the lab order) + optional Specimen + Observation, linked by
urn:uuid fullUrls as required for transaction Bundles.

Implementation note: resources are assembled as plain dicts and validated with
``Model.model_validate``. This is deliberate - FHIR's ``Encounter.class`` field
maps to a Python keyword, so constructor kwargs and attribute assignment both
fight the alias. The JSON dict is the canonical, keyword-free form.

All data is SYNTHETIC.
"""

from __future__ import annotations

import uuid
from typing import Any

from fhir.resources.R4B.bundle import Bundle

from health_interop.db.models import LabOrder, LabResult, Patient
from health_interop.db.models import Specimen as SpecimenModel
from health_interop.fhir.mapper import build_observation


def _fullurl(rid: uuid.UUID) -> str:
    return f"urn:uuid:{rid}"


def build_patient_resource(patient: Patient) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "resourceType": "Patient",
        "id": str(patient.id),
        "identifier": [{"system": patient.identifier_system, "value": patient.identifier_value}],
        "gender": patient.sex.lower() if patient.sex in ("M", "F") else "unknown",
    }
    if patient.family_name or patient.given_name:
        name: dict[str, Any] = {}
        if patient.family_name:
            name["family"] = patient.family_name
        if patient.given_name:
            name["given"] = [patient.given_name]
        payload["name"] = [name]
    if patient.birth_date is not None:
        payload["birthDate"] = patient.birth_date.isoformat()
    return payload


def build_encounter_resource(order: LabOrder, patient: Patient) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "resourceType": "Encounter",
        "id": str(order.id),
        "status": "finished",
        "class": {
            "system": "http://terminology.hl7.org/CodeSystem/v3-ActCode",
            "code": "AMB",
            "display": "ambulatory",
        },
        "subject": {"reference": _fullurl(patient.id)},
    }
    if order.filler_order_id:
        payload["identifier"] = [{"value": order.filler_order_id, "use": "official"}]
    return payload


def build_specimen_resource(specimen: SpecimenModel) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "resourceType": "Specimen",
        "id": str(specimen.id),
        "status": "available",
        "identifier": [{"value": specimen.specimen_identifier}],
    }
    if specimen.type_code:
        payload["type"] = {"coding": [{"code": specimen.type_code}]}
    if specimen.collected_at is not None:
        payload["collection"] = {"collectedDateTime": specimen.collected_at.isoformat()}
    return payload


def _entry(resource: dict[str, Any], rid: uuid.UUID) -> dict[str, Any]:
    return {
        "fullUrl": _fullurl(rid),
        "resource": resource,
        "request": {"method": "POST", "url": resource["resourceType"]},
    }


def build_transaction_bundle(
    *,
    result: LabResult,
    patient: Patient,
    lab_order: LabOrder,
    specimen: SpecimenModel | None = None,
) -> Bundle:
    """Assemble the atomic transaction Bundle for one curated result.

    Entry order is dependency-safe: Patient, Encounter, Specimen, then
    Observation (which references the earlier entries by urn:uuid).
    """
    observation = build_observation(
        result_id=result.id,
        test_code=result.test_code,
        test_code_system=result.test_code_system,
        test_display=result.test_display,
        value_numeric=result.value_numeric,
        value_text=result.value_text,
        unit_code=result.unit_code,
        unit_system=result.unit_system,
        reference_low=result.reference_low,
        reference_high=result.reference_high,
        abnormal_flag=result.abnormal_flag,
        result_status=result.result_status,
        observed_at=result.observed_at,
        issued_at=result.issued_at,
        patient_id=patient.id,
        patient_identifier_system=patient.identifier_system,
        patient_identifier_value=patient.identifier_value,
        lab_order_id=lab_order.id,
        filler_order_id=lab_order.filler_order_id,
        specimen_id=specimen.id if specimen else None,
        specimen_identifier=specimen.specimen_identifier if specimen else None,
        reference_style="urn",
    )
    observation_payload = observation.model_dump(mode="json", exclude_none=True)

    entries: list[dict[str, Any]] = [
        _entry(build_patient_resource(patient), patient.id),
        _entry(build_encounter_resource(lab_order, patient), lab_order.id),
    ]
    if specimen is not None:
        entries.append(_entry(build_specimen_resource(specimen), specimen.id))
    entries.append(_entry(observation_payload, result.id))

    return Bundle.model_validate(
        {"resourceType": "Bundle", "type": "transaction", "entry": entries}
    )
