"""DQA rule engine: pure validators over StagedLabResult scalar columns.

Each rule is a (code, title, dimension, severity, check) tuple. A check takes a
StagedLabResult and returns a Finding (or None). No database, no ORM writes, no
fhir.resources - rules are deterministic and unit-testable in isolation.

Severity semantics (consumed by Stage 5.2 gating):
* error   -> blocks promotion to core (quarantine)
* warning -> records the finding but allows promotion
* info    -> advisory only

All data is SYNTHETIC.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from health_interop.db.models import StagedLabResult

# HL7 v2-0078 interpretation codes the simulator emits. "Absent" is not a code:
# the rule guard treats an empty/None flag as "no interpretation" and records no
# finding, so the empty string is intentionally NOT in this set.
VALID_ABNORMAL_FLAGS = {"N", "L", "H", "LL", "HH", "A"}
VALID_RESULT_STATUSES = {"F", "C", "P", "A", "X", "W"}
LOINC_SYSTEM = "http://loinc.org"


@dataclass(frozen=True)
class Finding:
    """One rule violation. Mirrors dq.finding columns (minus id/detected_at)."""

    rule_code: str
    rule_title: str
    dama_dimension: str
    severity: str
    detail: str
    field_name: str | None = None
    observed_value: str | None = None


Check = Callable[[StagedLabResult], Finding | None]


def _completeness_patient(staged: StagedLabResult) -> Finding | None:
    if not staged.patient_identifier:
        return Finding(
            rule_code="DQA-001",
            rule_title="Missing patient identifier",
            dama_dimension="completeness",
            severity="error",
            detail="patient_identifier is empty; result cannot be linked to a subject",
            field_name="patient_identifier",
        )
    return None


def _validity_test_code(staged: StagedLabResult) -> Finding | None:
    if not staged.test_code:
        return Finding(
            rule_code="DQA-002",
            rule_title="Missing test code",
            dama_dimension="completeness",
            severity="error",
            detail="test_code is empty; observation has no LOINC identity",
            field_name="test_code",
        )
    return None


def _validity_test_system(staged: StagedLabResult) -> Finding | None:
    if staged.test_code_system != LOINC_SYSTEM:
        return Finding(
            rule_code="DQA-003",
            rule_title="Non-LOINC test code system",
            dama_dimension="consistency",
            severity="warning",
            detail=f"expected {LOINC_SYSTEM}, got {staged.test_code_system!r}",
            field_name="test_code_system",
            observed_value=staged.test_code_system,
        )
    return None


def _completeness_value_present(staged: StagedLabResult) -> Finding | None:
    if staged.value_numeric is None and staged.value_text is None:
        return Finding(
            rule_code="DQA-004",
            rule_title="No observation value",
            dama_dimension="completeness",
            severity="error",
            detail="both value_numeric and value_text are empty",
            field_name="value_numeric",
        )
    return None


def _validity_abnormal_flag(staged: StagedLabResult) -> Finding | None:
    flag = (staged.abnormal_flag or "").strip()
    if flag and flag not in VALID_ABNORMAL_FLAGS:
        return Finding(
            rule_code="DQA-005",
            rule_title="Unknown abnormal flag",
            dama_dimension="validity",
            severity="warning",
            detail=f"abnormal_flag {flag!r} not in controlled vocabulary",
            field_name="abnormal_flag",
            observed_value=flag,
        )
    return None


def _timeliness_future_observed(staged: StagedLabResult) -> Finding | None:
    observed = staged.observed_at
    if observed is None:
        return None
    if observed.tzinfo is None:
        observed = observed.replace(tzinfo=UTC)
    if observed > datetime.now(UTC):
        return Finding(
            rule_code="DQA-006",
            rule_title="Observation dated in the future",
            dama_dimension="timeliness",
            severity="warning",
            detail=f"observed_at {observed.isoformat()} is later than now",
            field_name="observed_at",
            observed_value=observed.isoformat(),
        )
    return None


RULES: list[tuple[str, Check]] = [
    ("DQA-001", _completeness_patient),
    ("DQA-002", _validity_test_code),
    ("DQA-003", _validity_test_system),
    ("DQA-004", _completeness_value_present),
    ("DQA-005", _validity_abnormal_flag),
    ("DQA-006", _timeliness_future_observed),
]


def evaluate(staged: StagedLabResult) -> list[Finding]:
    """Run every rule against one staged result; return all findings."""
    findings: list[Finding] = []
    for _code, check in RULES:
        finding = check(staged)
        if finding is not None:
            findings.append(finding)
    return findings


def has_blocking(findings: list[Finding]) -> bool:
    """True if any finding is severity=error (blocks promotion to core)."""
    return any(f.severity == "error" for f in findings)
