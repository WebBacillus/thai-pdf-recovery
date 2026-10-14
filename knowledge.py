"""Append-only SQLite evidence, with immutable revision views for each run."""
import io
import json
import sqlite3
import unicodedata
from hashlib import sha256
from pathlib import Path

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from pypdf import PdfReader

from glyph import outline
from reference import font_name
from recovery import embedded_font, font_objects, read_mapping, used_codes


def signature(shape):
    return sha256(json.dumps(shape, separators=(",", ":")).encode()).hexdigest() if shape else None


def features(font, gid):
    names = font.getGlyphOrder()
    if gid >= len(names):
        return None
    glyphs = font.getGlyphSet()
    pen = DecomposingRecordingPen(glyphs)
    glyphs[names[gid]].draw(pen)
    bounds = BoundsPen(glyphs)
    glyphs[names[gid]].draw(bounds)
    if not bounds.bounds:
        return None
    from collections import Counter
    ops = Counter(op for op, _ in pen.value)
    x0, y0, x1, y1 = bounds.bounds
    return [ops["moveTo"], ops["qCurveTo"], ops["lineTo"], x1 - x0, y1 - y0]


def equivalent(left, right):
    return unicodedata.normalize("NFKC", left) == unicodedata.normalize("NFKC", right)


class Knowledge:
    def __init__(self, path):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value INTEGER);
            INSERT OR IGNORE INTO metadata VALUES ('schema', 1), ('revision', 0);
            CREATE TABLE IF NOT EXISTS refs (
                id TEXT PRIMARY KEY, revision INTEGER, style TEXT, source TEXT,
                glyphs TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS documents (
                sha TEXT PRIMARY KEY, revision INTEGER, source TEXT, error TEXT);
            CREATE TABLE IF NOT EXISTS profiles (
                id TEXT PRIMARY KEY, revision INTEGER, document_sha TEXT, object_id INTEGER,
                style TEXT, font_sha TEXT, entries TEXT NOT NULL, error TEXT);
            CREATE TABLE IF NOT EXISTS runs (
                output TEXT PRIMARY KEY, revision INTEGER, report TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS reference_errors (
                sha TEXT PRIMARY KEY, revision INTEGER, source TEXT, error TEXT);
        """)
        self.db.commit()
        if self.db.execute("SELECT value FROM metadata WHERE key='schema'").fetchone()[0] != 1:
            raise ValueError("Unsupported knowledge schema")

    def close(self):
        self.db.close()

    @property
    def revision(self):
        return self.db.execute("SELECT value FROM metadata WHERE key='revision'").fetchone()[0]

    def _next_revision(self):
        self.db.execute("UPDATE metadata SET value=value+1 WHERE key='revision'")
        return self.revision

    def register_references(self, catalog):
        with self.db:
            for group in catalog.fonts.values():
                for ref in group:
                    ref_id = ref.sha256 + ':' + font_name(ref.name)
                    if self.db.execute("SELECT 1 FROM refs WHERE id=?", (ref_id,)).fetchone():
                        continue
                    glyphs = {signature(shape): {
                        "values": sorted(values),
                        "origins": {str(v): sorted(ref.origins.get((shape, v), set())) for v in values}
                    } for shape, values in ref.shapes.items()}
                    revision = self._next_revision()
                    self.db.execute("INSERT INTO refs VALUES (?,?,?,?,?)", (
                        ref_id, revision, font_name(ref.name), ref.source, json.dumps(glyphs)))
            for error in catalog.errors:
                if self.db.execute('SELECT 1 FROM reference_errors WHERE sha=?', (error['sha256'],)).fetchone():
                    continue
                self.db.execute('INSERT INTO reference_errors VALUES (?,?,?,?)', (
                    error['sha256'], self._next_revision(), error['source'], error['error']))

    def reference_hashes(self):
        return {r[0] for r in self.db.execute(
            'SELECT substr(id,1,64) FROM refs UNION SELECT sha FROM reference_errors')}

    def view(self, revision=None):
        revision = self.revision if revision is None else revision
        if revision < 0 or revision > self.revision:
            raise ValueError("Knowledge revision does not exist")
        refs = [dict(r) for r in self.db.execute("SELECT * FROM refs WHERE revision<=? ORDER BY id", (revision,))]
        profiles = [dict(r) for r in self.db.execute("SELECT * FROM profiles WHERE revision<=? ORDER BY id", (revision,))]
        for r in refs:
            r['glyphs'] = json.loads(r['glyphs'])
        for p in profiles:
            p['entries'] = json.loads(p['entries'])
        return KnowledgeView(revision, refs, profiles)

    def ingest(self, path):
        path = Path(path).resolve()
        raw = path.read_bytes()
        digest = sha256(raw).hexdigest()
        if self.db.execute("SELECT 1 FROM documents WHERE sha=?", (digest,)).fetchone():
            return digest
        profiles, error = [], None
        try:
            reader = PdfReader(io.BytesIO(raw))
            if reader.is_encrypted:
                raise ValueError("Encrypted PDF")
            usage = used_codes(reader)
            try:
                inferred = json.loads((reader.metadata or {}).get('/ThaiPipelineInferred', '[]'))
            except (ValueError, TypeError):
                inferred = []
            for obj, item in font_objects(reader):
                entries, font_digest, issue = {}, None, None
                try:
                    if '/ToUnicode' not in obj:
                        raise ValueError("No ToUnicode observations")
                    mapping = read_mapping(obj['/ToUnicode'].get_object().get_data().decode('latin1'))
                    if usage.get(id(obj), set()) - mapping.keys():
                        raise ValueError("Used codes missing from ToUnicode")
                    with embedded_font(obj) as font:
                        stream = obj['/DescendantFonts'][0].get_object()['/FontDescriptor'].get_object()['/FontFile2']
                        font_digest = sha256(stream.get_object().get_data()).hexdigest()
                        for code, text in mapping.items():
                            gid = int(code, 16)
                            entries[code] = {"observed": text, "shape": signature(outline(font, gid)),
                                             "features": features(font, gid),
                                             "anchor_document": (reader.metadata or {}).get('/ThaiPipelineSourceSha256', digest),
                                             "inferred": [item['style'], code, text] in inferred}
                except Exception as exc:
                    entries = {}
                    issue = str(exc)
                profiles.append((f"{digest}:{item['subset_index']}", item['object_id'],
                                 item['style'], font_digest, entries, issue))
        except Exception as exc:
            error = str(exc)
        # One transaction: no document can be visible with half its profiles.
        with self.db:
            if self.db.execute("SELECT 1 FROM documents WHERE sha=?", (digest,)).fetchone():
                return digest
            revision = self._next_revision()
            self.db.execute("INSERT INTO documents VALUES (?,?,?,?)", (digest, revision, str(path), error))
            for profile_id, obj_id, style, font_digest, entries, issue in profiles:
                self.db.execute("INSERT INTO profiles VALUES (?,?,?,?,?,?,?,?)", (
                    profile_id, revision, digest, obj_id, style, font_digest, json.dumps(entries), issue))
        return digest

    def record_run(self, output, report):
        with self.db:
            self.db.execute("INSERT INTO runs VALUES (?,?,?)", (
                str(Path(output).resolve()), report['knowledge_revision'], json.dumps(report, ensure_ascii=False)))

    def status(self):
        view = self.view()
        confirmed = conflicts = 0
        for p in view.profiles:
            for code in p['entries']:
                state = view.label(p, code)
                confirmed += state['state'] == 'confirmed'
                conflicts += state['state'] == 'conflicted'
        return {"revision": view.revision, "documents": self.db.execute('SELECT count(*) FROM documents').fetchone()[0],
                "references": len(view.refs), "profiles": len(view.profiles),
                "invalid_reference_files": self.db.execute('SELECT count(*) FROM reference_errors').fetchone()[0],
                "reference_confirmed": confirmed, "conflicted": conflicts,
                "runs": self.db.execute('SELECT count(*) FROM runs').fetchone()[0]}


class KnowledgeView:
    def __init__(self, revision, refs, profiles):
        self.revision, self.refs, self.profiles = revision, refs, profiles

    def exact(self, style, shape):
        values, evidence = set(), []
        if shape:
            for ref in self.refs:
                g = ref['glyphs'].get(shape) if ref['style'] == style else None
                if g:
                    values.update(chr(v) for v in g['values'])
                    evidence.append({"reference_id": ref['id'], "source": ref['source'], "origins": g['origins']})
        return values, evidence

    def label(self, profile, code):
        entry = profile['entries'][code]
        values, evidence = self.exact(profile['style'], entry['shape'])
        observed = entry['observed']
        if values and observed != '\ufffd' and not any(equivalent(v, observed) for v in values):
            return {"state": "conflicted", "values": sorted(values), "evidence": evidence}
        if len(values) == 1:
            return {"state": "confirmed", "value": next(iter(values)), "evidence": evidence}
        return {"state": "observed", "value": observed, "evidence": []}

    def compatible_regular_groups(self):
        """No transitive merging: every new profile must agree with every group member."""
        groups = []
        profiles = [p for p in self.profiles if p['style'] == 'aktivgroteskthai-regular' and not p['error']]
        for profile in profiles:
            destinations = []
            for group in groups:
                if all(self._compatible(profile, other) for other in group):
                    destinations.append(group)
            # If a profile fits several groups, keep it separate rather than pick one.
            if len(destinations) == 1:
                destinations[0].append(profile)
            else:
                groups.append([profile])
        return [self._codebook(group) for group in groups]

    def _compatible(self, left, right):
        shared = left['entries'].keys() & right['entries'].keys()
        matches = 0
        for code in shared:
            a, b = left['entries'][code], right['entries'][code]
            if a['shape'] and b['shape']:
                if a['shape'] != b['shape']:
                    return False
                matches += 1
            la, lb = self.label(left, code), self.label(right, code)
            if la['state'] == 'conflicted' or lb['state'] == 'conflicted':
                return False
            if la['state'] == lb['state'] == 'confirmed' and la['value'] != lb['value']:
                return False
        return matches >= 10

    def _codebook(self, profiles):
        labels, conflicts = {}, set()
        for p in profiles:
            for code, entry in p['entries'].items():
                label = self.label(p, code)
                if label['state'] == 'conflicted':
                    conflicts.add(code)
                elif label['state'] == 'confirmed':
                    value = label['value']
                    if code in labels and labels[code]['value'] != value:
                        conflicts.add(code)
                    else:
                        item = labels.setdefault(code, {"value": value, "features": entry['features'], "evidence": []})
                        item['evidence'].append({"profile_id": p['id'], "document_sha256": p['document_sha'],
                                                 "code": code, "references": label['evidence']})
        for code in conflicts:
            labels.pop(code, None)
        return {"profiles": [p['id'] for p in profiles], "labels": labels, "conflicts": sorted(conflicts)}
