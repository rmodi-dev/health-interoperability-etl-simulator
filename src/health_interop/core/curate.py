"""Curation: stg.lab_result identifiers -> core Patient/LabOrder/Specimen.

The bridge between the staging layer (raw HL7 identifiers) and the curated core
layer (FK-keyed entities). Upserts each parent keyed on its business identifier
and returns them in dependency order, ready for promote() (5.3) and the FHIR
bundle (4.2).

Matching note (honest): in synthetic data the MRN is globally unique, so a
patient is matched on identifier_value alone and identifier_system is copied
verbatim from the staged assigning authority (e.g. "SYNTH"). In production you
would match on (system, value); that is a deliberate simplification here, not
an oversight.

The caller owns the transaction (we never commit). All data is SYNTHETIC.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from health_interop.db.models import LabOrder, Patient, StagedLabResult
from health_interop.db.models import Specimen as SpecimenModel


def curate_parents(
    session: Session, staged: StagedLabResult
) -> tuple[Patient, LabOrder, SpecimenModel | None]:
    """Upsert the core parents for one staged result; return (patient, order, specimen).

    Raises:
        ValueError: if the staged row lacks a patient_identifier or filler_order_id
            (these are the business keys for the parent entities).
    """
    if not staged.patient_identifier:
        raise ValueError("cannot curate: staged result has no patient_identifier")
    if not staged.filler_order_id:
        raise ValueError("cannot curate: staged result has no filler_order_id")

    # --- Patient (no FK; match on globally-unique synthetic MRN) ---
    patient = (
        session.execute(
            select(Patient).where(Patient.identifier_value == staged.patient_identifier)
        )
        .scalars()
        .first()
    )
    if patient is None:
        patient = Patient(
            id=uuid.uuid4(),
            identifier_system=staged.patient_assigning_authority,
            identifier_value=staged.patient_identifier,
            family_name=staged.patient_family_name,
            given_name=staged.patient_given_name,
            birth_date=staged.patient_birth_date,
            sex=staged.patient_sex,
        )
        session.add(patient)
        session.flush()

    # --- LabOrder (FK -> patient; match on filler_order_id) ---
    order = (
        session.execute(select(LabOrder).where(LabOrder.filler_order_id == staged.filler_order_id))
        .scalars()
        .first()
    )
    if order is None:
        order = LabOrder(
            id=uuid.uuid4(),
            patient_id=patient.id,
            filler_order_id=staged.filler_order_id,
            source_system=staged.patient_assigning_authority,
        )
        session.add(order)
        session.flush()

    # --- Specimen (FK -> order; optional) ---
    specimen: SpecimenModel | None = None
    if staged.specimen_identifier:
        specimen = (
            session.execute(
                select(SpecimenModel).where(
                    SpecimenModel.specimen_identifier == staged.specimen_identifier,
                    SpecimenModel.lab_order_id == order.id,
                )
            )
            .scalars()
            .first()
        )
        if specimen is None:
            specimen = SpecimenModel(
                id=uuid.uuid4(),
                lab_order_id=order.id,
                specimen_identifier=staged.specimen_identifier,
                collected_at=staged.observed_at,
            )
            session.add(specimen)
            session.flush()

    return patient, order, specimen
