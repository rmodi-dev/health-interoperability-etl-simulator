"""Unit tests for compose.yaml structure (no Docker runtime required).

Validates the file parses, declares the three services, that postgres has a
healthcheck, that api + mllp depend on it, and that every published port is
loopback-bound (the SECURITY posture: Docker-published ports bypass UFW, so
127.0.0.1 binding is the real control). Does NOT test runtime behavior (that
is the manual `make up` gate).
"""

from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
COMPOSE_PATH = REPO_ROOT / "compose.yaml"


@pytest.fixture
def compose() -> dict:
    with COMPOSE_PATH.open() as f:
        return yaml.safe_load(f)


def test_compose_yaml_parses(compose: dict) -> None:
    assert "services" in compose
    assert set(compose["services"].keys()) == {"postgres", "mllp", "api"}


def test_postgres_has_healthcheck(compose: dict) -> None:
    assert "healthcheck" in compose["services"]["postgres"]


def test_services_depend_on_postgres(compose: dict) -> None:
    for svc in ("mllp", "api"):
        assert "depends_on" in compose["services"][svc]
        assert "postgres" in compose["services"][svc]["depends_on"]


def test_compose_publishes_loopback_only(compose: dict) -> None:
    ports: list[str] = []
    for svc in compose["services"].values():
        ports.extend(svc.get("ports", []))
    # every published port must be bound to 127.0.0.1 (never 0.0.0.0 / bare)
    assert ports, "expected at least one published port"
    assert all(p.startswith("127.0.0.1:") for p in ports), f"non-loopback port: {ports}"
    assert "127.0.0.1:5432:5432" in ports
    assert "127.0.0.1:8000:8000" in ports
    assert "127.0.0.1:2575:2575" in ports
