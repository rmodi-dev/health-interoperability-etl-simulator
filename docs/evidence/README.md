# Evidence Ledger

Claim → artifact → CI run / commit. Red runs are kept deliberately: the audit trail is the strength. SHAs verified against the GitHub commit history on 2026-11-30 (HEAD `b8236e0`). Run numbers are observed, never predicted.

## Artifacts in this Directory

| File                        | What it proves                                                                                                 | Captured by            |
| --------------------------- | -------------------------------------------------------------------------------------------------------------- | ---------------------- |
| `ci-47-150-passed.png`    | CI #47 (`0e6f678`): **150 passed in 1.32s**, all steps green                                           | Robert (screenshot)    |
| `funnel-health-phone.png` | Public `https://rm-u2604-2611b1.tailf3104b.ts.net/health` → `{"status":"ok"}` from a phone on mobile data | Robert (screenshot)    |
| `funnel-fhir-public.png`  | Public FHIR read after restore (`/fhir/Observation?limit=1`)                                                 | Robert (screenshot)    |
| `backup-restore-drill.md` | Verbatim DR drill transcript (2026-11-30)                                                                      | Robert (console paste) |

## Green Milestones

| Claim                                | Run | Commit      | Observed                      |
| ------------------------------------ | --- | ----------- | ----------------------------- |
| API skeleton + curated endpoint      | #33 | `740f5b6` | green                         |
| httpx→httpx2 deprecation fix        | #34 | `c3998b8` | green                         |
| Pipeline orchestrator                | #38 | `56c1280` | 143 passed in 1.58s           |
| CLI tests travelled                  | #40 | `ff7f402` | 145 passed in 1.46s           |
| E2E smoke                            | #42 | `1ddd30a` | 146 passed in 1.61s           |
| Compose stack + parse tests          | #43 | `04153f9` | 150 passed in 1.31s           |
| Parse test aligned to merged compose | #47 | `0e6f678` | **150 passed in 1.32s** |
| 11.1 portfolio packaging (docs + evidence) | #53 | `b8236e0` | 150 passed in 1.63s |

## Red → Green Audit (kept honest)

| Red                | Commit                                             | Cause                                                                         | Fixed by                          |
| ------------------ | -------------------------------------------------- | ----------------------------------------------------------------------------- | --------------------------------- |
| #31                | `df6bb8f`                                        | promote-refusal tests matched wrong regex                                     | #32 `ba0475a`                   |
| #45                | `e08c898`                                        | compose merged (service `mllp`, loopback ports) without updating parse test | #47 `0e6f678`                   |
| #46                | `9194e0b`                                        | same 3 parse failures (README-copy commit on top)                             | #47 `0e6f678`                   |
| run # not captured | `d3c2d61`, `92397d0`, `c2e83cd`, `9b84260` | writer-test FK chain incomplete                                               | `fd9994c`                       |
| run # not captured | `c9a5978`                                        | `rowcount` −1 under ON CONFLICT                                            | `fd9994c` (SELECT before/after) |
| run # not captured | `5752186`                                        | bundle tests (pre-fix)                                                        | `9e862f9` / `00acc8c`         |

Note: an earlier session message swapped the #45/#46 SHAs; the pairing above is repo-verified (commit titles ↔ run screenshots).

## Ops Commits (No test-count change)

`0ad8e38` funnel targets → `fefaabc` status-based URL → `6a0c09f` persistent `--bg` + API-up guard → `2b6ad68` precise `funnel-down`/`funnel-reset` → `454764a` `db-backup`/`db-restore`.

## Caveats

- The public URL is a home-lab demo: no uptime guarantee; funnel may be off. DM to arrange uptime guarantee if required.
- CI wall-times above are observed run durations, **not** benchmarks.
- Schema inventory (101 columns) is reproducible via the query in `../data-dictionary.md` (run 2026-11-30).
