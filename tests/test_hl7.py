"""Unit tests for the HL7 v2 ORU^R01 parser. No database, no sockets.

All clinical values are SYNTHETIC.
"""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from health_interop.db.repository import StagedResultInput
from health_interop.ingest.hl7 import parse_date, parse_oru_r01, parse_ts

ORU_SINGLE = (
    "MSH|^~\\&|SYNTH_LIS|LAB|SYNTH_EMR|CLINIC|20261126080000||ORU^R01|SYN0001|P|2.5.1\r"
    "PID|1||SYN-MRN-0001^^^SYNTH^MR||SYNTHETIC^Test^A||19800101|M\r"
    "OBR|1|ORD-0001|FIL-0001|718-7^Hemoglobin^LN|||20261126073000\r"
    "OBX|1|NM|718-7^Hemoglobin^LN||13.5|g/dL|12.0-16.0|N|||F\r"
)


def _one(payload: str) -> StagedResultInput:
    results = parse_oru_r01(payload)
    assert len(results) == 1
    return results[0]


def test_parses_single_numeric_obx() -> None:
    staged = _one(ORU_SINGLE)
    assert staged.source_locator == "OBX-1"
    assert staged.patient_identifier == "SYN-MRN-0001"
    assert staged.patient_assigning_authority == "SYNTH"
    assert staged.patient_family_name == "SYNTHETIC"
    assert staged.patient_given_name == "Test"
    assert staged.patient_birth_date == date(1980, 1, 1)
    assert staged.patient_sex == "M"
    assert staged.placer_order_id == "ORD-0001"
    assert staged.filler_order_id == "FIL-0001"
    assert staged.test_code == "718-7"
    assert staged.test_code_system == "http://loinc.org"
    assert staged.test_display == "Hemoglobin"
    assert staged.unit_code == "g/dL"
    assert staged.reference_range_text == "12.0-16.0"
    assert staged.abnormal_flag == "N"
    assert staged.result_status == "final"


def test_value_is_decimal_not_float() -> None:
    staged = _one(ORU_SINGLE)
    assert isinstance(staged.value_numeric, Decimal)
    assert not isinstance(staged.value_numeric, float)
    assert staged.value_numeric == Decimal("13.5")


def test_negative_value_is_decimal() -> None:
    payload = ORU_SINGLE.replace("||13.5|", "||-1.5|")
    staged = _one(payload)
    assert staged.value_numeric == Decimal("-1.5")


def test_non_numeric_falls_back_to_text() -> None:
    payload = ORU_SINGLE.replace("||13.5|", "||ERROR|")
    staged = _one(payload)
    assert staged.value_numeric is None
    assert staged.value_text == "ERROR"


def test_text_obx_keeps_value_as_text() -> None:
    payload = ORU_SINGLE.replace("|NM|", "|ST|").replace("||13.5|", "||POSITIVE|")
    staged = _one(payload)
    assert staged.value_numeric is None
    assert staged.value_text == "POSITIVE"


def test_empty_value_yields_no_value() -> None:
    payload = ORU_SINGLE.replace("||13.5|", "|||")
    staged = _one(payload)
    assert staged.value_numeric is None
    assert staged.value_text is None


def test_parses_multiple_obx_with_set_ids() -> None:
    payload = ORU_SINGLE + "OBX|2|NM|2345-7^Glucose^LN||5.5|mmol/L|3.9-6.1|N|||F\r"
    results = parse_oru_r01(payload)
    assert len(results) == 2
    assert results[0].source_locator == "OBX-1"
    assert results[1].source_locator == "OBX-2"
    assert results[1].test_code == "2345-7"
    assert results[1].value_numeric == Decimal("5.5")
    # demographics/order context is inherited by the second OBX
    assert results[1].patient_identifier == "SYN-MRN-0001"
    assert results[1].filler_order_id == "FIL-0001"


def test_timestamps_are_aware_utc() -> None:
    staged = _one(ORU_SINGLE)
    assert staged.observed_at == datetime(2026, 11, 26, 7, 30, tzinfo=UTC)
    assert staged.observed_at is not None
    assert staged.observed_at.tzinfo is not None


def test_missing_demographics_still_parses() -> None:
    payload = (
        "MSH|^~\\&|SYNTH_LIS|LAB|SYNTH_EMR|CLINIC|20261126080000||ORU^R01|SYN0002|P|2.5.1\r"
        "OBR|1|ORD-0002|FIL-0002|718-7^Hemoglobin^LN|||20261126073000\r"
        "OBX|1|NM|718-7^Hemoglobin^LN||13.5|g/dL||N|||F\r"
    )
    staged = _one(payload)
    assert staged.patient_identifier == ""
    assert staged.test_code == "718-7"
    assert staged.value_numeric == Decimal("13.5")


def test_status_codes_map_to_vocabulary() -> None:
    for code, expected in (("F", "final"), ("C", "corrected"), ("P", "preliminary")):
        payload = ORU_SINGLE.replace("|N|||F\r", f"|N|||{code}\r")
        staged = _one(payload)
        assert staged.result_status == expected


def test_parse_ts_and_parse_date_helpers() -> None:
    assert parse_ts("20261126073000") == datetime(2026, 11, 26, 7, 30, tzinfo=UTC)
    assert parse_ts("20261126") == datetime(2026, 11, 26, 0, 0, tzinfo=UTC)
    assert parse_ts("bad") is None
    assert parse_date("19800101") == date(1980, 1, 1)
    assert parse_date("1980") is None


def test_rejects_non_msh_payload() -> None:
    with pytest.raises(ValueError, match="MSH"):
        parse_oru_r01("PID|1||X")
