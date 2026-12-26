# Thai PDF Pipeline

A standalone Docling proof of concept for recovering broken Thai text in PDFs, developed and evaluated on selected TrueX device manuals. It collects local evidence in SQLite, repairs supported Unicode mappings, verifies the repaired PDF, and exports Markdown. It does not depend on `07_text-recovery` or the Customer Support Agent repository.

**Scope:** PDFs with embedded text, not scanned documents. OCR is disabled. The pipeline does not guess missing Thai words or guarantee complete layout recovery.

## Quickstart

Install [uv](https://docs.astral.sh/uv/). Setup uses Python 3.12 and the locked dependencies. For PDF-to-Markdown conversion, populate the local Hugging Face cache with the models required by the pinned Docling version before running offline. `setup.sh` installs Python dependencies but does not download models.

```sh
./setup.sh
./run.sh --help
./run.sh --status

# Collect evidence from your authorized local PDFs and reference fonts.
./run.sh /path/to/manuals --references /path/to/reference-fonts --ingest-only

# Recover one PDF using the current evidence library.
./run.sh /path/to/manual.pdf --output results/manual-01

# For a batch, collect evidence from all inputs before repairing individual PDFs.
./run.sh /path/to/manuals --references /path/to/reference-fonts --output results/batch-01
```

The default database is `data/knowledge.sqlite`; override it with `--knowledge PATH`. Reference fonts may be a local `data/fonts/` directory or a path passed via `--references`. The importer scans for TTF, OTF, and ZIP files recursively. Once fonts are ingested, later runs can reuse the database without access to the original font directory. Unreadable fonts are skipped and reported by `--status`. Reimporting identical PDFs or fonts does not add duplicate evidence.

## Outputs and exit codes

Choose a new `--output` directory for each run. Source PDFs and previous outputs are not overwritten. Batch runs create per-file directories and a `summary.json`.

| Status | Outputs for a single PDF | Exit code |
| --- | --- | --- |
| `accepted` | `repaired.pdf`, `document.raw.md`, `document.md`, `report.json` | `0` |
| `partial` | The same artifacts, with unresolved issues noted in the report | `3` |
| `rejected` | `report.json` for unsupported or unreadable input | `2` |
| `failed` | `report.json` if conversion or verification fails | `1` |

Batch exit codes prioritize `failed`, then `rejected`, then `partial`. Invalid settings or an existing output directory return `2`. `accepted` means the run passed its checks, not that every character, table cell, or reading-order decision was independently verified. Accepted offset mappings can still be marked `approximate: true`; partial output may contain replacement characters or incomplete mappings.

## Evidence and replay

The SQLite library records original ToUnicode mappings, glyph features, font styles, source hashes, and run reports. Unique outline matches can become direct evidence. Regular profiles merge only when enough outlines agree without conflicting known labels; font names alone are not enough. Light, Medium, and Bold transfers require target anchors. The approximate SemiBold/Italic offset policy is limited to the tested Aktiv range and must pass masked checks. Inferred mappings are not added back as independent evidence.

Batches freeze an evidence revision before repair. To replay a run against an earlier revision without ingesting new PDFs or fonts:

```sh
./run.sh /path/to/manual.pdf --knowledge data/knowledge.sqlite \
  --knowledge-revision 8 --output results/replay-01
```

Keep the same code and policy version when comparing mapping decisions. Changes to dependencies or models can still affect the generated PDF and Markdown layout. Back up SQLite after the process exits; the proof of concept has no server.

## Reviewed panel layouts

Use `--panel-layout` when a multi-panel leaflet needs an explicit reading order:

```sh
./run.sh /path/to/smart-plug.pdf --panel-layout layouts/smart-plug.json \
  --output results/smart-plug-panels
```

A layout is tied to the original PDF's SHA-256 and page dimensions. Panel coordinates are PDF points relative to the top-left corner, and the `panels` array defines reading order. Panel export retains body text, not images or original table structure. Ambiguous placement, missing provenance, or unsupported table/key-value items fail instead of producing an unverified order.

The [Smart Plug trial](experiment/panel-reading-order.md) documents the reviewed 14-panel layout. The [Smart Robot Cleaner trial](experiment/robot-panel-trial.md) captured all 431 extracted text items across 29 panels but remained `partial` because of within-panel ordering, table structure, and missing specification text. Coverage measures text Docling extracted; it cannot prove that Docling saw everything in the PDF. `convert.py --panel-layout` is available for export without PDF repair or a quality report; prefer `run.sh` for audited output.

## Conservative Markdown cleanup

The normal pipeline retains `document.raw.md` and writes a cleaned `document.md`. The cleaner removes image placeholders, normalizes line endings, and collapses excess blank lines without rewriting wording, steps, panel headings, tables, or Markdown hard breaks. Cleanup cannot recover missing text, infer reading order, or upgrade an extraction's quality status.

```sh
.venv/bin/python clean_markdown.py /path/to/document.md \
  --output results/clean-01 --source-report /path/to/report.json
```

The standalone command retains the raw Markdown and records hashes and cleanup counts in `clean-report.json`. Omit `--source-report` if unavailable; the extraction status will be `unknown`.

## Tests and local experiments

Run the regression suite from the repository root. The Markdown and panel tests use committed Docling JSON fixtures or synthetic input and do not require private PDFs, local fonts, or model downloads. `test_pipeline` is automatically skipped if the local inputs listed in `experiment/manifest.json` are missing.

```sh
.venv/bin/python -m unittest discover -v
```

To reproduce the original corpus-based regressions, supply the authorized inputs listed in `experiment/manifest.json`. These inputs are not included in Git. To audit a different local corpus, use `truex_corpus.py` (requires Poppler's `pdftotext`):

```sh
.venv/bin/python -m unittest -v test_pipeline
.venv/bin/python experiment/truex_corpus.py /path/to/manuals \
  --output experiment/results/truex-01 --skip-markdown
```

The corpus experiment uses its own database, not the default one. Remove `--skip-markdown` to include Docling export. Its report distinguishes unknown mappings, unknown glyph codes actually used, and replacement characters in extracted text. These counts do not measure full text or layout accuracy.

## License and source material

See [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md) for code licensing and attribution. TrueX manuals, reference fonts, and third-party material remain subject to their own terms. Original PDFs, fonts, generated outputs, and SQLite state are local and are not included in Git.
