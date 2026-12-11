# Group 6 - OTA Update Manager

SysML model and requirements for the Automotive Systems Engineering Processes course.

## Project files

- `model/ota.gaphor`: Gaphor model with Use Case, BDD, IBD and Vertical Slice diagrams.
- `docs/ota_stakeholder.sdoc`: 17 stakeholder requirements (8 driver, 5 OEM, 4 service technician).
- `docs/ota_system.sdoc`: 41 system requirements.
- `docs/ota_component.sdoc`: 18 software component requirements.
- `docs/ota_unit.sdoc`: 6 unit requirements.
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

## Vertical slice coverage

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

The model contains 82 requirements, 65 deriveReqt relationships and 13 satisfy relationships. These links document model traceability; they are not evidence of executed verification tests.

## Validation and status

- StrictDoc HTML export completed with exit code 0.
- Sync check: no additions, text changes, name changes or new deriveReqt links; zero warnings.
- All four diagrams opened successfully in Gaphor. The revised Use Case diagram was visually checked, including the Service Technician and both new use cases.

The stakeholder requirements, BDD and IBD have been updated. All 82 requirements are synchronized between StrictDoc and Gaphor. Remaining tasks include timing budget allocation, physical component mapping, formal interface-flow definitions and addressing Group 3 cross-review feedback.
