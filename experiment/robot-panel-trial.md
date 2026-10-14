# Smart Robot Cleaner Thai panel trial

Date: 2026-10-15 (Asia/Bangkok). Branch: `fix/panel-reading-order`.

## Result

Explicit panel ordering transfers to this leaflet, but the current text-only
exporter is insufficient for a complete usable manual. Do not replace the source
folder's `content.md` with this trial output.

Input: `TDG Robot Cleaner User Manual_20230117-TH .pdf` (Thai manual).
The English PDF in the same directory was not evaluated in this trial.
Source SHA-256 and full page dimensions are in
`layouts/smart-robot-cleaner-th.json`.

The single PDF page has 29 panels: cover, contents, then printed pages 01–27.
Their order is left to right in three rows (9, 10, and 10 panels). Boundaries
were checked visually against the original and its vector panel borders.

## Measurements

| Export | Extracted BODY text items | Missing extracted items | Replacement characters | Status |
| --- | ---: | ---: | ---: | --- |
| Default exporter from main, replay of current Docling result | 431 | 431 | 0 | Two image placeholders (30 characters) |
| Picture traversal, no panel layout | 431 | 0 | 0 | partial: reading order unverified |
| Explicit panel layout before visual review annotations | 431 | 0 | 0 | accepted by extraction checks, insufficient on visual review |
| Explicit panel layout with review annotations | 431 | 0 | 0 | partial: known inner-column/table/missing-value limitations |

Docling produced two PictureItems, no TableItems and no key-value items. Each of
the 431 extracted text items was assigned to exactly one panel, without duplicate
refs. Full pipeline runs used a backup of the existing knowledge database at
revision 608; neither source PDF nor the normal knowledge database was modified.

All 25 pipeline and panel regression tests passed. These tests confirm the
reported behavior and limits, not completeness of the manual.

## Verified failures remaining

- Panel 13: the left column describes spot cleaning, while the right column
  describes edge cleaning. Row sorting interleaves their headings and sentences.
  Similar multi-block pages need reviewed internal reading regions; panel boundaries
  alone cannot establish that order.
- Panel 27: original specification table visibly contains `2600 mAh`, `600 ml`,
  `Max. 100 min`, and `300 - 360 min`. These values are absent from extracted
  text and therefore from panel output. Retaining every extracted TextItem cannot
  recover text that Docling did not extract.
- Maintenance/troubleshooting tables in panels 20 and 24–27 are flattened into
  text. Problem/solution and part/frequency associations need structured recovery.
  The existing guard against TableItems does not detect tables mislabeled as pictures.
- Device/button icons and figure-label relationships are not reconstructed.

## Next implementation work

Use panel boundaries as the outer reading order, then classify content inside each
panel: ordered subregions for columns, structured table extraction for tables, and
visual/OCR recovery for missing specification values. Compare the resulting fields
and question/answer associations against the original before publication. Evaluate
cropped panels with Docling as an alternative to postprocessing the giant page.

## Reproduce

```sh
./run.sh '/path/to/TDG Robot Cleaner User Manual_20230117-TH .pdf' \
  --knowledge /path/to/knowledge.sqlite --knowledge-revision 608 \
  --panel-layout layouts/smart-robot-cleaner-th.json \
  --output results/new-robot-panel-run
.venv/bin/python -m unittest test_pipeline test_reading_order test_robot_panels -v
```

Select an available revision when using another database. Cached fixture tests
`test_robot_panels` run without PDF model inference. The fixture includes derived
manual text; rights remain with the original document owner.

Local reviewed result: `results/robot-panels-reviewed/document.md`, alongside
`report.json`. Earlier `results/robot-panels` output predates review annotations
and must not be treated as a complete manual despite its accepted status.
