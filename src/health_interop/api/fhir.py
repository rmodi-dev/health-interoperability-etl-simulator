"""FHIR R4B read endpoints: serve persisted resources from fhir.resource.

Reads the resources written by Stage 4's fhir.writer. For a logical id, returns
the latest version (created_at DESC, version_id ASC as a deterministic
tiebreak, since Postgres now() is transaction-start). All data is SYNTHETIC.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from health_interop.api.app import get_session
from health_interop.db.models import FhirResource

router = APIRouter(prefix="/fhir", tags=["fhir"])

_VALID_TYPES = {"Observation", "Patient", "Encounter", "Specimen"}


def _latest(session: Session, resource_type: str, logical_id: uuid.UUID) -> dict[str, Any] | None:
    row = (
        session.execute(
            select(FhirResource)
            .where(
                FhirResource.resource_type == resource_type,
                FhirResource.logical_id == str(logical_id),
            )
            .order_by(FhirResource.created_at.desc(), FhirResource.version_id.asc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    return row.payload if row is not None else None


@router.get("/Observation/{logical_id}")
def get_observation(
    logical_id: uuid.UUID,
    session: Session = Depends(get_session),  # noqa: B008
) -> dict[str, Any]:
    payload = _latest(session, "Observation", logical_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="Observation not found")
    return payload


@router.get("/Observation")
def list_observations(
    session: Session = Depends(get_session),  # noqa: B008
    limit: int = 50,
    patient: uuid.UUID | None = None,
) -> list[dict[str, Any]]:
    """List the latest version of every persisted Observation (DISTINCT ON logical_id).
    Optionally filter by patient logical id (JSONB path operator on subject.reference).
    """
    stmt = (
        select(FhirResource)
        .where(FhirResource.resource_type == "Observation")
        .order_by(FhirResource.logical_id, FhirResource.created_at.desc())
        .distinct(FhirResource.logical_id)
        .limit(limit)
    )
    if patient is not None:
        # Postgres JSONB path operator: payload #>> '{subject,reference}' = 'Patient/<uuid>'
        stmt = stmt.where(
            FhirResource.payload["subject"]["reference"].astext == f"Patient/{patient}"
        )
    rows = session.execute(stmt).scalars().all()
    return [r.payload for r in rows]


@router.get("/{resource_type}/{logical_id}")
def get_resource(
    resource_type: str,
    logical_id: uuid.UUID,
    session: Session = Depends(get_session),  # noqa: B008
) -> dict[str, Any]:
    if resource_type not in _VALID_TYPES:
        raise HTTPException(status_code=404, detail="Unsupported resource type")
    payload = _latest(session, resource_type, logical_id)
    if payload is None:
        raise HTTPException(status_code=404, detail=f"{resource_type} not found")
    return payload
