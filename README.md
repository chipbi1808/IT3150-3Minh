# OCR metadata contract

Shared metadata contract and validators for page images, OCR lines, mathematical formula regions, reconstruction layout, processing outcomes, and review revisions. This repository slice defines data contracts; it does not run image processing, OCR models, formula recognition, or grading.

## Setup

Python 3.10 or newer:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

## Validate the synthetic fixture

```bash
python -m src.contracts examples/pipeline_scenarios.json
python -m pytest tests/ -q
```

The bundle uses `schema_version: 2`. Contract validation checks structure and references; it does not claim model accuracy, image correctness, or human approval.

Validation also enforces stage prerequisites, mask source frames, text reading order, exactly-once placement, and matching approval/correction snapshots. `validate_revision_currentness()` requires the caller's current input hash and checks it against both the selected revision and the bundle. Historical revisions remain intact.

## Import a saved legacy bundle

The old schemas and runtime validator have been removed. A one-way importer preserves the complete input under `migration.source_bundle`, marks OCR for human review, and leaves formula processing `not_run` because the legacy data cannot establish whether formulas were detected:

```bash
python -m src.contracts.migrate_v1 old_bundle.json migrated.json
```

Review the migrated output against the original images before operational use. It has no associated `exam_id` because the legacy `exam_id` represented a submission; its identity is carried as `submission_id` and in migration provenance.

Page/line order follows the saved indices; invalid indices are rejected rather than renumbered. Failed pages and stage errors remain explicit, with raw text retained for review. A page failure with no known cause does not imply a decode failure or successful preprocessing. The destination must differ from the source artifact, including file aliases.

See [the contract reference](docs/metadata_contract.md) for schema fields, coordinate conventions, traceability, failure states, and limitations.
