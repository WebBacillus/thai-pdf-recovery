"""ADMITTED (2026-10-09) -- docling-parse's word and line merge, ported, with ONE rule changed: a
zero-advance Thai mark is glued to the base glyph it is drawn on. Installed by ``engine.converter``
(``thai_cells=True``) as a patch of Docling's page backend, so layout AND TableFormer read the
fixed cells. It replaced the string helper ``thai_mark_space`` (now ``bench/candidates/``).

WHY (the trace, ``bench/thai_cells_probe.py glyphs|run``; upstream docling-parse v7.18.0 C++,
matched to the installed 7.18.0 wheel by its strings; docs/FINDINGS.md section 11):

* docling-parse makes ONE char cell per glyph, in content-stream order; the box is the pen
  position .. pen + /W advance (not the ink), y the font's ascent/descent. A Thai mark is a
  zero-width cell at whatever pen origin the producer chose.
* Words and lines are made by merging CONSECUTIVE cells (``page_item_sanitators/cells.h``
  ``contract_cells_into_lines_v1``): adjacent when the unsigned distance from the run's
  bottom-right corner to the next cell's bottom-left corner (and top-right to top-left) is under
  ``factor * average_char_width(run)`` (width / code points); after a merge the run's right
  corners are the LAST cell's. Words: 0.33 and a gap splits; lines: 1.0 and a " " is inserted past
  0.33. No Unicode test anywhere: a mark is merged like a letter.
* A producer that positions the mark itself (LibreOffice, Chrome/Skia, Adobe InDesign) puts the
  zero-width cell past, behind or above the base's advance end: the run's edge jumps to the mark,
  so the step into the mark AND the step out of it count -- hence ``ข ้ อมูล`` / ``ฝั ่ ง`` in the
  line text, and mark-only word cells, which Docling's TableFormer input (``get_cells_in_bbox``,
  ``intersection_over_self > 0.8``, 0 for a zero-area cell) silently drops (``เคร อง``).
* docling-parse's own thresholds cannot fix it: every setting that removes the Thai spaces removes
  real spaces in PDFs that draw none (``bench/candidates/REJECTED.md``).

THE RULE (``fix=True``; everything else is the C++ algorithm line for line, ``fix=False``
reproduces docling-parse's word and line cells exactly -- text, the 8 corners, font, order -- on
7,732 of 7,732 pages: corpus 5,089, TrueX 711, public Thai 1,932): a char cell is a *mark cell*
when it has zero advance and its text is only Thai combining marks (U+0E31, U+0E34-0E3A,
U+0E47-0E4E, their legacy PUA forms) or U+FFFD (an unmapped mark). It is *attached* to the run it
follows when the run's last base glyph is a Thai letter, both read left to right, and the mark is
drawn on that base: its pen origin within [-0.5h, advance + 0.5h] along the base's baseline and
within 0.5h across it (h = the base's font box height; measured in the base's own frame, so italic
and rotated lines too). Attached: the text is appended with no space, and the next glyph is
measured from the base's end OR the mark's pen position, whichever is nearer -- the base for a
producer that shifts the mark off the pen path and back, the mark for one that steps every glyph by
a negative Tc (icbc: the base alone added the steps up and split ``ทั้|งนี้``). The base's end counts
only when the step after the base is no wider than the line's own letter step there (+0.15 pt):
a wider step may be a word space set by positioning alone, and then docling-parse's own measure
stands (icbc's justified AngsanaNew printed ``เหล่านี้ นอกจาก`` with a 1.57 pt gap where its letters
step ~1 pt -- removed by the first version, found by the audit below). The average char
width stays docling-parse's own (``MARKS_IN_AVERAGE``). Sub-rule, counted apart: a zero-advance
space cell between a Thai letter and a mark cell is dropped (TrueMoney ``ฉ ่ำ``). The hook rebuilds
only pages whose cells hold a mark, and only after the port reproduced docling-parse's own cells
on that page; otherwise those stay (counted).

MEASURED 2026-10-09 (from ``bench/``, ``../.venv/bin/python``):

* ``thai_cells_probe.py run corpus|truex|thai_public`` (docling-parse alone, rule off vs on):
  marks attached 126,824/126,841 | 59,190/59,190 | 209,914/270,459 (60,514 follow a legacy-
  encoded base that is no Thai letter, untouched); mark-only word cells 249 -> 38 | 20,518 -> 29 |
  692 -> 553; spaces before a mark in line text 328 -> 1 | 17,133 -> 0 | 628 -> 351; spaces added
  anywhere 0 | 0 | 0; pages whose characters changed 0 | 0 | 0.
* ``export_diff.py d0fast d0thai`` (Docling, 154 documents): 0 non-Thai documents changed (20 more
  differ only by TableFormer's float noise); every changed string is whitespace (224 texts, 26
  cells) or a regained mark (45 cells); characters lost 0, gained 59 (marks, into table cells).
  ``export_diff.py tx0 tx1`` (TrueX 72): spaces before a mark in text 15,676 -> 0; 672 table cells
  regain their marks (2,423 marks / U+FFFD), 0 characters lost.
* ``thai_captions.py d0fast:admitted d0thai:admitted-thai_mark_space``: synthetic Thai captions
  right 42 -> 44 of 99 (the two: spaces AFTER a mark, which the string helper never touched).
* ``docling_tables.py np_fast_admitted,np_thaicells``: synth tune perfect 74 -> 80 (cells 0.915 ->
  0.921), synth held 36 -> 36 (0.908), all real keys 130 / 0.751 -> 130 / 0.752.
* ``odl_bench.py score --arms np_fast_admitted,np_thaicells --only ad``: Thai line keys 58/58 and
  60/60 unchanged, spaces invented 7 / 24 unchanged; flags/10k 0.3 -> 0.2 and 3.7 -> 3.2;
  dictionary coverage 95.68 -> 95.73 and 95.03 -> 95.09.
* ``thai_mark_space`` on top of it would still change 1 string on the corpus (``สุน ัข``: the PDF
  draws a real space glyph there) and 0 on TrueX -- against 126 / 478 and 521 / 22,648 without it.
* ``thai_cells_probe.py speed 2``: +20 ms/page over 5 documents (dense Thai pages +56 ms, a
  non-Thai paper 0); about half is the per-page parity self-check, kept on purpose.

AUDITED 2026-10-09 (false positives first: a wrong change is worse than none):

* ``thai_fresh.py make|score`` -- a FRESH set, never looked at while the rule was written: 4,800
  lines of known text (the 120 line keys + 40 new mark-heavy lines) through Chrome, LibreOffice,
  XeLaTeX and LuaLaTeX (the TeX ones draw no space glyphs: a word gap is positioning alone) in five
  Thai fonts: real spaces dropped 0 of 9,504; invented spaces Chrome 62 -> 0, XeLaTeX 64 -> 0
  (100% exact), LibreOffice 1,126 -> 1,084 (all of it LibreOffice + Thonburi: two subsets of one
  font, docling-parse's enforce_same_font -- another cause, 0 times in the 7,732 real pages),
  LuaLaTeX 16 -> 16 (a zero-width ``้ำ`` cell: the gap is 4.7 pt, left alone on purpose).
* ``thai_cells_audit.py`` -- every removed space on the real pages, by the printed ink gap and by
  the Thai segmenter (inside a cluster / inside a word / at a word boundary): the removals at a word
  boundary with a printed gap were read on high-zoom crops; with the step rule above, none prints
  a word space (icbc p189 ``ทั้งนี้ข้อมูล`` prints solid; p120 keeps its space).
"""
from __future__ import annotations

