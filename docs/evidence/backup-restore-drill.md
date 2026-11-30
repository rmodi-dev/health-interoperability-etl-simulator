# Backup/Restore Drill — Verbatim Transcript

- **Date:** 2026-11-30 · **Host:** rm-u2604-2611b1 (Ubuntu 26.04.1, Hyper-V)
- **Backup file:** `./backups/backup-20261130-094454.sql` (`make db-backup`, `pg_dump`)
- **Outcome:** schema + data wiped, restored from dump, **public** FHIR endpoint served recovered data through Tailscale Funnel.

Interpretation (mechanisms verified in source; per-message attribution is labelled): `core.specimen` COPY 0 because the feed emits no specimen ids → 3 FHIR resources per result → 8 × 3 = **24**. 9 raw / 1 finding / 8 promoted is *consistent with* the simulator's 10% malformed injection (seed 42, count 10); which malformed builder fired was not captured. The `status:"unknown"` and fixed `12.0–16.0` ranges visible below are the two documented items in [architecture §Known defects](../architecture.md#known-defects) — this drill is what surfaced the first one.

## Console Transcript (Verbatim)

```text
rmodi@rm-u2604-2611b1:~/health-interoperability-etl-simulator$ docker exec interop-postgres psql -U interop -d interop -tc \
  "SELECT count(*) FROM information_schema.tables
   WHERE table_schema NOT IN ('pg_catalog','information_schema');"
     0

rmodi@rm-u2604-2611b1:~/health-interoperability-etl-simulator$ curl -sS http://127.0.0.1:8000/fhir/Observation; echo
Internal Server Error
rmodi@rm-u2604-2611b1:~/health-interoperability-etl-simulator$ make db-restore FILE=./backups/backup-20261130-100000.sql
ERROR: File ./backups/backup-20261130-100000.sql not found
make: *** [Makefile:123: db-restore] Error 1
rmodi@rm-u2604-2611b1:~/health-interoperability-etl-simulator$ ls
Dockerfile  LICENSE  Makefile  README.md  alembic  alembic.ini  backups  compose.yaml  data  docker  pyproject.toml  src  tests  uv.lock  vm
rmodi@rm-u2604-2611b1:~/health-interoperability-etl-simulator$ ls /b
bin/  boot/
rmodi@rm-u2604-2611b1:~/health-interoperability-etl-simulator$ ls ./backups/
backup-20261130-094454.sql
rmodi@rm-u2604-2611b1:~/health-interoperability-etl-simulator$ make db-restore FILE=./backups/backup-20261130-094454.sql
Restoring from ./backups/backup-20261130-094454.sql...
SET
SET
SET
SET
SET
SET
 set_config
------------

(1 row)

SET
SET
CREATE SCHEMA
ALTER SCHEMA
CREATE SCHEMA
ALTER SCHEMA
CREATE SCHEMA
ALTER SCHEMA
CREATE SCHEMA
ALTER SCHEMA
CREATE SCHEMA
ALTER SCHEMA
SET
SET
CREATE TABLE
ALTER TABLE
CREATE TABLE
ALTER TABLE
CREATE TABLE
ALTER TABLE
CREATE TABLE
ALTER TABLE
CREATE TABLE
ALTER TABLE
CREATE TABLE
ALTER TABLE
CREATE TABLE
ALTER TABLE
CREATE TABLE
ALTER TABLE
CREATE TABLE
ALTER TABLE
COPY 8
COPY 8
COPY 8
COPY 0
COPY 1
COPY 24
COPY 1
COPY 9
COPY 9
ALTER TABLE
ALTER TABLE
ALTER TABLE
ALTER TABLE
ALTER TABLE
ALTER TABLE
ALTER TABLE
ALTER TABLE
ALTER TABLE
ALTER TABLE
ALTER TABLE
ALTER TABLE
ALTER TABLE
ALTER TABLE
ALTER TABLE
ALTER TABLE
CREATE INDEX
CREATE INDEX
CREATE INDEX
CREATE INDEX
CREATE INDEX
CREATE INDEX
ALTER TABLE
ALTER TABLE
ALTER TABLE
ALTER TABLE
ALTER TABLE
ALTER TABLE
ALTER TABLE
ALTER TABLE
ALTER TABLE
ALTER TABLE
Restore complete.
```

## Post-Restore Local Read (Verbatim, Complete — 8 Observations)

`curl -sS http://127.0.0.1:8000/fhir/Observation; echo`

