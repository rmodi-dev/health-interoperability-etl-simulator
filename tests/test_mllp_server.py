"""Socket-level integration tests for the MLLP listener.

A real TCP client sends a framed ORU^R01, reads the ACK, and the test then
asserts the message landed and staged in PostgreSQL. Marked `integration`:
skips (not errors) when no database is reachable.

All clinical values are SYNTHETIC.
"""

import asyncio

import pytest
from sqlalchemy import func, select

from health_interop.db.models import IngestMessage, StagedLabResult
from health_interop.db.session import build_session_factory
from health_interop.ingest.mllp import unwrap_frame, wrap_frame
from health_interop.ingest.server import TERMINATOR, serve

ORU = (
    "MSH|^~\\&|SYNTH_LIS|LAB|SYNTH_EMR|CLINIC|20261126080000||ORU^R01|SRV-0001|P|2.5.1\r"
    "PID|1||SYN-MRN-0001^^^SYNTH^MR||SYNTHETIC^Test^A||19800101|M\r"
    "OBR|1|ORD-0001|FIL-0001|718-7^Hemoglobin^LN|||20261126073000\r"
    "OBX|1|NM|718-7^Hemoglobin^LN||13.5|g/dL|12.0-16.0|N|||F\r"
    "OBX|2|NM|2345-7^Glucose^LN||5.5|mmol/L|3.9-6.1|N|||F\r"
)


@pytest.mark.integration
def test_mllp_server_round_trip(pg_engine) -> None:
    factory = build_session_factory(pg_engine)

    async def run() -> bytes:
        server = await serve(factory)
        host, port = server.sockets[0].getsockname()[:2]
        reader, writer = await asyncio.open_connection(host, port)
        try:
            writer.write(wrap_frame(ORU.encode("ascii")))
            await writer.drain()
            frame = await asyncio.wait_for(reader.readuntil(TERMINATOR), timeout=10)
            return unwrap_frame(frame)
        finally:
            writer.close()
            await writer.wait_closed()
            server.close()
            await server.wait_closed()

    ack = asyncio.run(run())
    assert b"MSA|AA|SRV-0001" in ack

    # The listener committed: one raw message, two staged observations.
    with factory() as session:
        raw = (
            session.execute(
                select(IngestMessage).where(IngestMessage.external_control_id == "SRV-0001")
            )
            .scalars()
            .one()
        )
        assert raw.channel == "hl7_mllp"
        assert raw.source_system == "SYNTH_LIS"
        count = session.execute(
            select(func.count())
            .select_from(StagedLabResult)
            .where(StagedLabResult.raw_message_id == raw.id)
        ).scalar_one()
        assert count == 2


@pytest.mark.integration
def test_mllp_server_is_idempotent(pg_engine) -> None:
    """Re-delivering the same control ID lands once and still ACKs AA."""
    factory = build_session_factory(pg_engine)

    async def run() -> list[bytes]:
        server = await serve(factory)
        host, port = server.sockets[0].getsockname()[:2]
        acks = []
        for _ in range(2):
            reader, writer = await asyncio.open_connection(host, port)
            try:
                writer.write(wrap_frame(ORU.encode("ascii")))
                await writer.drain()
                acks.append(
                    unwrap_frame(await asyncio.wait_for(reader.readuntil(TERMINATOR), timeout=10))
                )
            finally:
                writer.close()
                await writer.wait_closed()
        server.close()
        await server.wait_closed()
        return acks

    acks = asyncio.run(run())
    assert all(b"MSA|AA|SRV-0001" in a for a in acks)

    with factory() as session:
        rows = (
            session.execute(
                select(IngestMessage).where(IngestMessage.external_control_id == "SRV-0001")
            )
            .scalars()
            .all()
        )
        assert len(rows) == 1


@pytest.mark.integration
def test_mllp_server_rejects_garbage_without_dying(pg_engine) -> None:
    """A non-HL7 frame gets AE, and the listener still serves the next message."""
    factory = build_session_factory(pg_engine)

    async def run() -> tuple[bytes, bytes]:
        server = await serve(factory)
        host, port = server.sockets[0].getsockname()[:2]

        reader, writer = await asyncio.open_connection(host, port)
        writer.write(wrap_frame(b"NOT-AN-HL7-MESSAGE\r"))
        await writer.drain()
        bad = unwrap_frame(await asyncio.wait_for(reader.readuntil(TERMINATOR), timeout=10))
        writer.close()
        await writer.wait_closed()

        reader2, writer2 = await asyncio.open_connection(host, port)
        writer2.write(wrap_frame(ORU.encode("ascii")))
        await writer2.drain()
        good = unwrap_frame(await asyncio.wait_for(reader2.readuntil(TERMINATOR), timeout=10))
        writer2.close()
        await writer2.wait_closed()

        server.close()
        await server.wait_closed()
        return bad, good

    bad, good = asyncio.run(run())
    assert b"MSA|AE|" in bad  # rejected, but well-formed
    assert b"MSA|AA|SRV-0001" in good  # listener survived and served again