import math
from collections import Counter

THAI_MARKS = frozenset("ัิีึืฺุู็่้๊๋์ํ๎")
# the legacy PowerPoint forms (helpers/thai_fold.PUA_TO_THAI): marks, and the two descender-less bases
PUA_MARKS = frozenset(chr(c) for c in list(range(0xF701, 0xF70F)) + list(range(0xF710, 0xF71B)) if c != 0xF70F)
PUA_BASES = frozenset("")
MARKISH = THAI_MARKS | PUA_MARKS | {"�"}
GUARD_X = 0.5
GUARD_Y = 0.5
STEP_TOLERANCE = 0.15
"""pt a step after a base may exceed the line's letter step there and still be read as inside the word."""
ZERO = 1e-3
MARKS_IN_AVERAGE = True
"""docling-parse's own average char width (marks counted). False leaves the attached marks out of
it: measured 2026-10-09 (``thai_cells_probe.py run corpus``) to pull superscript footnote numbers
into the Thai line ("ต่างๆ  1  ทำให้") -- 354 more spaces on 94 pages -- so the rule moves the
run's EDGE only."""

# --- docling-parse 7.18.0 utils/string.h ------------------------------------------------------

_SPACES = frozenset(map(chr, (0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x20, 0x85, 0xA0, 0x1680, *range(0x2000, 0x200B),
                              0x2028, 0x2029, 0x202F, 0x205F, 0x3000)))
