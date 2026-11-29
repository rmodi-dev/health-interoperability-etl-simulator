"""FHIR persistence writer: transaction Bundle -> fhir.resource rows.

Decomposes the Step 4.2 Bundle into one row per resource, keyed by
(resource_type, logical_id, version_id). version_id is content-addressed
(first 16 hex chars of the payload SHA-256), so re-writing identical content
is a no-op via ON CONFLICT DO NOTHING.

The caller owns the transaction: this function never commits.

All data is SYNTHETIC.
"""

from __future__ import annotations

import hashlib
import json
import uuid

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from health_interop.db.models import FhirResource, LabOrder, LabResult, Patient
from health_interop.db.models import Specimen as SpecimenModel
from health_interop.fhir.bundle import build_transaction_bundle

# Honest claim: AU Core-inspired profiles, NOT AU Core conformance
# (AU Core is based on FHIR R4; we project R4B).
PROFILE_DECLARED = "http://hl7.org.au/fhir/core (inspired, not conformant)"


def _canonical(resource: dict) -> str:
    """Deterministic JSON for hashing: sorted keys, compact separators."""
    return json.dumps(resource, sort_keys=True, separators=(",", ":"))


def _logical_id_from_fullurl(full_url: str) -> str:
    prefix = "urn:uuid:"
    if not full_url.startswith(prefix):
        raise ValueError(f"unexpected fullUrl format: {full_url!r}")
    return full_url[len(prefix) :]


def write_bundle(
    session: Session,
    *,
    result: LabResult,
    patient: Patient,
    lab_order: LabOrder,
    specimen: SpecimenModel | None = None,
) -> int:
    """Persist the projected Bundle into fhir.resource. Returns rows inserted.

    Idempotent: a second call with unchanged content inserts 0 rows.
    """
    bundle = build_transaction_bundle(
        result=result, patient=patient, lab_order=lab_order, specimen=specimen
    )
    payload = bundle.model_dump(mode="json", exclude_none=True)
    entries = payload.get("entry") or []
    if not entries:
        raise ValueError("bundle produced no entries")

    # Count before and after to get accurate inserted count
    # (psycopg's rowcount is unreliable for ON CONFLICT DO NOTHING)
    count_before = session.execute(select(func.count()).select_from(FhirResource)).scalar_one()

    for entry in entries:
        resource = entry["resource"]
        resource_type = resource["resourceType"]
        logical_id = _logical_id_from_fullurl(entry["fullUrl"])
        body = _canonical(resource)
        digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
        version_id = digest[:16]
        core_lab_result_id = result.id if resource_type == "Observation" else None

        stmt = insert(FhirResource).values(
            id=uuid.uuid4(),
            resource_type=resource_type,
            logical_id=logical_id,
            version_id=version_id,
            core_lab_result_id=core_lab_result_id,
            payload=resource,
            payload_sha256=digest,
            profile_declared=PROFILE_DECLARED,
        )
        stmt = stmt.on_conflict_do_nothing(
            index_elements=["resource_type", "logical_id", "version_id"]
        )
        session.execute(stmt)

    count_after = session.execute(select(func.count()).select_from(FhirResource)).scalar_one()

    return count_after - count_before
