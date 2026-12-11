# Group 6 - OTA Update Manager

SysML model and requirements for the Automotive Systems Engineering Processes course.

## Project files

- `model/ota.gaphor`: Gaphor model with Use Case, BDD, IBD and Vertical Slice diagrams.
- `docs/ota_stakeholder.sdoc`: 9 stakeholder requirements.
- `docs/ota_system.sdoc`: 32 system requirements.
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

The model contains 65 requirements, 56 deriveReqt relationships and four satisfy relationships. These links document model traceability; they are not evidence of executed verification tests.

## Validation and status

- StrictDoc HTML export completed with exit code 0.
- Sync check: no additions, text changes, name changes or new deriveReqt links; zero warnings.
- All four diagrams opened in Gaphor.

This is a work-in-progress submission. Remaining review items include stakeholder coverage, timing budgets, physical component allocation, interface-flow semantics and Group 3 cross-review findings.
