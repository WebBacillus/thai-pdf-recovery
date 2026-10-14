# Smart Plug panel reading order trial

Date: 2026-10-15 (Asia/Bangkok)

## Evidence and change

The original Smart Plug export contained two image placeholders, while the
Docling document contained 113 text items under two PictureItems. Enabling
picture traversal restored those items but left Google Home steps in the order
1–2, FAQ, 7, 3–4, 5–6. Unicode repair did not fix reading order.

The explicit panel layout follows printed pages 01–07 in the upper row, then
08–14 in the lower row. Text boxes must fit entirely in exactly one region.
No source text is rewritten; same-line fragments are joined left to right.
Source hash and page dimensions guard against using the layout on another PDF.

## Validation

- Actual cached Docling result: 113 body items, all assigned once to 14 panels.
- Fresh full pipeline conversion from original PDF: accepted with evidence
  revision 608, using a SQLite backup of the existing local knowledge database.
- No missing extracted body text and zero replacement characters.
- EZ and AP steps: 1–6; Google Home: 1–7; FAQ follows Google Home.
- A separate run using only the experiment font directory was partial with
  154 replacement characters because Kanit references were unavailable in that
  small library. The panel assignment still preserved all 113 items.
- All 22 pipeline and reading-order tests passed.
- Regression tests cover the real cached failure, crossing regions, incorrect
  dimensions/source, same-line fragments, empty exports and pipeline status.

Local fresh output: `results/smart-plug-panels-verified/document.md`.
Its report contains per-panel text refs and knowledge revision. Results and
SQLite backups are excluded from Git. The source manuals were not overwritten.

## Reproduce

Use the original PDF whose hash is recorded in `layouts/smart-plug.json` and a
knowledge database containing the required reference fonts:

```sh
./run.sh '/path/to/03 TDG Smart Plug User Manual-TH 20220614.pdf' \
  --knowledge /path/to/knowledge.sqlite --knowledge-revision 608 \
  --panel-layout layouts/smart-plug.json --output results/new-panel-run
.venv/bin/python -m unittest test_pipeline test_reading_order -v
```

Revision 608 belongs to the local trial database; select an available revision
when reproducing with another database. The cached fixture can be tested without
loading PDF models using `python -m unittest test_reading_order -v` in the venv.

## Limits

This is a text-only panel ordering path, not an automatic panel detector. It
requires reviewed boundaries and reading order for each input. Coverage is
relative to extracted BODY TextItems, not all visible PDF text. Screenshots,
images, tables, typography, and semantic heading/list reconstruction are outside
this trial. General Docling exports are marked partial when pictures have child
items because their order has not been independently established.

The fixture is derived from the Smart Plug manual already used locally. PDF,
font, and manual text rights remain with their original owners; the project MIT
license does not grant additional rights to those materials.
