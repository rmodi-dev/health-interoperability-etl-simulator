"""HL7 v2 ORU^R01 simulator: generates and sends synthetic messages.

Generates valid + malformed ORU^R01 messages and sends them via MLLP to a
listener. Used for load testing, DQA rule validation, and end-to-end smoke
tests.

All data is SYNTHETIC. No real patient data.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import random
import uuid
from datetime import UTC, datetime, timedelta

from health_interop.ingest.mllp import CR, EB, unwrap_frame, wrap_frame

log = logging.getLogger(__name__)

# Synthetic vocabulary
FACILITIES = ["SYNTH_LIS", "SYNTH_LAB", "SYNTH_HOSP"]
RECEIVERS = ["SYNTH_EMR", "SYNTH_CLINIC"]
LOINC_CODES = [
    ("718-7", "Hemoglobin", "g/dL"),
    ("2345-7", "Glucose", "mg/dL"),
    ("2951-2", "Sodium", "mmol/L"),
    ("2823-3", "Potassium", "mmol/L"),
    ("2160-0", "Creatinine", "mg/dL"),
]
ABNORMAL_FLAGS = ["N", "L", "H", "LL", "HH"]
STATUSES = ["F", "C", "P"]


def _ts(dt: datetime) -> str:
    return dt.strftime("%Y%m%d%H%M%S")


def build_oru_r01(
    control_id: str | None = None,
    sending_app: str = "SYNTH_LIS",
    receiving_app: str = "SYNTH_EMR",
    patient_mrn: str | None = None,
    patient_name: str | None = None,
    loinc_code: str = "718-7",
    loinc_display: str = "Hemoglobin",
    unit: str = "g/dL",
    value: str = "13.5",
    abnormal_flag: str = "N",
    status: str = "F",
    filler_order_id: str | None = None,
) -> str:
    """Build a valid ORU^R01 message.

    All parameters are optional; defaults produce a realistic synthetic
    message.
    """
    control_id = control_id or f"SIM-{uuid.uuid4().hex[:8].upper()}"
    patient_mrn = patient_mrn or f"MRN-{random.randint(100000, 999999)}"
    patient_name = patient_name or "SYNTHETIC^Test^A"
    filler_order_id = filler_order_id or f"FIL-{uuid.uuid4().hex[:6].upper()}"
    now = datetime.now(UTC)
    observed = now - timedelta(minutes=random.randint(0, 120))

    msh = (
        f"MSH|^~\\&|{sending_app}|LAB|{receiving_app}|CLINIC|"
        f"{_ts(now)}||ORU^R01|{control_id}|P|2.5.1"
    )
    pid = f"PID|1||{patient_mrn}^^^SYNTH^MR||{patient_name}||19800101|M"
    obr = (
        f"OBR|1|ORD-{uuid.uuid4().hex[:6].upper()}|{filler_order_id}|"
        f"{loinc_code}^{loinc_display}^LN|||{_ts(observed)}"
    )
    obx = (
        f"OBX|1|NM|{loinc_code}^{loinc_display}^LN||{value}|{unit}|"
        f"12.0-16.0|{abnormal_flag}|||{status}"
    )

    return f"{msh}\r{pid}\r{obr}\r{obx}\r"


def build_malformed_msh() -> str:
    """Build a message with a malformed MSH (missing field separator)."""
    now = _ts(datetime.now(UTC))
    return f"MSH^~\\&|SYNTH_LIS|LAB|SYNTH_EMR|CLINIC|{now}||ORU^R01|BAD-0001|P|2.5.1\r"


def build_malformed_obx() -> str:
    """Build a message with an OBX missing required fields."""
    control_id = f"BAD-{uuid.uuid4().hex[:6].upper()}"
    now = _ts(datetime.now(UTC))
    msh = f"MSH|^~\\&|SYNTH_LIS|LAB|SYNTH_EMR|CLINIC|{now}||ORU^R01|{control_id}|P|2.5.1"
    pid = "PID|1||MRN-000001^^^SYNTH^MR||SYNTHETIC^Test^A||19800101|M"
    obr = f"OBR|1|ORD-000001|FIL-000001|718-7^Hemoglobin^LN|||{now}"
    obx = "OBX|1|NM|718-7^Hemoglobin^LN"  # missing value, unit, status
    return f"{msh}\r{pid}\r{obr}\r{obx}\r"


def build_empty_obx_value() -> str:
    """Build a message with an OBX that has an empty value field."""
    control_id = f"EMP-{uuid.uuid4().hex[:6].upper()}"
    now = _ts(datetime.now(UTC))
    msh = f"MSH|^~\\&|SYNTH_LIS|LAB|SYNTH_EMR|CLINIC|{now}||ORU^R01|{control_id}|P|2.5.1"
    pid = "PID|1||MRN-000002^^^SYNTH^MR||SYNTHETIC^Test^B||19900515|F"
    obr = f"OBR|1|ORD-000002|FIL-000002|2345-7^Glucose^LN|||{now}"
    obx = "OBX|1|NM|2345-7^Glucose^LN|||mg/dL|70-100|N|||F"  # empty value
    return f"{msh}\r{pid}\r{obr}\r{obx}\r"


MALFORMED_BUILDERS = [build_malformed_msh, build_malformed_obx, build_empty_obx_value]


def send_batch(
    host: str,
    port: int,
    count: int,
    seed: int | None = None,
    malformed_ratio: float = 0.1,
) -> dict[str, int]:
    """Send a batch of messages to the MLLP listener.

    Returns a summary dict: {"aa": N, "ae": M, "errors": K}.
    """
    if seed is not None:
        random.seed(seed)

    stats = {"aa": 0, "ae": 0, "errors": 0}

    async def _send() -> None:
        reader, writer = await asyncio.open_connection(host, port)
        try:
            for i in range(count):
                if random.random() < malformed_ratio:
                    payload = random.choice(MALFORMED_BUILDERS)()
                else:
                    loinc, display, unit = random.choice(LOINC_CODES)
                    value = f"{random.uniform(5.0, 20.0):.1f}"
                    flag = random.choice(ABNORMAL_FLAGS)
                    status = random.choice(STATUSES)
                    payload = build_oru_r01(
                        control_id=f"BATCH-{i:04d}",
                        loinc_code=loinc,
                        loinc_display=display,
                        unit=unit,
                        value=value,
                        abnormal_flag=flag,
                        status=status,
                    )

                writer.write(wrap_frame(payload.encode("ascii")))
                await writer.drain()

                try:
                    frame = await asyncio.wait_for(reader.readuntil(EB + CR), timeout=5)
                    ack = unwrap_frame(frame).decode("ascii", errors="replace")
                    if "MSA|AA|" in ack:
                        stats["aa"] += 1
                    elif "MSA|AE|" in ack:
                        stats["ae"] += 1
                    else:
                        stats["errors"] += 1
                        log.warning("unexpected ACK: %s", ack[:50])
                except TimeoutError:
                    stats["errors"] += 1
                    log.warning("timeout waiting for ACK for message %d", i)
        finally:
            writer.close()
            await writer.wait_closed()

    asyncio.run(_send())
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Synthetic HL7 v2 ORU^R01 simulator")
    parser.add_argument("--host", default="127.0.0.1", help="Listener host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=2575, help="Listener port (default: 2575)")
    parser.add_argument("--count", type=int, default=10, help="Number of messages (default: 10)")
    parser.add_argument("--seed", type=int, help="Random seed for reproducibility")
    parser.add_argument(
        "--malformed-ratio",
        type=float,
        default=0.1,
        help="Ratio of malformed messages (0.0-1.0, default: 0.1)",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    log.info(
        "Sending %d messages to %s:%d (seed=%s, malformed_ratio=%.1f%%)",
        args.count,
        args.host,
        args.port,
        args.seed,
        args.malformed_ratio * 100,
    )

    stats = send_batch(args.host, args.port, args.count, args.seed, args.malformed_ratio)

    log.info("Results: AA=%d, AE=%d, errors=%d", stats["aa"], stats["ae"], stats["errors"])
    total = stats["aa"] + stats["ae"] + stats["errors"]
    if total > 0:
        log.info("Success rate: %.1f%%", (stats["aa"] / total) * 100)


if __name__ == "__main__":
    main()
