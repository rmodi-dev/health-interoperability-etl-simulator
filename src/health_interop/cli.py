"""CLI entry points for the health-interoperability pipeline."""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from health_interop.config import Settings
from health_interop.db.models import StagedLabResult
from health_interop.db.session import build_session_factory, session_scope
from health_interop.pipeline.etl import run_pipeline


@dataclass
class BatchSummary:
    """Result of one CLI run, for logging/telemetry."""

    total: int = 0
    passed: int = 0
    quarantined: int = 0
    errors: int = 0


def run_pending(session: Session) -> BatchSummary:
    """Select all pending staged rows and run the pipeline on each.

    One transaction per row: a failure on one doesn't roll back others.
    """
    summary = BatchSummary()
    pending = (
        session.execute(select(StagedLabResult).where(StagedLabResult.dqa_disposition == "pending"))
        .scalars()
        .all()
    )

    for staged in pending:
        summary.total += 1
        try:
            outcome = run_pipeline(session, staged)
            session.commit()
            if outcome.disposition == "passed":
                summary.passed += 1
            else:
                summary.quarantined += 1
        except Exception as e:
            session.rollback()
            summary.errors += 1
            print(f"ERROR processing {staged.id}: {e}", file=sys.stderr)

    return summary


def _pending_count(session: Session) -> int:
    """Count pending staged rows without materialising them."""
    return session.execute(
        select(func.count())
        .select_from(StagedLabResult)
        .where(StagedLabResult.dqa_disposition == "pending")
    ).scalar_one()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the ETL pipeline on pending staged results")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show pending count without processing",
    )
    args = parser.parse_args()

    settings = Settings()
    engine = create_engine(settings.database_url)
    factory = build_session_factory(engine)

    with session_scope(factory) as session:
        if args.dry_run:
            print(f"Pending staged results: {_pending_count(session)}")
            return

        summary = run_pending(session)
        print(f"Processed: {summary.total}")
        print(f"  Passed: {summary.passed}")
        print(f"  Quarantined: {summary.quarantined}")
        print(f"  Errors: {summary.errors}")


if __name__ == "__main__":
    main()
