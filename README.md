# Thai PDF Recovery

**A PDF can look right and still copy as broken Thai.** Thai PDF Recovery is a command line proof of concept that repairs supported text mappings before Docling exports Markdown. It was built and tested on selected TrueX device manuals, where broken character mappings and out of order leaflet panels can make extracted instructions unusable.

## Before and after

| Extracted from the original PDF | Extracted after repair |
| --- | --- |
| ภาษาไทย �ารทดลอง �า �า | ภาษาไทย การทดลอง กา กา |
| �ารแปลงภาษาไทย �ารทดลอง | การแปลงภาษาไทย การทดลอง |

This is actual `pdftotext` output from a controlled fixture, not OCR or a mockup. The PDF already contained the glyph for `ก`; one missing Unicode mapping caused five replacement characters. After repair, the extracted text matched the readable reference exactly.

## What the trials showed

| TrueX manual | Result |
| --- | --- |
| Smart Plug | The original export produced two image placeholders. Picture traversal recovered 113 text items, and a reviewed 14 panel layout put the Google Home steps back in order. |
| Smart Robot Cleaner | All 431 text items that Docling extracted were assigned once across 29 panels. The result stayed `partial`: some columns were interleaved, tables were flattened, and some visible specification values were never extracted. |

See the [Smart Plug trial](experiment/panel-reading-order.md) and [Robot Cleaner trial](experiment/robot-panel-trial.md) for the inputs, checks, and limits. These are individual trials, not accuracy rates across Thai PDFs.

## How it works

```mermaid
flowchart LR
    A[PDFs and reference fonts] --> B[Collect evidence]
    B --> C[(SQLite evidence library)]
    C -->|Fixed evidence revision| D[Repair and verify PDF]
    A -->|Source PDF| D
    D --> E[Docling extraction]
    E --> F[Markdown export and checks]
    H[Optional reviewed panel layout] --> F
    F --> G[Repaired PDF, Markdown, and report]
```

- **Repair from evidence.** The pipeline uses known Unicode mappings and glyph outlines, with stricter checks before transferring labels between fonts. Inferred mappings do not become independent evidence.
- **Keep repair and layout separate.** A valid character mapping cannot fix step order. Reviewed panel layouts add reading order for a specific PDF and are checked against its source hash and page dimensions.
- **Make gaps visible.** Raw Markdown is kept alongside the cleaned export. The report records the evidence revision and flags uncertainty instead of treating every export as complete.

## Try it locally

Install [uv](https://docs.astral.sh/uv/) and run from the checkout. Setup uses Python 3.12 and the lockfile. PDF conversion runs with the Docling model cache offline; have the models for the pinned Docling version in your local Hugging Face cache before running the last command. Setup does not download model weights.

```sh
./setup.sh
.venv/bin/python -m unittest discover -v
./run.sh /path/to/authorized-manual.pdf --references /path/to/fonts \
  --output results/manual-01
```

Use a new output directory. A successful or partial run writes `repaired.pdf`, `document.raw.md`, `document.md`, and `report.json`. Exit codes: `0` accepted, `3` partial, `2` rejected or invalid options, `1` failed. See `./run.sh --help` for batch ingestion, `--panel-layout`, and replay against an earlier `--knowledge-revision`.

The committed tests for Markdown and panel ordering run without the original PDFs, reference fonts, or model downloads. Corpus regression tests skip unless the local inputs in [the experiment manifest](experiment/manifest.json) are present. The pipeline is for PDFs with embedded text, not scans; it does not run OCR or guarantee complete reading order or table reconstruction.

**Stack:** Python 3.12, Docling, pypdf, FontTools, SQLite, uv.

**License:** See [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md) for code and attribution. TrueX manual content, including text in derived fixtures, and other third party material remain subject to their own terms.
