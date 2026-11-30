# Architecture (As Implemented)

Verified against `main` @ `454764a` (2026-11-30). Anything not implemented is explicitly marked **roadmap**.

## Flow

Simulate (`hl7_feed`) → MLLP ingest (`ingest/server.py`, asyncio) → land `raw` → parse (`ingest/hl7.py`) → `stg` → DQA gate (`dq/`) → curate (`core/curate.py`) → promote (`core/promote.py`) → FHIR project (`fhir/mapper.py`, `fhir/bundle.py`) → persist (`fhir/writer.py`) → serve (`api/`) → Tailscale Funnel (public HTTPS).
One callable chains the middle: `pipeline/etl.py::run_pipeline`; the CLI (`cli.py`, `make run-pipeline`) selects `dqa_disposition = 'pending'` rows and commits/rolls back **per row**.

## Layers (PostgreSQL Schemas)

| Schema     | Table(s)                                                 | Role                                                              |
| ---------- | -------------------------------------------------------- | ----------------------------------------------------------------- |
| `raw`    | `ingest_message`                                       | Immutable landing: payload + sha256 + natural-key dedupe          |
| `stg`    | `lab_result`                                           | One normalised observation per (raw message, OBX locator)         |
| `core`   | `patient`, `lab_order`, `specimen`, `lab_result` | Curated, FK-keyed entities; only gate-passed results              |
| `dq`     | `finding`                                              | Rule violations with DAMA dimension + severity + lineage          |
| `fhir`   | `resource`                                             | R4B projections, content-addressed versions, `SET NULL` lineage |
| `public` | `alembic_version`                                      | Migration head (`0001_initial_schema`)                          |

**Roadmap:** analytics KPI views, LIS2-A2 gateway (`node-adapter`), FHIR-input adapter, HAPI `$validate` sandbox (commented compose placeholders).

## Idempotency Boundaries (Each proven by tests)

| Boundary   | Mechanism                                                                                                                         | Evidence                                           |
| ---------- | --------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------- |
| raw land   | `ON CONFLICT DO NOTHING` on `(channel, source_system, external_control_id)`                                                   | `tests/test_db_repository.py`                    |
| stage      | `ON CONFLICT DO NOTHING` on `(raw_message_id, source_locator)`                                                                | same                                               |
| gate       | recompute findings; disposition rewrite                                                                                           | `467f2da`, `tests/test_dq_gate.py` (5)         |
| curate     | select-then-insert on business keys (MRN; filler; specimen/order)                                                                 | `fddf3db`, `tests/test_core_curate.py` (6)     |
| promote    | `UNIQUE(staged_result_id)` + select-if-exists; refuses non-`passed`                                                           | `ba0475a`, `tests/test_core_promote.py` (9)    |
| FHIR write | `version_id` = sha256-prefix of canonical payload; SELECT before/after count (driver `rowcount` is −1 under `ON CONFLICT`) | `fd9994c`, `tests/test_fhir_writer.py` (4)     |
| CLI batch  | selects only `pending`; per-row commit/rollback                                                                                 | `3ee7502`/`ff7f402`, `tests/test_cli.py` (2) |

End-to-end: `tests/test_e2e_smoke.py` (`1ddd30a`) drives staged → pipeline → API.

## DQA Rules (ISO 15189-Informed Intent; DAMA-DMBOK Dimensions)

| Code    | Title                           | Dimension    | Severity |
| ------- | ------------------------------- | ------------ | -------- |
| DQA-001 | Missing patient identifier      | completeness | error    |
| DQA-002 | Missing test code               | completeness | error    |
| DQA-003 | Non-LOINC test code system      | consistency  | warning  |
| DQA-004 | No observation value            | completeness | error    |
| DQA-005 | Unknown abnormal flag           | validity     | warning  |
| DQA-006 | Observation dated in the future | timeliness   | warning  |

`error` → quarantine (promotion refused); `warning` → recorded, promotion allowed; `info` → advisory. Vocabulary: disposition ∈ (`pending`, `passed`, `quarantined`).

## FHIR Projection

Transaction Bundle per result: **Patient + Encounter (+ Specimen iff present) + Observation**, linked by `urn:uuid` fullUrls; assembled as dicts + `model_validate` (FHIR `Encounter.class` collides with the Python keyword). Observation logical id = `core.lab_result.id`. `profile_declared` records "AU Core-inspired, not conformant" (R4B vs AU Core's R4 base). The live feed emits no specimen ids, so live bundles carry 3 resources; the 4-resource path is test-proven.

## Security Model

- **Every published compose port binds `127.0.0.1` only.** Docker-published ports bypass UFW, so loopback binding — not the firewall — is the control. Enforced as a test invariant (`tests/test_compose_parse.py`, `0e6f678`).
- **Private access** (SSH, MLLP, dev) rides the Tailscale mesh.
- **Public access**: Tailscale Funnel (`tailscale funnel --bg 8000`) proxies public HTTPS → `127.0.0.1:8000`. The origin never binds publicly. MLLP is **not ** funnelled. `make funnel-down` = `tailscale funnel 8000 off`; `funnel-reset` clears all.
- **Rationale:** Tailscale Funnel gives a real public `ts.net` HTTPS URL with no domain. Cloudflare remains the reserved option if a domain is required.
- `make env` generates `API_KEY`, but **no endpoint enforces it yet** — the public facade is unauthenticated for this project due to deliberate, documented scope (synthetic data only).

## Known Defects

1. **`Observation.status = unknown` (verified).** `ingest/hl7.py` normalises OBX-11 to words (`final`, `preliminary`, …) at parse time; `fhir/mapper.py::_STATUS_MAP` keys on raw HL7 codes (`F`, `C`, `P`, …) and falls back to `unknown`. Double mapping. Fix (mapper accepts the curated vocabulary) is scheduled after 11.x; surfaced by the 2026-11-30 restore drill, root-caused by source review.
2. **Generator realism (verified).** `hl7_feed.build_oru_r01` hard-codes OBX-7 `12.0-16.0` for all analytes and randomises abnormal flags independently of the value — e.g. creatinine carries a haemoglobin range. Synthetic-generator limitation; the pipeline faithfully transports what it receives.

## Operations

`make up/down/ps/logs` (stack) · `db-up/db-down/db-clean` (dev DB) · `db-migrate/db-migrate-check` (Alembic) · `db-backup/db-restore` (DR drill — see `docs/evidence/backup-restore-drill.md`). CI: `.github/workflows/ci.yaml` — `uv sync --locked`, ruff check + format check, ephemeral Postgres 17 with a random per-run masked password, `pytest -q`.
