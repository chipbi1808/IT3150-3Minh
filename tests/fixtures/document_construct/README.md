# Real OCR metadata fixtures

Captured byte-for-byte on 2026-12-10 from local OCR runs. `captures.json` records
the input manifests and SHA-256 of every captured JSON file. Snapshots include
19-line SVTR enriched and legacy runs, an 11-line formula/mixed classification
run, and a three-page HunyuanOCR run with 72 lines.

Paths remain relative to the original artifact root, so tests copy `outputs/`
into a temporary artifact root. This nested `outputs/` is fixture data tracked
in Git, not the ignored repository-root output directory.

No image, raw-response binary, `.env`, API credential, model weight or inference
runtime is required. Image/crop references are preserved as provenance; these
fixtures do not claim the referenced pixels are available. Tests synthesize
empty/unknown/malformed/missing/confirmed cases in memory or temporary copies;
these variations are not new real OCR captures.