```json
[{"code":{"coding":[{"code":"2160-0","system":"http://loinc.org","display":"Creatinine"}]},"status":"unknown","subject":{"reference":"urn:uuid:c53d67b3-dba4-43be-809a-1c5c6dcdc492","identifier":{"value":"MRN-678856","system":"SYNTH"}},"encounter":{"reference":"urn:uuid:fdf1ca70-5ac5-42ef-b224-9b5a28e3a05a","identifier":{"value":"FIL-977FB9"}},"resourceType":"Observation","valueQuantity":{"code":"mg/dL","unit":"mg/dL","value":6.9,"system":"http://unitsofmeasure.org"},"interpretation":[{"coding":[{"code":"LL","system":"http://terminology.hl7.org/CodeSystem/v2-0078","display":"Critically low"}]}],"referenceRange":[{"low":{"code":"mg/dL","unit":"mg/dL","value":12.0,"system":"http://unitsofmeasure.org"},"high":{"code":"mg/dL","unit":"mg/dL","value":16.0,"system":"http://unitsofmeasure.org"}}],"effectiveDateTime":"2026-11-30T06:00:17Z"},{"code":{"coding":[{"code":"2160-0","system":"http://loinc.org","display":"Creatinine"}]},"status":"unknown","subject":{"reference":"urn:uuid:9958d4ae-8057-4872-be57-e8938b9ae7e8","identifier":{"value":"MRN-301629","system":"SYNTH"}},"encounter":{"reference":"urn:uuid:a8b28553-b46e-4e50-8ce6-defa0acbb8b6","identifier":{"value":"FIL-90026C"}},"resourceType":"Observation","valueQuantity":{"code":"mg/dL","unit":"mg/dL","value":18.3,"system":"http://unitsofmeasure.org"},"interpretation":[{"coding":[{"code":"H","system":"http://terminology.hl7.org/CodeSystem/v2-0078","display":"High"}]}],"referenceRange":[{"low":{"code":"mg/dL","unit":"mg/dL","value":12.0,"system":"http://unitsofmeasure.org"},"high":{"code":"mg/dL","unit":"mg/dL","value":16.0,"system":"http://unitsofmeasure.org"}}],"effectiveDateTime":"2026-11-30T05:07:17Z"},{"code":{"coding":[{"code":"2951-2","system":"http://loinc.org","display":"Sodium"}]},"status":"unknown","subject":{"reference":"urn:uuid:5f4512e5-6262-448f-8ece-44f5c0663e9c","identifier":{"value":"MRN-207175","system":"SYNTH"}},"encounter":{"reference":"urn:uuid:d8efb5b0-4301-49a1-93c8-258a4db117e3","identifier":{"value":"FIL-A210EE"}},"resourceType":"Observation","valueQuantity":{"code":"mmol/L","unit":"mmol/L","value":9.2,"system":"http://unitsofmeasure.org"},"interpretation":[{"coding":[{"code":"L","system":"http://terminology.hl7.org/CodeSystem/v2-0078","display":"Low"}]}],"referenceRange":[{"low":{"code":"mmol/L","unit":"mmol/L","value":12.0,"system":"http://unitsofmeasure.org"},"high":{"code":"mmol/L","unit":"mmol/L","value":16.0,"system":"http://unitsofmeasure.org"}}],"effectiveDateTime":"2026-11-30T06:26:17Z"},{"code":{"coding":[{"code":"2823-3","system":"http://loinc.org","display":"Potassium"}]},"status":"unknown","subject":{"reference":"urn:uuid:1c830dcb-390f-4073-81b0-8fbdf515949e","identifier":{"value":"MRN-948749","system":"SYNTH"}},"encounter":{"reference":"urn:uuid:9284c3c9-8871-4536-9c1d-45f1fe3e0f56","identifier":{"value":"FIL-8833F3"}},"resourceType":"Observation","valueQuantity":{"code":"mmol/L","unit":"mmol/L","value":8.3,"system":"http://unitsofmeasure.org"},"interpretation":[{"coding":[{"code":"HH","system":"http://terminology.hl7.org/CodeSystem/v2-0078","display":"Critically high"}]}],"referenceRange":[{"low":{"code":"mmol/L","unit":"mmol/L","value":12.0,"system":"http://unitsofmeasure.org"},"high":{"code":"mmol/L","unit":"mmol/L","value":16.0,"system":"http://unitsofmeasure.org"}}],"effectiveDateTime":"2026-11-30T04:46:17Z"},{"code":{"coding":[{"code":"2951-2","system":"http://loinc.org","display":"Sodium"}]},"status":"unknown","subject":{"reference":"urn:uuid:023506a8-40fd-4a18-b416-7ad0e482e750","identifier":{"value":"MRN-946335","system":"SYNTH"}},"encounter":{"reference":"urn:uuid:b229efe8-c678-4c9d-b531-8d32485e1d89","identifier":{"value":"FIL-BB1FC5"}},"resourceType":"Observation","valueQuantity":{"code":"mmol/L","unit":"mmol/L","value":17.7,"system":"http://unitsofmeasure.org"},"interpretation":[{"coding":[{"code":"HH","system":"http://terminology.hl7.org/CodeSystem/v2-0078","display":"Critically high"}]}],"referenceRange":[{"low":{"code":"mmol/L","unit":"mmol/L","value":12.0,"system":"http://unitsofmeasure.org"},"high":{"code":"mmol/L","unit":"mmol/L","value":16.0,"system":"http://unitsofmeasure.org"}}],"effectiveDateTime":"2026-11-30T06:32:17Z"},{"code":{"coding":[{"code":"718-7","system":"http://loinc.org","display":"Hemoglobin"}]},"status":"unknown","subject":{"reference":"urn:uuid:f940c90d-18f1-43df-9e36-cca0d6b8f520","identifier":{"value":"MRN-246316","system":"SYNTH"}},"encounter":{"reference":"urn:uuid:cff204c7-43f4-4231-9f9e-d765d1260f78","identifier":{"value":"FIL-C9859C"}},"resourceType":"Observation","valueQuantity":{"code":"g/dL","unit":"g/dL","value":16.1,"system":"http://unitsofmeasure.org"},"interpretation":[{"coding":[{"code":"L","system":"http://terminology.hl7.org/CodeSystem/v2-0078","display":"Low"}]}],"referenceRange":[{"low":{"code":"g/dL","unit":"g/dL","value":12.0,"system":"http://unitsofmeasure.org"},"high":{"code":"g/dL","unit":"g/dL","value":16.0,"system":"http://unitsofmeasure.org"}}],"effectiveDateTime":"2026-11-30T05:03:17Z"},{"code":{"coding":[{"code":"2160-0","system":"http://loinc.org","display":"Creatinine"}]},"status":"unknown","subject":{"reference":"urn:uuid:e1b41dd4-39f8-4747-b36c-14b60e50dbeb","identifier":{"value":"MRN-850800","system":"SYNTH"}},"encounter":{"reference":"urn:uuid:583098ae-6ac8-4629-8874-6490db688cd1","identifier":{"value":"FIL-E8D0F2"}},"resourceType":"Observation","valueQuantity":{"code":"mg/dL","unit":"mg/dL","value":14.0,"system":"http://unitsofmeasure.org"},"interpretation":[{"coding":[{"code":"HH","system":"http://terminology.hl7.org/CodeSystem/v2-0078","display":"Critically high"}]}],"referenceRange":[{"low":{"code":"mg/dL","unit":"mg/dL","value":12.0,"system":"http://unitsofmeasure.org"},"high":{"code":"mg/dL","unit":"mg/dL","value":16.0,"system":"http://unitsofmeasure.org"}}],"effectiveDateTime":"2026-11-30T05:14:17Z"},{"code":{"coding":[{"code":"2160-0","system":"http://loinc.org","display":"Creatinine"}]},"status":"unknown","subject":{"reference":"urn:uuid:5fbd3934-1b9e-49a1-9401-feeaa2bd245a","identifier":{"value":"MRN-131244","system":"SYNTH"}},"encounter":{"reference":"urn:uuid:e18620d0-0dc1-4f9e-9f73-a2cb0bf1c14f","identifier":{"value":"FIL-55B75D"}},"resourceType":"Observation","valueQuantity":{"code":"mg/dL","unit":"mg/dL","value":6.3,"system":"http://unitsofmeasure.org"},"interpretation":[{"coding":[{"code":"LL","system":"http://terminology.hl7.org/CodeSystem/v2-0078","display":"Critically low"}]}],"referenceRange":[{"low":{"code":"mg/dL","unit":"mg/dL","value":12.0,"system":"http://unitsofmeasure.org"},"high":{"code":"mg/dL","unit":"mg/dL","value":16.0,"system":"http://unitsofmeasure.org"}}],"effectiveDateTime":"2026-11-30T06:26:17Z"}]
```