_PUNCT = frozenset(" \t\n\r\f\v.,;:!?()[]{}'\"`‘’“”-–—_/\\|@#%&*+=<>")
_LIG_STR = frozenset(("ff", "fi", "fl", "ffi", "ffl"))
_LIG_CHR = frozenset(map(chr, range(0xFB00, 0xFB07)))


def _is_space(t: str) -> bool:
    return len(t) == 1 and t in _SPACES


def _is_punct_or_space(t: str) -> bool:
    if len(t) != 1:
        return False
    c = ord(t)
    return (t in _PUNCT or 0x2000 <= c <= 0x206F or 0x3000 <= c <= 0x303F or 0xFE50 <= c <= 0xFE6F
            or 0xFF00 <= c <= 0xFF0F or 0xFF1A <= c <= 0xFF1F or 0xFF3B <= c <= 0xFF5E)


def _is_ligature(t: str) -> bool:
    return bool(t) and (t in _LIG_STR or any(ch in _LIG_CHR for ch in t))


def _thai_base(ch: str) -> bool:
    return "ก" <= ch <= "ะ" or ch in "าำ" or ch in PUA_BASES


# --- page_items/page_cell.h -------------------------------------------------------------------

class _Cell:
    __slots__ = ("x0", "y0", "x1", "y1", "x2", "y2", "x3", "y3", "text", "font_name", "font_key", "ltr",
                 "rmode", "widget", "active", "lig", "mark", "base", "nmark", "pen", "lead", "src")

    def __init__(self, c):
        r = c.rect
        self.x0, self.y0, self.x1, self.y1 = r.r_x0, r.r_y0, r.r_x1, r.r_y1
        self.x2, self.y2, self.x3, self.y3 = r.r_x2, r.r_y2, r.r_x3, r.r_y3
        self.text = c.text
        self.font_name, self.font_key = c.font_name, c.font_key
        self.ltr = c.text_direction.value == "left_to_right"
        self.rmode, self.widget = c.rendering_mode, c.widget
        self.active, self.lig, self.src = True, False, c
        zero = self.length() < ZERO
        self.mark = zero and bool(self.text) and all(ch in MARKISH for ch in self.text)
        # the last base glyph of the run, in its own baseline frame: origin r0, unit vector u along the
        # baseline, advance length, font box height h (the box's extent across the baseline; an italic
        # box leans, a rotated line climbs -- 0.3 deg on the TrueX SC101 manual), Thai?
        self.base = None
        if not zero and self.text and not _is_space(self.text):
            n = self.length()
            ux, uy = (self.x1 - self.x0) / n, (self.y1 - self.y0) / n
            h = (self.x3 - self.x0) * -uy + (self.y3 - self.y0) * ux
            if h > ZERO:
                self.base = (self.x0, self.y0, ux, uy, n, h, _thai_base(self.text[-1]))
        self.nmark = 0
        self.pen = None         # right corners of the last ATTACHED mark: where the producer's pen is
        self.lead = None        # the line's typical letter step around the run's last base (pt; pre-pass)

    def length(self) -> float:
        return math.sqrt((self.x1 - self.x0) * (self.x1 - self.x0) + (self.y1 - self.y0) * (self.y1 - self.y0))

    def average_char_width(self) -> float:
        n = len(self.text) - (0 if MARKS_IN_AVERAGE else self.nmark)
        return self.length() / n if n > 0 else 0.0

    def _step(self, o) -> float:
        """Signed gap from this run's right edge to ``o``'s left edge, along the run's baseline."""
        ux, uy = (self.base[2], self.base[3]) if self.base is not None else (1.0, 0.0)
        return (o.x0 - self.x1) * ux + (o.y0 - self.y1) * uy

    def _base_end_counts(self, o) -> bool:
        """With marks attached, the base's end stands for the run's edge only when the step after the base
        is no wider than the line's typical letter step there (``_letter_steps``): inside a word the steps
        are even (0 pt in Chrome / LibreOffice, +0.4 pt in a tracked TrueX manual, 0.7-1.4 pt in icbc's
        justified lines); a wider step may be a word space set by positioning alone (icbc AngsanaNew:
        0.48 pt after ทั้งนี้ where the letters step ~0.2 -- measured 2026-10-09, bench/thai_cells_audit.py).
        Then the run's edge is the mark's pen, as docling-parse has it."""
        return self.pen is None or self._step(o) <= max(self.lead or 0.0, 0.0) + STEP_TOLERANCE

    def is_adjacent_to(self, o, eps_d0: float, eps_d1: float) -> bool:
        if self._base_end_counts(o):
            d0 = math.sqrt((self.x1 - o.x0) * (self.x1 - o.x0) + (self.y1 - o.y0) * (self.y1 - o.y0))
            d1 = math.sqrt((self.x2 - o.x3) * (self.x2 - o.x3) + (self.y2 - o.y3) * (self.y2 - o.y3))
            if d0 < eps_d0 and d1 < eps_d1:
                return True
        if self.pen is None:
            return False
        x1, y1, x2, y2 = self.pen                                  # docling-parse's own measure
        d0 = math.sqrt((x1 - o.x0) * (x1 - o.x0) + (y1 - o.y0) * (y1 - o.y0))
        d1 = math.sqrt((x2 - o.x3) * (x2 - o.x3) + (y2 - o.y3) * (y2 - o.y3))
        return d0 < eps_d0 and d1 < eps_d1

    def same_orientation(self, o) -> bool:
        return self.ltr == o.ltr or _is_punct_or_space(self.text) or _is_punct_or_space(o.text)

    def merge_with(self, o, delta: float) -> None:
        d0 = math.sqrt((self.x1 - o.x0) * (self.x1 - o.x0) + (self.y1 - o.y0) * (self.y1 - o.y0))
        if self.pen is not None:
            x1, y1 = self.pen[0], self.pen[1]
            dp = math.sqrt((x1 - o.x0) * (x1 - o.x0) + (y1 - o.y0) * (y1 - o.y0))
            d0 = min(d0, dp) if self._base_end_counts(o) else dp
        lead = o.lead
        if not self.ltr or not o.ltr:
            if delta < d0:
                self.text = " " + self.text
            self.text = o.text + self.text
            self.ltr = False
        else:
            if delta < d0:
                self.text += " "
            self.text += o.text
            self.ltr = True
        self.x1, self.y1, self.x2, self.y2 = o.x1, o.y1, o.x2, o.y2
        if o.base is not None:
            self.base = o.base
            self.lead = lead
        self.nmark += o.nmark
        self.pen = o.pen
        self.mark = False


