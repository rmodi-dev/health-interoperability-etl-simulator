"""Health Data Interoperability and ETL Simulator.

A synthetic-data-only laboratory pipeline: HL7 v2.5.1 over MLLP is landed raw,
normalised, quality-gated and projected into a curated PostgreSQL store with a
FHIR R4B read facade. LIS2-A2 and FHIR-input adapters are roadmap items
(see docs/architecture.md).

No real patient data is used anywhere in this project.
"""

__version__ = "0.1.0"
