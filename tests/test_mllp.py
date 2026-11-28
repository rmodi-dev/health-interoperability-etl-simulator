"""Unit tests for MLLP framing codec.

All tests use synthetic HL7 messages. No network I/O.
"""

import pytest

from health_interop.ingest.mllp import (
    ACK_AA,
    ACK_AE,
    ACK_AR,
    CR,
    EB,
    SB,
    MllpFramingError,
    build_ack,
    parse_msh_fields,
    split_frames,
    unwrap_frame,
    wrap_frame,
)

SYNTHETIC_ORU_R01 = (
    b"MSH|^~\\&|SYNTH_LIS|LAB|SYNTH_EMR|CLINIC|20261126080000||ORU^R01|SYN0001|P|2.5.1\r"
    b"PID|1||SYN-MRN-0001^^^SYNTH^MR||SYNTHETIC^Test^A||19800101|M\r"
    b"OBR|1|ORD-0001|FIL-0001|718-7^Hemoglobin^LN|||20261126073000\r"
    b"OBX|1|NM|718-7^Hemoglobin^LN||13.5|g/dL|12.0-16.0|N|||F\r"
)


def test_wrap_frame_adds_envelope() -> None:
    framed = wrap_frame(SYNTHETIC_ORU_R01)
    assert framed.startswith(SB)
    assert framed.endswith(EB + CR)
    assert SYNTHETIC_ORU_R01 in framed


def test_wrap_frame_rejects_sb_eb() -> None:
    with pytest.raises(MllpFramingError, match="SB=0x0B or EB=0x1C"):
        wrap_frame(b"MSH|^~\\&\x0b")  # contains SB
    with pytest.raises(MllpFramingError, match="SB=0x0B or EB=0x1C"):
        wrap_frame(b"MSH|^~\\&\x1c")  # contains EB


def test_unwrap_frame_strips_envelope() -> None:
    framed = wrap_frame(SYNTHETIC_ORU_R01)
    payload = unwrap_frame(framed)
    assert payload == SYNTHETIC_ORU_R01


def test_unwrap_frame_rejects_bad_start() -> None:
    with pytest.raises(MllpFramingError, match="does not start with SB"):
        unwrap_frame(b"\x00" + SYNTHETIC_ORU_R01 + EB + CR)


def test_unwrap_frame_rejects_bad_end() -> None:
    with pytest.raises(MllpFramingError, match=r"does not end with EB\+CR"):
        unwrap_frame(SB + SYNTHETIC_ORU_R01 + b"\x00\x00")


def test_split_frames_yields_multiple() -> None:
    buffer = wrap_frame(SYNTHETIC_ORU_R01) + wrap_frame(SYNTHETIC_ORU_R01)
    frames = list(split_frames(buffer))
    assert len(frames) == 2
    assert all(f == SYNTHETIC_ORU_R01 for f in frames)


def test_split_frames_ignores_leading_garbage() -> None:
    buffer = b"\x00\x01\x02" + wrap_frame(SYNTHETIC_ORU_R01)
    frames = list(split_frames(buffer))
    assert len(frames) == 1
    assert frames[0] == SYNTHETIC_ORU_R01


def test_split_frames_drops_incomplete_tail() -> None:
    buffer = wrap_frame(SYNTHETIC_ORU_R01) + SB + b"partial"
    frames = list(split_frames(buffer))
    assert len(frames) == 1  # incomplete frame dropped


def test_parse_msh_fields_extracts_control_id() -> None:
    fields = parse_msh_fields(SYNTHETIC_ORU_R01)
    assert fields.control_id == "SYN0001"
    assert fields.message_type == "ORU^R01"
    assert fields.version == "2.5.1"
    assert fields.field_sep == "|"
    assert fields.sending_app == "SYNTH_LIS"
    assert fields.receiving_app == "SYNTH_EMR"


def test_parse_msh_fields_rejects_bad_payload() -> None:
    with pytest.raises(MllpFramingError, match="does not start with 'MSH'"):
        parse_msh_fields(b"PID|1||MRN-001")


def test_build_ack_returns_framed_message() -> None:
    msh = parse_msh_fields(SYNTHETIC_ORU_R01)
    ack = build_ack(msh, ACK_AA)
    assert ack.startswith(SB)
    assert ack.endswith(EB + CR)
    payload = unwrap_frame(ack)
    assert b"MSH|^~\\&" in payload
    assert b"MSA|AA|SYN0001" in payload


def test_build_ack_all_statuses() -> None:
    msh = parse_msh_fields(SYNTHETIC_ORU_R01)
    for status in (ACK_AA, ACK_AE, ACK_AR):
        ack = build_ack(msh, status)
        payload = unwrap_frame(ack)
        assert f"MSA|{status}|SYN0001".encode() in payload


def test_build_ack_rejects_invalid_status() -> None:
    msh = parse_msh_fields(SYNTHETIC_ORU_R01)
    with pytest.raises(ValueError, match="invalid ACK status"):
        build_ack(msh, "XX")