# --- page_item_sanitators/cells.h -------------------------------------------------------------

class _Merger:
    def __init__(self, fix: bool, stats: Counter, tag: str):
        self.fix, self.stats, self.tag = fix, stats, tag

    def attachable(self, run: _Cell, m: _Cell) -> bool:
        """THE RULE: mark cell ``m`` is drawn on the last base glyph of ``run``."""
        if not (self.fix and m.mark and run.active and m.active and run.ltr and m.ltr):
            return False
        b = run.base
        if b is None or not b[6]:
            return False
        bx, by, ux, uy, n, h, _ = b
        along = (m.x0 - bx) * ux + (m.y0 - by) * uy          # = m.x0 - base.x0 on a horizontal line
        across = (m.x0 - bx) * -uy + (m.y0 - by) * ux        # = m.y0 - base.y0
        if not (-GUARD_X * h <= along <= n + GUARD_X * h and abs(across) <= GUARD_Y * h):
            return False
        self.stats[f"{self.tag}.attached"] += 1
        if "�" in m.text:
            self.stats[f"{self.tag}.attached_fffd"] += 1
        if m.font_name != run.font_name:
            self.stats[f"{self.tag}.attached_cross_font"] += 1
        return True

    @staticmethod
    def attach(run: _Cell, m: _Cell) -> None:
        run.text += m.text
        run.nmark += len(m.text)
        run.pen = (m.x1, m.y1, m.x2, m.y2)
        m.active = False

    @staticmethod
    def applicable(a: _Cell, b: _Cell, same_font: bool, block_spaces: bool) -> bool:
        if not a.active or not b.active:
            return False
        if block_spaces and (_is_space(a.text) or _is_space(b.text)):
            return False
        if same_font and a.font_name != b.font_name:
            if not _is_ligature(a.text) and not _is_ligature(b.text):
                return False
        return a.same_orientation(b)

    def left_to_right(self, cells, tol, same_font, f, fs, block, allow_reverse):
        n = len(cells)
        for i in range(n):
            ci = cells[i]
            if not ci.active:
                continue
            for j in range(i + 1, n):
                cj = cells[j]
                if self.attachable(ci, cj):
                    self.attach(ci, cj)
                    continue
                if not self.applicable(ci, cj, same_font, block):
                    break
                i_lig = _is_ligature(ci.text) or ci.lig
                j_lig = _is_ligature(cj.text) or cj.lig
                acw = ci.average_char_width()
                delta_0, delta_1 = acw * f, acw * fs
                eps_d1 = delta_0 + tol if (i_lig or j_lig) else delta_0
                if ci.is_adjacent_to(cj, delta_0, eps_d1):
                    ci.merge_with(cj, delta_1)
                    if i_lig and not j_lig:
                        ci.font_name, ci.font_key = cj.font_name, cj.font_key
                    ci.lig = _is_ligature(cj.text)
                    cj.active = False
                elif allow_reverse and cj.is_adjacent_to(ci, delta_0, eps_d1):
                    cj.merge_with(ci, delta_1)
                    if j_lig and not i_lig:
                        cj.font_name, cj.font_key = ci.font_name, ci.font_key
                    cj.lig = _is_ligature(ci.text)
                    ci.active = False
                else:
                    break
        cells[:] = [c for c in cells if c.active]

    def right_to_left(self, cells, tol, same_font, f, fs, block):
        for i in range(len(cells) - 1, -1, -1):
            ci = cells[i]
            if not ci.active:
                continue
            for j in range(i - 1, -1, -1):
                cj = cells[j]
                if self.attachable(cj, ci):
                    self.attach(cj, ci)
                    continue
                if not self.applicable(ci, cj, same_font, block):
                    break
                i_lig = _is_ligature(ci.text) or ci.lig
                j_lig = _is_ligature(cj.text) or cj.lig
                acw = ci.average_char_width()
                delta_0, delta_1 = acw * f, acw * fs
                eps_d1 = delta_0 + tol if (i_lig or j_lig) else delta_0
                if cj.is_adjacent_to(ci, delta_0, eps_d1):
                    cj.merge_with(ci, delta_1)
                    if j_lig and not i_lig:
                        cj.font_name, cj.font_key = ci.font_name, ci.font_key
                    cj.lig = _is_ligature(ci.text)
                    ci.active = False
                else:
                    break
        cells[:] = [c for c in cells if c.active]

    def contract(self, cells, tol, same_font, f, fs, block):
        self.left_to_right(cells, tol, same_font, f, fs, block, False)
        self.right_to_left(cells, tol, same_font, f, fs, block)
        self.left_to_right(cells, tol, same_font, f, fs, block, True)


