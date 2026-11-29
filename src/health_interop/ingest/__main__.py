"""MLLP listener entry point for `python -m health_interop.ingest`."""

from __future__ import annotations

import asyncio

from sqlalchemy import create_engine

from health_interop.config import Settings
from health_interop.db.session import build_session_factory
from health_interop.ingest.server import serve


async def _main() -> None:
    settings = Settings()
    engine = create_engine(settings.database_url)
    factory = build_session_factory(engine)
    server = await serve(factory, host=settings.mllp_host, port=settings.mllp_port)
    async with server:
        await server.serve_forever()


def main() -> None:
    asyncio.run(_main())


if __name__ == "__main__":
    main()
