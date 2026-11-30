# Data Dictionary

Sources: `src/health_interop/db/models.py` @ `454764a` **cross-checked against the live database** (`information_schema.columns`, VM `interop-postgres`, 2026-11-30, **101 columns** — matches this document exactly). Reproduce the inventory:

```sql
SELECT table_schema, table_name, column_name, data_type, is_nullable
FROM information_schema.columns
WHERE table_schema NOT IN ('pg_catalog','information_schema')
ORDER BY table_schema, table_name, ordinal_position;
```

Conventions: `uuid` PKs default `uuid4()`; `timestamptz` = `DateTime(timezone=True)`; `created_at`/`received_at`/`detected_at` are `server_default now()`; enums are **VARCHAR + CHECK** (`native_enum=False`) so vocabularies evolve without `ALTER TYPE`. All data is synthetic.

## raw.ingest_message (10 Columns)

| Column              | Type          | Null | Notes                                                           |
| ------------------- | ------------- | ---- | --------------------------------------------------------------- |
| id                  | uuid          | NO   | PK                                                              |
| channel             | varchar+CHECK | NO   | ∈ `hl7_mllp`, `lis2a2`, `fhir_bundle`; natural key       |
| source_system       | varchar(64)   | NO   | natural key                                                     |
| external_control_id | varchar(128)  | NO   | natural key (MSH-10)                                            |
| payload             | text          | NO   | immutable ER7; framing chars stripped (no 0x00 in PG text)      |
| payload_sha256      | varchar(64)   | NO   | CHECK length=64; indexed                                        |
| byte_length         | integer       | NO   | CHECK ≥ 0                                                      |
| transport_meta      | jsonb         | NO   | default `{}`                                                  |
| ingest_status       | varchar+CHECK | NO   | ∈ `landed`, `parsed`, `parse_failed`; default `landed` |
| received_at         | timestamptz   | NO   | server now()                                                    |

Unique: `uq_ingest_message_natural_key (channel, source_system, external_control_id)`. Index: `ix_ingest_message_payload_sha256`.

## stg.lab_result (26 Columns)

| Column                      | Type          | Null | Notes                                                                                                  |
| --------------------------- | ------------- | ---- | ------------------------------------------------------------------------------------------------------ |
| id                          | uuid          | NO   | PK                                                                                                     |
| raw_message_id              | uuid          | NO   | FK → raw.ingest_message CASCADE; unique locator                                                       |
| source_locator              | varchar(32)   | NO   | `OBX-<set-id>`; unique locator                                                                       |
| patient_identifier          | varchar(64)   | NO   | indexed (PID-3)                                                                                        |
| patient_assigning_authority | varchar(64)   | YES  | PID-3 authority                                                                                        |
| patient_family_name         | varchar(128)  | YES  | PID-5                                                                                                  |
| patient_given_name          | varchar(128)  | YES  | PID-5 component 1                                                                                      |
| patient_birth_date          | date          | YES  | PID-7                                                                                                  |
| patient_sex                 | varchar(1)    | YES  | PID-8                                                                                                  |
| placer_order_id             | varchar(64)   | YES  | OBR-2                                                                                                  |
| filler_order_id             | varchar(64)   | YES  | OBR-3                                                                                                  |
| specimen_identifier         | varchar(64)   | YES  | OBR-18 (feed leaves empty)                                                                             |
| specimen_type_code          | varchar(32)   | YES  |                                                                                                        |
| test_code                   | varchar(32)   | NO   | OBX-3 / OBR-4                                                                                          |
| test_code_system            | varchar(64)   | NO   | default `http://loinc.org`                                                                           |
| test_display                | varchar(128)  | YES  |                                                                                                        |
| value_numeric               | numeric(18,6) | YES  | Decimal, never float                                                                                   |
| value_text                  | text          | YES  | non-NM or malformed numeric kept as text                                                               |
| unit_code                   | varchar(32)   | YES  | OBX-6                                                                                                  |
| reference_range_text        | varchar(64)   | YES  | OBX-7 verbatim                                                                                         |
| abnormal_flag               | varchar(8)    | YES  | OBX-8                                                                                                  |
| result_status               | varchar(16)   | NO   | **normalised** OBX-11 word (`final`/`corrected`/`preliminary`/`withdrawn`/`cancelled`) |
| observed_at                 | timestamptz   | YES  | OBR-7                                                                                                  |
| issued_at                   | timestamptz   | YES  | OBX-15                                                                                                 |
| dqa_disposition             | varchar+CHECK | NO   | ∈ `pending`, `passed`, `quarantined`; default `pending`                                       |
| created_at                  | timestamptz   | NO   | server now()                                                                                           |

