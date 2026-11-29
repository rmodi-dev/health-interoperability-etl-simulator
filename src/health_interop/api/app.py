"""FastAPI application: read-only access to curated core data + FHIR resources.

Exposes quality-gated lab results (curated) and their FHIR R4B projections.
All data is SYNTHETIC.
"""

from __future__ import annotations

import uuid
from collections.abc import Generator

from fastapi import Depends, FastAPI, HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from health_interop.config import Settings
from health_interop.db.models import LabOrder, LabResult, Patient, Specimen
from health_interop.db.session import build_session_factory, session_scope

app = FastAPI(
    title="Health Interoperability ETL Simulator API",
    description="Read-only API for curated, quality-gated lab results.",
    version="0.1.0",
)


def get_session() -> Generator[Session, None, None]:
    """Dependency that yields a SQLAlchemy session for the request duration."""
    settings = Settings()
    engine = create_engine(settings.database_url)
    factory = build_session_factory(engine)
    with session_scope(factory) as session:
        yield session


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/results/{result_id}")
def get_curated_result(
    result_id: uuid.UUID,
    session: Session = Depends(get_session),  # noqa: B008
) -> dict:
    """Fetch a curated lab result by ID, including patient, order, and specimen context."""
    result = session.get(LabResult, result_id)
    if not result:
        raise HTTPException(status_code=404, detail="Result not found")

    patient = session.get(Patient, result.patient_id)
    order = session.get(LabOrder, result.lab_order_id)
    specimen = session.get(Specimen, result.specimen_id) if result.specimen_id else None

    return {
        "result_id": str(result.id),
        "test_code": result.test_code,
        "test_display": result.test_display,
        "value_numeric": float(result.value_numeric) if result.value_numeric else None,
        "value_text": result.value_text,
        "unit_code": result.unit_code,
        "result_status": result.result_status,
        "observed_at": result.observed_at.isoformat() if result.observed_at else None,
        "patient": {
            "id": str(patient.id),
            "identifier_system": patient.identifier_system,
            "identifier_value": patient.identifier_value,
            "family_name": patient.family_name,
            "given_name": patient.given_name,
        }
        if patient
        else None,
        "lab_order": {
            "id": str(order.id),
            "filler_order_id": order.filler_order_id,
            "source_system": order.source_system,
        }
        if order
        else None,
        "specimen": {
            "id": str(specimen.id),
            "specimen_identifier": specimen.specimen_identifier,
            "type_code": specimen.type_code,
        }
        if specimen
        else None,
    }


# Mount the FHIR read router after the curated endpoints are defined.
from health_interop.api.fhir import router as fhir_router  # noqa: E402

app.include_router(fhir_router)
