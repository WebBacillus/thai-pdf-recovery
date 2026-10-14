"""Stable glyph outline signatures and PDF ToUnicode entry pattern."""

import re

from fontTools.pens.recordingPen import DecomposingRecordingPen

PAIR = re.compile(r"(<([0-9A-Fa-f]{4})>\s*)<([0-9A-Fa-f]+)>")


def outline(font, gid):
    names = font.getGlyphOrder()
    if gid >= len(names):
        return None
    glyphs = font.getGlyphSet()
    pen = DecomposingRecordingPen(glyphs)
    glyphs[names[gid]].draw(pen)
    points = [value for _, args in pen.value for value in args
              if isinstance(value, tuple) and len(value) == 2
              and isinstance(value[0], (int, float))]
    if not points:
        return None
    x0 = min(value[0] for value in points)
    y0 = min(value[1] for value in points)
    return tuple((op, tuple((round(value[0] - x0, 3), round(value[1] - y0, 3))
                            if isinstance(value, tuple) and len(value) == 2
                            and isinstance(value[0], (int, float)) else value
                            for value in args)) for op, args in pen.value)