## Post-Restore Public Read Through the Funnel (Verbatim)

`curl -sS https://rm-u2604-2611b1.tailf3104b.ts.net/fhir/Observation?limit=1; echo`

```json
[{"code":{"coding":[{"code":"2160-0","system":"http://loinc.org","display":"Creatinine"}]},"status":"unknown","subject":{"reference":"urn:uuid:c53d67b3-dba4-43be-809a-1c5c6dcdc492","identifier":{"value":"MRN-678856","system":"SYNTH"}},"encounter":{"reference":"urn:uuid:fdf1ca70-5ac5-42ef-b224-9b5a28e3a05a","identifier":{"value":"FIL-977FB9"}},"resourceType":"Observation","valueQuantity":{"code":"mg/dL","unit":"mg/dL","value":6.9,"system":"http://unitsofmeasure.org"},"interpretation":[{"coding":[{"code":"LL","system":"http://terminology.hl7.org/CodeSystem/v2-0078","display":"Critically low"}]}],"referenceRange":[{"low":{"code":"mg/dL","unit":"mg/dL","value":12.0,"system":"http://unitsofmeasure.org"},"high":{"code":"mg/dL","unit":"mg/dL","value":16.0,"system":"http://unitsofmeasure.org"}}],"effectiveDateTime":"2026-11-30T06:00:17Z"}]
```
