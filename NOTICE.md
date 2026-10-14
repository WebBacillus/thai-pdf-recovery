Thai cell merging and text normalization are adapted from the Mentor parser
via text_recovery/markdown/ (snapshot 2026-10-12). The MIT license is in LICENSE.
thai_cells.py retains its version guard and cell parity checks.
thai_text.py retains only the fold and cluster normalization routines;
IR traversal, counters, and lint tools are omitted.

This standalone project is based on 07_text-recovery/minimal_thai_pdf.
SQLite knowledge and recovery orchestration are new; Aktiv transfer/offset rules
are adapted from the local historical experiments (2026-10-14).
