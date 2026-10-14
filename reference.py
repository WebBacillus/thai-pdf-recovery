"""An exact outline index of local reference fonts, grouped by PostScript name."""

import io
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

from fontTools.ttLib import TTFont

from glyph import outline


def font_name(name):
    """Remove only a PDF subset prefix; preserve the family and style."""
    return re.sub(r"^[A-Z]{6}\+", "", str(name).lstrip("/")).casefold()


@dataclass
class ReferenceFont:
    source: str
    name: str
    sha256: str
    shapes: dict
    origins: dict


class ReferenceCatalog:
    """Load once, reuse across PDFs. No cross-style or code-number inference."""

    def __init__(self, directory, *, skip_hashes=(), strict=True):
        directory = Path(directory).resolve()
        if not directory.is_dir():
            raise ValueError(f"Reference directory does not exist: {directory}")
        self.fonts = {}
        self.manifest = []
        self.errors = []
        self.skip_hashes = set(skip_hashes)
        self.strict = strict
        for path in sorted(directory.rglob("*")):
            if path.suffix.lower() in {".ttf", ".otf"}:
                self._try_add(str(path), path.read_bytes())
            elif path.suffix.lower() == ".zip":
                with ZipFile(path) as archive:
                    for name in sorted(archive.namelist()):
                        if name.lower().endswith((".ttf", ".otf")):
                            self._try_add(f"{path}!{name}", archive.read(name))

    def _try_add(self, source, data):
        digest = sha256(data).hexdigest()
        if digest in self.skip_hashes:
            return
        try:
            self._add(source, data)
        except Exception as exc:
            if self.strict:
                raise
            self.errors.append({'source': source, 'sha256': digest,
                                'error': f'{type(exc).__name__}: {exc}'})
        self.skip_hashes.add(digest)

    def _add(self, source, data):
        with TTFont(io.BytesIO(data)) as font:
            name = font["name"].getDebugName(6)
            if not name:
                raise ValueError(f"Reference has no PostScript name: {source}")
            labels, origins = {}, {}
            for table in font["cmap"].tables:
                if table.isUnicode():
                    for value, glyph in table.cmap.items():
                        if value == 0xFFFD or 0xD800 <= value <= 0xDFFF:
                            continue
                        labels.setdefault(glyph, set()).add(value)
                        origins.setdefault((glyph, value), set()).add("cmap")
            substitutions = []
            if "GSUB" in font:
                for lookup in font["GSUB"].table.LookupList.Lookup:
                    for table in lookup.SubTable:
                        if lookup.LookupType == 7:
                            table = table.ExtSubTable
                        if type(table).__name__ == "SingleSubst":
                            substitutions.extend(table.mapping.items())
            # Follow chains of alternate Thai marks to a fixed point.
            for _ in range(len(substitutions) + 1):
                changed = False
                for base, variant in substitutions:
                    values = labels.get(base, set())
                    if values and not values.issubset(labels.get(variant, set())):
                        labels.setdefault(variant, set()).update(values)
                        for value in values:
                            origins.setdefault((variant, value), set()).add("GSUB")
                        changed = True
                if not changed:
                    break
            shapes, shape_origins = {}, {}
            for glyph, values in labels.items():
                shape = outline(font, font.getGlyphID(glyph))
                if shape:
                    shapes.setdefault(shape, set()).update(values)
                    for value in values:
                        shape_origins.setdefault((shape, value), set()).update(origins[(glyph, value)])
            digest = sha256(data).hexdigest()
            self.fonts.setdefault(font_name(name), []).append(
                ReferenceFont(source, name, digest, shapes, shape_origins)
            )
            self.manifest.append({"source": source, "postscript_name": name, "sha256": digest})

    def matching(self, name):
        return self.fonts.get(font_name(name), [])
