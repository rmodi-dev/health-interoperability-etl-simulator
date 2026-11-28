"""MLLP TCP listener: frames in -> land+stage -> ACK out.

Composes the Stage 3 pieces:
    mllp.py       framing (SB/EB/CR)
    hl7.py        ORU^R01 -> StagedResultInput
    repository.py idempotent land -> stage (never commits)

The server owns the transaction boundary: exactly one commit per inbound
message. A malformed or failed message is answered with ACK AE and the
connection stays open, because a reject must never kill the listener.

All data is SYNTHETIC.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging

from sqlalchemy.orm import Session, sessionmaker

from health_interop.db.repository import land_message, stage_result
from health_interop.db.session import session_scope
from health_interop.ingest.hl7 import parse_oru_r01
from health_interop.ingest.mllp import (
    CR,
    EB,
    MllpFramingError,
    MshFields,
    build_ack,
    parse_msh_fields,
    unwrap_frame,
)

log = logging.getLogger(__name__)

TERMINATOR = EB + CR  # 0x1C 0x0D: only sequence that can end an MLLP frame

# Fallback header so we can still emit a well-formed AE when MSH is unreadable.
_FALLBACK_MSH = MshFields(
    field_sep="|",
    encoding_chars="|^\\&",
    sending_app="",
    sending_facility="",
    receiving_app="",
    receiving_facility="",
    datetime="",
    security="",
    message_type="ACK",
    control_id="",
    processing_id="P",
    version="2.5.1",
)


def _process_payload(payload: bytes, factory: sessionmaker[Session], peer: str) -> bytes:
    """Land + stage one message in a single transaction; return the ACK frame."""
    try:
        msh = parse_msh_fields(payload)
    except MllpFramingError:
        log.warning("unparseable MSH from %s", peer)
        return build_ack(_FALLBACK_MSH, "AE")

    text = payload.decode("ascii", errors="replace")
    try:
        with session_scope(factory) as session:
            landing = land_message(
                session,
                channel="hl7_mllp",
                source_system=msh.sending_app,
                external_control_id=msh.control_id,
                payload=text,
                transport_meta={"peer": peer},
            )
            staged = parse_oru_r01(text)
            for record in staged:
                stage_result(session, landing.message.id, record)
    except Exception:  # noqa: BLE001 - listener must survive any bad message
        log.exception("failed to process control_id=%s from %s", msh.control_id, peer)
        return build_ack(msh, "AE")

    log.info("landed control_id=%s obx_count=%d from %s", msh.control_id, len(staged), peer)
    return build_ack(msh, "AA")


async def _handle_client(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    factory: sessionmaker[Session],
) -> None:
    peer = str(writer.get_extra_info("peername"))
    try:
        while True:
            try:
                frame = await reader.readuntil(TERMINATOR)
            except asyncio.IncompleteReadError:
                break  # client closed cleanly
            except asyncio.LimitOverrunError:
                log.warning("oversized frame from %s; sending AE and closing", peer)
                writer.write(build_ack(_FALLBACK_MSH, "AE"))
                await writer.drain()
                break

            try:
                payload = unwrap_frame(frame)
            except MllpFramingError:
                log.warning("bad MLLP envelope from %s", peer)
                writer.write(build_ack(_FALLBACK_MSH, "AE"))
                await writer.drain()
                continue

            ack = _process_payload(payload, factory, peer)
            writer.write(ack)
            await writer.drain()
    finally:
        writer.close()
        with contextlib.suppress(Exception):
            await writer.wait_closed()
            pass

async def serve(
    factory: sessionmaker[Session],
    host: str = "127.0.0.1",
    port: int = 0,
) -> asyncio.Server:
    """Start the MLLP listener. port=0 lets the OS choose (tests rely on this)."""
    return await asyncio.start_server(
        lambda reader, writer: _handle_client(reader, writer, factory),
        host,
        port,
    )