Unique: `uq_stg_lab_result_locator (raw_message_id, source_locator)`. Index: `ix_stg_lab_result_patient_identifier`.

## core.patient (8 Columns)

| Column            | Type         | Null | Notes                                     |
| ----------------- | ------------ | ---- | ----------------------------------------- |
| id                | uuid         | NO   | PK                                        |
| identifier_system | varchar(128) | NO   | unique pair; verbatim assigning authority |
| identifier_value  | varchar(64)  | NO   | unique pair (synthetic MRN)               |
| family_name       | varchar(128) | YES  |                                           |
| given_name        | varchar(128) | YES  |                                           |
| birth_date        | date         | YES  |                                           |
| sex               | varchar(1)   | YES  |                                           |
| created_at        | timestamptz  | NO   | server now()                              |

Unique: `uq_patient_identifier (identifier_system, identifier_value)`.

## core.lab_order (9 Columns)

| Column            | Type        | Null | Notes                       |
| ----------------- | ----------- | ---- | --------------------------- |
| id                | uuid        | NO   | PK                          |
| patient_id        | uuid        | NO   | FK → core.patient RESTRICT |
| placer_order_id   | varchar(64) | YES  |                             |
| filler_order_id   | varchar(64) | NO   | unique pair                 |
| source_system     | varchar(64) | NO   | unique pair                 |
| panel_code        | varchar(32) | YES  |                             |
| panel_code_system | varchar(64) | YES  |                             |
| ordered_at        | timestamptz | YES  |                             |
| created_at        | timestamptz | NO   | server now()                |

Unique: `uq_lab_order_filler (filler_order_id, source_system)`.

## core.specimen (8 Columns)

| Column              | Type        | Null | Notes                                     |
| ------------------- | ----------- | ---- | ----------------------------------------- |
| id                  | uuid        | NO   | PK                                        |
| lab_order_id        | uuid        | NO   | FK → core.lab_order CASCADE; unique pair |
| specimen_identifier | varchar(64) | NO   | unique pair                               |
| type_code           | varchar(32) | YES  |                                           |
| type_code_system    | varchar(64) | YES  |                                           |
| collected_at        | timestamptz | YES  |                                           |
| received_at         | timestamptz | YES  |                                           |
| created_at          | timestamptz | NO   | server now()                              |

Unique: `uq_specimen_per_order (lab_order_id, specimen_identifier)`.

## core.lab_result (19 Columns)

| Column           | Type          | Null | Notes                                                                  |
| ---------------- | ------------- | ---- | ---------------------------------------------------------------------- |
| id               | uuid          | NO   | PK; also the FHIR Observation logical id                               |
| staged_result_id | uuid          | NO   | FK → stg.lab_result RESTRICT; **UNIQUE** (idempotent promotion) |
| patient_id       | uuid          | NO   | FK → core.patient RESTRICT                                            |
| lab_order_id     | uuid          | NO   | FK → core.lab_order RESTRICT                                          |
| specimen_id      | uuid          | YES  | FK → core.specimen RESTRICT                                           |
| test_code        | varchar(32)   | NO   |                                                                        |
| test_code_system | varchar(64)   | NO   | default LOINC                                                          |
| test_display     | varchar(128)  | YES  |                                                                        |
| value_numeric    | numeric(18,6) | YES  | CHECK `value_present`: numeric OR text NOT NULL                      |
| value_text       | text          | YES  |                                                                        |
| unit_code        | varchar(32)   | YES  |                                                                        |
| unit_system      | varchar(64)   | YES  | default `http://unitsofmeasure.org`                                  |
| reference_low    | numeric(18,6) | YES  | parsed from OBX-7 text                                                 |
| reference_high   | numeric(18,6) | YES  |                                                                        |
| abnormal_flag    | varchar(8)    | YES  |                                                                        |
| result_status    | varchar(16)   | NO   | curated word vocabulary (see stg)                                      |
| observed_at      | timestamptz   | NO   | required at this layer                                                 |
| issued_at        | timestamptz   | YES  |                                                                        |
| created_at       | timestamptz   | NO   | server now()                                                           |

