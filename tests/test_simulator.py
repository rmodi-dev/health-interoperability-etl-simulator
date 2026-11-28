"""Unit tests for the HL7 v2 simulator message builders. No sockets."""

from health_interop.simulator.hl7_feed import (
    build_empty_obx_value,
    build_malformed_msh,
    build_malformed_obx,
    build_oru_r01,
)


def test_build_oru_r01_default() -> None:
    msg = build_oru_r01()
    assert msg.startswith("MSH|^~\\&|")
    assert "ORU^R01" in msg
    assert "PID|1||" in msg
    assert "OBR|1|" in msg
    assert "OBX|1|NM|" in msg
    assert "718-7^Hemoglobin" in msg
    assert "13.5" in msg
    assert "g/dL" in msg


def test_build_oru_r01_custom_params() -> None:
    msg = build_oru_r01(
        control_id="TEST-001",
        sending_app="CUSTOM_LIS",
        patient_mrn="MRN-999999",
        loinc_code="2345-7",
        loinc_display="Glucose",
        unit="mg/dL",
        value="95.0",
    )
    assert "TEST-001" in msg
    assert "CUSTOM_LIS" in msg
    assert "MRN-999999" in msg
    assert "2345-7^Glucose" in msg
    assert "95.0" in msg
    assert "mg/dL" in msg


def test_build_malformed_msh() -> None:
    msg = build_malformed_msh()
    assert msg.startswith("MSH^~\\&|")  # missing field separator after MSH
    assert "BAD-0001" in msg


def test_build_malformed_obx() -> None:
    msg = build_malformed_obx()
    assert "OBX|1|NM|718-7^Hemoglobin^LN\r" in msg  # truncated OBX


def test_build_empty_obx_value() -> None:
    msg = build_empty_obx_value()
    assert "OBX|1|NM|2345-7^Glucose^LN|||mg/dL" in msg  # empty value field
