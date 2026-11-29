"""Unit tests for compose.yaml structure (no Docker runtime required).

Validates the file parses, has 3 services, postgres has a healthcheck,
and the other services depend on postgres. Does NOT test runtime behavior
(that is the manual `make up` gate).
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
    assert set(compose["services"].keys()) == {"postgres", "mllp-listener", "api"}


def test_postgres_has_healthcheck(compose: dict) -> None:
    assert "healthcheck" in compose["services"]["postgres"]


def test_services_depend_on_postgres(compose: dict) -> None:
    for svc in ("mllp-listener", "api"):
        assert "depends_on" in compose["services"][svc]
        assert "postgres" in compose["services"][svc]["depends_on"]


def test_compose_exposes_expected_ports(compose: dict) -> None:
    ports = []
    for svc in compose["services"].values():
        ports.extend(svc.get("ports", []))
    assert "5432:5432" in ports
    assert "2575:2575" in ports
    assert "8000:8000" in ports