def _remove_duplicate_cells(cells, eps=0.5, same_line=True):
    def close(ax, ay, bx, by):
        return math.sqrt((ax - bx) * (ax - bx) + (ay - by) * (ay - by)) < eps
    n = len(cells)
    for i in range(n):
        a = cells[i]
        if not a.active:
            continue
        for j in range(i + 1, n):
            b = cells[j]
            if same_line and abs(a.y0 - b.y0) > eps:
                break
            if not b.active:
                continue
            if (a.font_name == b.font_name and a.text == b.text and close(a.x0, a.y0, b.x0, b.y0)
                    and close(a.x1, a.y1, b.x1, b.y1) and close(a.x2, a.y2, b.x2, b.y2)
                    and close(a.x3, a.y3, b.x3, b.y3)):
                b.active = False
    cells[:] = [c for c in cells if c.active]


def _letter_steps(cells, window: int = 6) -> None:
    """Each base glyph's ``lead``: the median step between consecutive base glyphs around it on its line
    (stream order, +-``window`` steps, the step right after it left out -- that is the one tested), so
    a word gap set by positioning alone is told from the letter spacing of THIS line."""
    bases = [c for c in cells if c.base is not None and not c.mark]
    steps = []                                     # step from bases[k] to bases[k+1], or None
    for a, b in zip(bases, bases[1:]):
        bx, by, ux, uy, n, h, _ = a.base
        across = (b.x0 - bx) * -uy + (b.y0 - by) * ux
        st = (b.x0 - a.x1) * ux + (b.y0 - a.y1) * uy
        steps.append(st if abs(across) <= 0.25 * h and -h <= st <= h else None)
    for k, c in enumerate(bases):
        near = [steps[j] for j in range(max(0, k - window), min(len(steps), k + window + 1))
                if j != k and steps[j] is not None]
        if near:
            near.sort()
            c.lead = near[len(near) // 2]


def _drop_zero_width_spaces(cells, stats: Counter, tag: str):
    """Sub-rule: a zero-advance space cell between a Thai letter and a mark cell is no space."""
    keep = []
    for k, c in enumerate(cells):
        if (_is_space(c.text) and c.length() < ZERO and 0 < k < len(cells) - 1 and cells[k + 1].mark
                and cells[k - 1].text and _thai_base(cells[k - 1].text[-1])):
            stats[f"{tag}.zw_space_dropped"] += 1
            continue
        keep.append(c)
    cells[:] = keep


# --- the page ---------------------------------------------------------------------------------

WORD_FACTOR = 0.33          # DecodeConfig defaults (Docling passes only enforce_same_font=True)
LINE_FACTOR = 1.0
LINE_SPACE_FACTOR = 0.33
TOLERANCE = 1.0


def _to_pdf_cells(cells):
    from docling_core.types.doc.page import BoundingRectangle, PdfTextCell, TextDirection
    out = []
    for ind, c in enumerate(cells):
        s = c.src
        out.append(PdfTextCell(
            rect=BoundingRectangle(r_x0=c.x0, r_y0=c.y0, r_x1=c.x1, r_y1=c.y1, r_x2=c.x2, r_y2=c.y2,
                                   r_x3=c.x3, r_y3=c.y3, coord_origin=s.rect.coord_origin),
            rgba=s.rgba.model_copy(), text=c.text, orig=c.text, font_key=c.font_key, font_name=c.font_name,
            widget=c.widget, index=ind, rendering_mode=c.rmode,
            text_direction=TextDirection.LEFT_TO_RIGHT if c.ltr else TextDirection.RIGHT_TO_LEFT))
    return out


def words(char_cells, fix: bool = True, stats: Counter | None = None, same_font: bool = True):
    """docling-parse ``create_word_cells`` (pdf_decoders/page.h) on the page's char cells."""
    stats = stats if stats is not None else Counter()
    cells = [_Cell(c) for c in char_cells]
    if fix:
        _drop_zero_width_spaces(cells, stats, "words")
        _letter_steps(cells)
    _Merger(fix, stats, "words").contract(cells, TOLERANCE, same_font, WORD_FACTOR, 2.0 * WORD_FACTOR, True)
    cells[:] = [c for c in cells if not _is_space(c.text)]
    _remove_duplicate_cells(cells)
    return _to_pdf_cells(cells)


def lines(char_cells, fix: bool = True, stats: Counter | None = None, same_font: bool = True):
    """docling-parse ``create_line_cells`` (the sanitised cells it reuses at the defaults)."""
    stats = stats if stats is not None else Counter()
    cells = [_Cell(c) for c in char_cells]
    if fix:
        _drop_zero_width_spaces(cells, stats, "lines")
        _letter_steps(cells)
    _Merger(fix, stats, "lines").contract(cells, TOLERANCE, same_font, LINE_FACTOR, LINE_SPACE_FACTOR, False)
    _remove_duplicate_cells(cells)
    return _to_pdf_cells(cells)


def same_cells(a, b) -> bool:
    """Port output vs docling-parse output: text, the 8 corners, font, direction, order."""
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        if (x.text != y.text or x.font_name != y.font_name or x.font_key != y.font_key
                or x.text_direction != y.text_direction or x.index != y.index
                or x.rendering_mode != y.rendering_mode or x.widget != y.widget
                or _corners(x) != _corners(y)):
            return False
    return True


def _corners(c):
    r = c.rect
    return (r.r_x0, r.r_y0, r.r_x1, r.r_y1, r.r_x2, r.r_y2, r.r_x3, r.r_y3)


def needs_rebuild(seg_page) -> bool:
    """A page whose words or lines hold a Thai mark (or U+FFFD); every other page is left alone."""
    return any(any(ch in MARKISH for ch in c.text) for c in seg_page.word_cells) or \
        any(any(ch in MARKISH for ch in c.text) for c in seg_page.textline_cells)


# --- the hook: Docling's page backend, before layout and TableFormer read the cells ------------

STATS: Counter = Counter()
"""What the hook did since import: pages_thai, pages_rebuilt, pages_parity_failed, attached..."""
FIX = True
"""False: the hook rebuilds with the rule OFF -- the export must then equal Docling's own (a check
of the hook itself: coordinates, indices, the per-page char cells)."""
_original = None


def rebuild_page(result, seg_page, stats: Counter = STATS) -> bool:
    """On a page holding a Thai mark, replace docling-parse's word and line cells by the port's
    (rule on) -- only after the port with the rule OFF reproduced them exactly; otherwise
    docling-parse's own cells stay and the page is counted. Bottom-left origin, before the flip."""
    if not needs_rebuild(seg_page):
        return False
    from docling_parse.pdf_parser import ContentConfig, ContentLevel
    skip = ContentLevel.SKIP
    cc = ContentConfig(char_cells_content_level=ContentLevel.COMPUTE_AND_MATERIALIZE,
                       word_cells_content_level=skip, line_cells_content_level=skip,
                       shapes_content_level=skip, bitmaps_content_level=skip, include_bitmap_bytes=False)
    chars = result.get_page(content_config=cc).char_cells
    result._pages.pop(cc.cache_key(), None)          # the batch's own page stays the only cached one
    stats["pages_thai"] += 1
    if not (same_cells(words(chars, False), seg_page.word_cells)
            and same_cells(lines(chars, False), seg_page.textline_cells)):
        stats["pages_parity_failed"] += 1
        return False
    seg_page.word_cells = words(chars, FIX, stats)
    seg_page.textline_cells = lines(chars, FIX, stats)
    stats["pages_rebuilt"] += 1
    return True


def _get_segmented_page(self):
    # ThreadedDoclingParsePageBackend.get_segmented_page (Docling 2.126) + rebuild_page before the flip
    if not self.is_valid():
        return None
    if self._seg_page is None:
        seg_page = self._result.get_page()
        rebuild_page(self._result, seg_page)
        page_height = seg_page.dimension.height
        for tc in seg_page.textline_cells:
            tc.to_top_left_origin(page_height)
        for tc in seg_page.char_cells:
            tc.to_top_left_origin(page_height)
        for tc in seg_page.word_cells:
            tc.to_top_left_origin(page_height)
        self._seg_page = seg_page
    return self._seg_page


def install() -> None:
    """Patch ThreadedDoclingParsePageBackend.get_segmented_page (idempotent). The patched body is a
    copy of Docling 2.126's, and the port is of docling-parse 7.18.0: other versions refuse."""
    global _original
    from importlib.metadata import version
    if not version("docling").startswith("2.126.") or version("docling-parse") != "7.18.0":
        raise RuntimeError(f"thai_cells is a port of docling 2.126 / docling-parse 7.18.0, found "
                           f"{version('docling')} / {version('docling-parse')}: re-port and re-measure")
    from docling.backend.docling_parse_backend import ThreadedDoclingParsePageBackend as B
    if _original is None:
        _original = B.get_segmented_page
        B.get_segmented_page = _get_segmented_page


def uninstall() -> None:
    global _original
    from docling.backend.docling_parse_backend import ThreadedDoclingParsePageBackend as B
    if _original is not None:
        B.get_segmented_page = _original
        _original = None