Unique: `uq_core_lab_result_staged (staged_result_id)`. Index: `ix_core_lab_result_patient_observed (patient_id, observed_at)`.

## dq.finding (11 Columns)

| Column           | Type          | Null | Notes                                              |
| ---------------- | ------------- | ---- | -------------------------------------------------- |
| id               | uuid          | NO   | PK                                                 |
| raw_message_id   | uuid          | NO   | FK → raw.ingest_message CASCADE                   |
| staged_result_id | uuid          | YES  | FK → stg.lab_result CASCADE; indexed              |
| rule_code        | varchar(32)   | NO   | DQA-001…006; indexed                              |
| rule_title       | varchar(128)  | NO   |                                                    |
| dama_dimension   | varchar(32)   | NO   | completeness / consistency / validity / timeliness |
| severity         | varchar+CHECK | NO   | ∈ `info`, `warning`, `error`                |
| field_name       | varchar(64)   | YES  |                                                    |
| observed_value   | varchar(256)  | YES  |                                                    |
| detail           | varchar(512)  | NO   |                                                    |
| detected_at      | timestamptz   | NO   | server now()                                       |

## fhir.resource (9 Columns)

| Column             | Type         | Null | Notes                                                            |
| ------------------ | ------------ | ---- | ---------------------------------------------------------------- |
| id                 | uuid         | NO   | PK                                                               |
| resource_type      | varchar(32)  | NO   | unique triple                                                    |
| logical_id         | varchar(64)  | NO   | unique triple; Observation = core result id                      |
| version_id         | varchar(16)  | NO   | unique triple; sha256-prefix of canonical payload; default `1` |
| core_lab_result_id | uuid         | YES  | FK → core.lab_result SET NULL; indexed                          |
| payload            | jsonb        | NO   | canonical R4B resource                                           |
| payload_sha256     | varchar(64)  | NO   |                                                                  |
| profile_declared   | varchar(256) | YES  | "AU Core-inspired, not conformant"                               |
| created_at         | timestamptz  | NO   | server now(); latest-version ordering key                        |

Unique: `uq_fhir_resource_version (resource_type, logical_id, version_id)`.

## public.alembic_version (1 Column)

| Column      | Type    | Null | Notes                                               |
| ----------- | ------- | ---- | --------------------------------------------------- |
| version_num | varchar | NO   | PK; Alembic-managed; head = `0001_initial_schema` |

## FK Graph (child.column → parent, delete Rule)

```
stg.lab_result.raw_message_id      → raw.ingest_message.id   ON DELETE CASCADE
dq.finding.raw_message_id          → raw.ingest_message.id   ON DELETE CASCADE
dq.finding.staged_result_id        → stg.lab_result.id       ON DELETE CASCADE   (nullable)
core.lab_result.staged_result_id   → stg.lab_result.id       ON DELETE RESTRICT
core.lab_order.patient_id          → core.patient.id         ON DELETE RESTRICT
core.specimen.lab_order_id         → core.lab_order.id       ON DELETE CASCADE
core.lab_result.patient_id         → core.patient.id         ON DELETE RESTRICT
core.lab_result.lab_order_id       → core.lab_order.id       ON DELETE RESTRICT
core.lab_result.specimen_id        → core.specimen.id        ON DELETE RESTRICT  (nullable)
fhir.resource.core_lab_result_id   → core.lab_result.id      ON DELETE SET NULL  (nullable)
```
