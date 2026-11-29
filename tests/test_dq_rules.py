"""Unit tests for the DQA rule engine. No DB, no flush, no sockets.

StagedLabResult objects are constructed in-memory; because we never call
session.flush(), the FK graph is irrelevant here (this is the trap that bit the
writer tests - avoided by keeping rules pure).

All clinical values are SYNTHETIC.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from health_interop.db.models import StagedLabResult
from health_interop.dq.rules import evaluate, has_blocking

NOW = datetime(2026, 11, 26, 7, 30, tzinfo=UTC)


def _staged(**overrides) -> StagedLabResult:
    base = {
        "source_locator": "OBX-1",
        "patient_identifier": "SYN-MRN-0001",
        "test_code": "718-7",
        "test_code_system": "http://loinc.org",
        "value_numeric": Decimal("13.5"),
        "unit_code": "g/dL",
        "abnormal_flag": "N",
        "result_status": "F",
        "observed_at": NOW,
    }
    base.update(overrides)
    return StagedLabResult(**base)


def test_clean_result_yields_no_findings() -> None:
    assert evaluate(_staged()) == []


def test_missing_patient_identifier_is_blocking() -> None:
    findings = evaluate(_staged(patient_identifier=""))
    assert [f.rule_code for f in findings] == ["DQA-001"]
    assert has_blocking(findings) is True


def test_missing_test_code_is_blocking() -> None:
    findings = evaluate(_staged(test_code=""))
    assert [f.rule_code for f in findings] == ["DQA-002"]
    assert has_blocking(findings) is True


def test_non_loinc_system_is_warning_not_blocking() -> None:
    findings = evaluate(_staged(test_code_system="http://example.org"))
    assert [f.rule_code for f in findings] == ["DQA-003"]
    assert findings[0].severity == "warning"
    assert has_blocking(findings) is False


def test_no_value_at_all_is_blocking() -> None:
    findings = evaluate(_staged(value_numeric=None, value_text=None))
    assert [f.rule_code for f in findings] == ["DQA-004"]
    assert has_blocking(findings) is True


def test_text_value_satisfies_completeness() -> None:
    findings = evaluate(_staged(value_numeric=None, value_text="POSITIVE"))
    assert "DQA-004" not in [f.rule_code for f in findings]


def test_unknown_abnormal_flag_is_warning() -> None:
    findings = evaluate(_staged(abnormal_flag="ZZ"))
    assert [f.rule_code for f in findings] == ["DQA-005"]
    assert findings[0].severity == "warning"


def test_future_observed_at_is_warning() -> None:
    future = datetime.now(UTC) + timedelta(days=1)
    findings = evaluate(_staged(observed_at=future))
    assert [f.rule_code for f in findings] == ["DQA-006"]
    assert findings[0].severity == "warning"


def test_multiple_findings_are_collected() -> None:
    findings = evaluate(_staged(patient_identifier="", test_code="", abnormal_flag="ZZ"))
    codes = {f.rule_code for f in findings}
    assert codes == {"DQA-001", "DQA-002", "DQA-005"}
    assert has_blocking(findings) is True
