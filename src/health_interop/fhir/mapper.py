"""FHIR R4B Observation mapper.

Projects a curated LabResult (with its Patient, LabOrder, and optional Specimen)
into a FHIR R4B Observation resource. Pure mapping logic: no database, no I/O.

Type note (verified against fhir.resources R4B source, build c475c22):
* effectiveDateTime/issued are DateTimeType/InstantType -> pass datetime objects,
  never pre-formatted strings.
* Reference.identifier is an Identifier model, not a dict.
* interpretation is List[CodeableConcept]; referenceRange is
  List[ObservationReferenceRange] with low/high as Quantity.

Implementation note: The Observation is constructed via ``model_validate`` with
a dict to work around Pylance's inability to parse the Pydantic-generated
``__init__`` signature (which causes false "No parameter named..." errors).

All data is SYNTHETIC.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from fhir.resources.R4B.codeableconcept import CodeableConcept
from fhir.resources.R4B.coding import Coding
from fhir.resources.R4B.identifier import Identifier
from fhir.resources.R4B.observation import Observation, ObservationReferenceRange
from fhir.resources.R4B.quantity import Quantity
from fhir.resources.R4B.reference import Reference

from health_interop.db.models import LOINC_SYSTEM, UCUM_SYSTEM

V2_0078_SYSTEM = "http://terminology.hl7.org/CodeSystem/v2-0078"

# FHIR Observation.status vocabulary (closed set). HL7 v2 OBX-11 -> FHIR.
_STATUS_MAP = {
    "F": "final",
    "C": "corrected",
    "A": "amended",
    "P": "preliminary",
    "W": "withdrawn",
    "X": "entered-in-error",
}

# HL7 abnormal flag -> v2-0078 display text.
_FLAG_DISPLAY = {
    "N": "Normal",
    "L": "Low",
    "H": "High",
    "LL": "Critically low",
    "HH": "Critically high",
    "A": "Abnormal",
}


def _map_status(hl7_status: str) -> str:
    return _STATUS_MAP.get(hl7_status, "unknown")


def build_observation(
    *,
    result_id: uuid.UUID,
    test_code: str,
    test_code_system: str = LOINC_SYSTEM,
    test_display: str | None = None,
    value_numeric: Decimal | None = None,
    value_text: str | None = None,
    unit_code: str | None = None,
    unit_system: str | None = UCUM_SYSTEM,
    reference_low: Decimal | None = None,
    reference_high: Decimal | None = None,
    abnormal_flag: str | None = None,
    result_status: str,
    observed_at: datetime,
    issued_at: datetime | None = None,
    patient_id: uuid.UUID | None = None,
    patient_identifier_system: str | None = None,
    patient_identifier_value: str | None = None,
    lab_order_id: uuid.UUID | None = None,
    filler_order_id: str | None = None,
    specimen_id: uuid.UUID | None = None,
    specimen_identifier: str | None = None,
    reference_style: str = "relative",
) -> Observation:
    """Build a FHIR R4B Observation from curated result fields.

    The Observation is returned without an ``id``: the Bundle assembler (Step 4.2)
    owns logical IDs. ``result_id`` is accepted for traceability/parity with the
    curated row but is not stamped onto the resource here.

    Args:
        reference_style: "relative" -> Patient/<uuid> (reads from a server);
            "urn" -> urn:uuid:<uuid> (transaction Bundle entries).

    Raises:
        ValueError: if test_code_system is not LOINC; if neither value is present;
        if observed_at is None.
    """
    if test_code_system != LOINC_SYSTEM:
        raise ValueError(f"test_code_system must be {LOINC_SYSTEM}, got {test_code_system!r}")
    if value_numeric is None and value_text is None:
        raise ValueError("at least one of value_numeric or value_text must be provided")
    if observed_at is None:
        raise ValueError("observed_at is required")

    def _ref(type_name: str, rid: uuid.UUID) -> str:
        if reference_style == "urn":
            return f"urn:uuid:{rid}"
        return f"{type_name}/{rid}"

    code = CodeableConcept(
        coding=[Coding(system=test_code_system, code=test_code, display=test_display)]
    )

    subject: Reference | None = None
    if patient_id is not None:
        subject = Reference(
            reference=_ref("Patient", patient_id),
            identifier=(
                Identifier(system=patient_identifier_system, value=patient_identifier_value)
                if patient_identifier_value
                else None
            ),
        )

    encounter: Reference | None = None
    if lab_order_id is not None:
        encounter = Reference(
            reference=_ref("Encounter", lab_order_id),
            identifier=Identifier(value=filler_order_id) if filler_order_id else None,
        )

    specimen_ref: Reference | None = None
    if specimen_id is not None:
        specimen_ref = Reference(
            reference=_ref("Specimen", specimen_id),
            identifier=Identifier(value=specimen_identifier) if specimen_identifier else None,
        )

    value_quantity: Quantity | None = None
    value_string: str | None = None
    if value_numeric is not None:
        value_quantity = Quantity(
            value=value_numeric,
            unit=unit_code,
            system=unit_system if unit_code else None,
            code=unit_code,
        )
    elif value_text is not None:
        value_string = value_text

    reference_range: list[ObservationReferenceRange] | None = None
    if reference_low is not None and reference_high is not None:
        reference_range = [
            ObservationReferenceRange(
                low=Quantity(
                    value=reference_low, unit=unit_code, system=unit_system, code=unit_code
                ),
                high=Quantity(
                    value=reference_high, unit=unit_code, system=unit_system, code=unit_code
                ),
            )
        ]

    interpretation: list[CodeableConcept] | None = None
    if abnormal_flag:
        flag = abnormal_flag.upper()
        display = _FLAG_DISPLAY.get(flag)
        if display is not None:
            interpretation = [
                CodeableConcept(coding=[Coding(system=V2_0078_SYSTEM, code=flag, display=display)])
            ]

    # Use model_validate with a dict to bypass Pylance's inability to parse
    # the Pydantic-generated __init__ signature (false "No parameter named..." errors).
    payload: dict[str, Any] = {
        "resourceType": "Observation",
        "status": _map_status(result_status),
        "code": code,
        "subject": subject,
        "encounter": encounter,
        "specimen": specimen_ref,
        "effectiveDateTime": observed_at,
        "issued": issued_at,
        "valueQuantity": value_quantity,
        "valueString": value_string,
        "referenceRange": reference_range,
        "interpretation": interpretation,
    }
    return Observation.model_validate(payload)
