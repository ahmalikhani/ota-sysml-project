# Group 6 - OTA Update Manager

SysML model and requirements for the Automotive Systems Engineering Processes course.

## Online documentation

[StrictDoc index](https://ahmalikhani.github.io/ota-sysml-project/) |
[SafetyMonitor test cases](https://ahmalikhani.github.io/ota-sysml-project/docs/ota_tests.html) |
[System traceability](https://ahmalikhani.github.io/ota-sysml-project/docs/ota_system-TRACE.html)

GitHub Actions rebuilds the site from `docs/` on each push to `main`.

## Project files

- `model/ota.gaphor`: Gaphor model with Use Case, BDD, IBD and Vertical Slice diagrams.
- `docs/ota_stakeholder.sdoc`: 18 stakeholder requirements (9 driver, 5 OEM, 4 service technician).
- `docs/ota_system.sdoc`: 41 system requirements.
- `docs/ota_component.sdoc`: 24 component requirements.
- `docs/ota_unit.sdoc`: 10 unit requirements.
- `docs/ota_tests.sdoc`: 43 SafetyMonitor system test case specifications.
- `docs/course.sgra`: course requirements grammar.
- `docs/strictdoc_config.py`: StrictDoc project configuration.
- `tools/sdoc2gaphor.py`: one-way StrictDoc-to-Gaphor requirements sync.

StrictDoc is the source of truth for requirement IDs, titles, statements and parent links.

## Setup

Tested with StrictDoc 0.31.0. The supplied model was saved with Gaphor 3.3.2.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install strictdoc==0.31.0
```

## Export requirements

Run from the repository root:

```powershell
.\.venv\Scripts\strictdoc.exe export docs --formats=html
```

Generated HTML is available in `output/html`.

## Check model synchronization

```powershell
.\.venv\Scripts\python.exe .\tools\sdoc2gaphor.py .\docs .\model\ota.gaphor
```

This command checks without modifying the model. Save and close Gaphor before applying synchronization changes.

## Practical 5 - SafetyMonitor test design

A total of 43 system test cases have been specified for the SafetyMonitor vertical slice.

| Test design technique | Test cases |
|---|---:|
| Equivalence Class Testing | 20 |
| Boundary Value Analysis | 12 |
| Pairwise Testing | 9 |
| Decision Transitions | 2 |
| **Total** | **43** |

All test cases include requirement traceability, preconditions, input conditions and expected results. These are test specifications; execution results are not yet available.

[StrictDoc test specification](docs/ota_tests.sdoc) covers OTA-SYS-017 through OTA-SYS-020 under OTA-STK-019. OTA-STK-003 in the earlier handout refers to the previous model; in this revision it covers consent. OTA-TC- IDs refer to specifications, not executed tests. Open the system document in StrictDoc Traceability to review test links.

The local extension to course.sgra follows the Practical 5 handout. The repository sync tool filters for REQUIREMENT nodes only. Compare both with the official Moodle kit before submission.

## SafetyMonitor slice - agreed course values

**Team agreement recorded:** the numerical values below are the course test baseline. They are assumptions, not production measurements. Test input resolution and signal encodings are documented in the test specification.

| Parameter | Agreed value | Basis and open question |
|---|---|---|
| minBatterySOC | SOC strictly above 30% | Assumed reserve 20% + 10 percentage points for installation and recovery. Confirm battery source and energy demand. Exactly 30% blocks approval. |
| verifyTime | 5 s from verification start to verdict | Assume 100 MB at 25 MB/s plus 1 s for signature and reporting. Confirm maximum image size and throughput. |
| recoveryTimeout | 120 s from recovery start to outcome | Local fallback and restart 60 s + health checks 45 s + reporting 15 s. Confirm local fallback support. Excludes downloading and reflashing. |

In Gaphor open **02 Requirements > SafetyMonitor - Installation readiness**. OTA-STK-019 covers installation readiness, separately from driver consent (OTA-STK-003). SYS-016 supplies the input. SYS-017 permits a valid sample only at 0 km/h, ignition OFF, Park and SOC above 30%. SYS-018 rejects any failed guard. SYS-019 keeps low charge blocked until all checks pass again. SYS-020 clears previous approval on invalid or missing data. Validity includes presence of all fields, source validity flags and SOC in [0%, 100%]. Consent and package verification are still separate prerequisites.

| Stage | SYS | SW | UNIT | Allocation |
|---|---|---|---|---:|
| Classify input | 016, 020 | 010 | 007 | 20 ms |
| Evaluate motion, ignition and gear | 018 | 011 | 008 | 10 ms |
| Check charge boundary | 018, 019 | 011 | 009 | 10 ms |
| Publish decision to UpdateController | 017, 018, 020 | 012 | 010 | 40 ms |
| Scheduling margin | 017, 018, 020 | shared | shared | 20 ms |

**Total: 100 ms** from sample receipt (or a missed sample deadline) to controller receipt. Assume a 50 ms sampling period; worst case from a physical change just after sampling is 150 ms including acquisition wait. The 100 ms budget applies per sample; verification and recovery have separate clocks. The margin is shared, not extra time per stage.

## Physical component allocation

| Block under 03 Structure | Requirements | Responsibility |
|---|---|---|
| OTA Client | OTA-SW-001 to 018 | Vehicle communication, storage, verification orchestration, safety, installation and recovery |
| Cloud Backend | OTA-SW-019 to 021 | Release delivery, outcome recording and active version tracking |
| Hardware Security Module (HSM) | OTA-SW-022 to 024 | Trusted key selection, manifest verification and rejection |

The physical blocks have 24 satisfy links in the model tree. The logical BDD remains a functional view. SafetyMonitor has eight logical satisfy links (SYS-016 to 020 and SW-010 to 012). The other 13 are on UpdateController.

SYS-024 now traces to STK-002 and STK-004 (progress and final result). SYS-003 traces to STK-007 and STK-008 (outcome and active version).

## Original UpdateController vertical slice

| Stakeholder | System | Software | Units | Satisfying block for SYS/SW |
|---|---|---|---|---|
| OTA-STK-003 | OTA-SYS-021 | OTA-SW-013 | OTA-UNIT-001 to OTA-UNIT-004 | UpdateController |
| OTA-STK-006 | OTA-SYS-023 | OTA-SW-014 | OTA-UNIT-005 to OTA-UNIT-006 | UpdateController |

### Driver and workshop coverage

| Use case | Stakeholder | System | Responsible block |
|---|---|---|---|
| View update status | OTA-STK-011, 012 | OTA-SYS-033, 034 | UpdateController |
| Schedule update | OTA-STK-013, 014 | OTA-SYS-035, 036 | UpdateController |
| Read OTA diagnostics | OTA-STK-015 to 017 | OTA-SYS-037 to 039 | UpdateController |
| Request local reinstallation | OTA-STK-018 | OTA-SYS-040, 041 | UpdateController |

The nine new satisfy links are stored in the model. The Vertical Slice diagram still shows the original four links. The BDD shows Driver / HMI and Workshop Diagnostic Tool as external blocks associated with UpdateController. The Service Technician uses the workshop tool.

#### Driver and workshop interfaces

| From | To | IBD connector | Payload or action | OTA-SYS IDs |
|---|---|---|---|---|
| UpdateController | Driver / HMI | updateStatus | Duration in minutes and temporary feature unavailability | 033, 034 |
| Driver / HMI | UpdateController | scheduleOrPostpone | Selected start time or postponement | 035, 036 |
| Driver / HMI | UpdateController | userConsent | Fresh approval for the verified package | 035, 040, 041 |
| Workshop Diagnostic Tool | UpdateController | diagnosticRequest | Authorised version, fault or log query | 037-039 |
| UpdateController | Workshop Diagnostic Tool | diagnosticResponse | Version history, fault records or installation events | 037-039 |
| Workshop Diagnostic Tool | UpdateController | localReinstallRequest | Recovery request for a failed attempt and ECU | 040, 041 |
| UpdateController | RecoveryManager | recoveryRequest | Forward only after authorisation, attempt/ECU match, package compatibility and verification, safety approval and current consent | 040, 041 |

Directions are documented here for the named IBD connectors. These are not formal SysML ItemFlow elements. Ineligible workshop requests are rejected by UpdateController.

The model contains 93 requirements, 89 deriveReqt relationships and 45 satisfy relationships. These links document model traceability; they are not evidence of executed verification tests.

## Validation and status

- StrictDoc HTML export completed with exit code 0.
- Sync check: no additions, text changes, name changes or new deriveReqt links; zero warnings.
- The SafetyMonitor diagram was visually reviewed in Gaphor before the Practical 5 wording changes.

Pending: formal interface-flow definitions and [Group 3 review responses](reviews/group-3.md).
