"""Inspect every PDF font subset and prepare an all-or-nothing Unicode repair."""

import io
import re
import unicodedata
from dataclasses import dataclass, field

from fontTools.ttLib import TTFont
from pypdf.generic import ContentStream, DecodedStreamObject, NameObject

from glyph import outline
from reference import font_name

BLOCK = re.compile(r"(\d+)\s+beginbfchar\b(.*?)\bendbfchar\b", re.S)
ENTRY = re.compile(r"<([0-9a-fA-F]{4})>\s*<([0-9a-fA-F]+)>")
TRANSFER_STYLES = {"aktivgroteskthai-light", "aktivgroteskthai-medium", "aktivgroteskthai-bold"}
REGULAR_STYLE = "aktivgroteskthai-regular"
MIN_TRANSFER_ANCHORS = 10

OFFSET_STYLES = {"aktivgroteskthai-semibold", "aktivgroteskthai-italic"}
POLICY_VERSION = "aktiv-evidence-v1"


def _thai(text):
    return len(text) == 1 and 0x0E00 <= ord(text) <= 0x0E7F


def _distance(a, b):
    if a is None or b is None:
        return float('inf')
    return (3 * abs(a[0] - b[0]) + 2 * abs(a[1] - b[1]) + abs(a[2] - b[2])
            + abs(a[3] - b[3]) / max(a[3], b[3], 1)
            + abs(a[4] - b[4]) / max(a[4], b[4], 1))


def _offsets(view, book, exclude_code=None, exclude_unicode=None):
    from collections import Counter
    counts, seen = Counter(), set()
    inverse = {}
    for code, label in book['labels'].items():
        if _thai(label['value']):
            inverse.setdefault(label['value'], set()).add(int(code, 16))
    for profile in view.profiles:
        if profile['style'] not in OFFSET_STYLES or profile['error']:
            continue
        for code, entry in profile['entries'].items():
            value = entry['observed']
            key = (entry.get('anchor_document', profile['document_sha']), profile['style'], code, value)
            if (key in seen or entry.get('inferred') or code == exclude_code or value == exclude_unicode
                    or not _thai(value) or not 0x390 <= int(code, 16) <= 0x3E0):
                continue
            seen.add(key)
            for source in inverse.get(value, ()):
                counts[int(code, 16) - source] += 1
    return sorted(offset for offset, count in counts.items() if count >= 5)


def _candidates(code, entry, book, offsets, visible):
    gid = int(code, 16)
    anchors = [(int(c, 16), offset) for c, e in visible.items()
               if _thai(e['observed']) and 0x390 <= int(c, 16) <= 0x3E0
               for offset in offsets
               if book['labels'].get(f"{int(c, 16)-offset:04X}", {}).get('value') == e['observed']]
    found = []
    for offset in offsets:
        source = gid - offset
        label = book['labels'].get(f'{source:04X}') if source >= 0 else None
        if label and _thai(label['value']):
            distance = _distance(entry['features'], label['features'])
            if distance == float('inf'):
                continue
            nearby = [abs(gid-c) for c, o in anchors if c != gid and o == offset]
            rank = distance - (2 / (1 + min(nearby)) if nearby else 0)
            found.append({"value": label['value'], "regular_code": f'{source:04X}',
                          "offset": offset, "distance": distance, "rank_score": rank,
                          "evidence": label['evidence']})
    return sorted(found, key=lambda x: (x['rank_score'], x['value'], x['offset']))


def _unambiguous(candidates):
    return bool(candidates) and not any(c['rank_score'] == candidates[0]['rank_score']
                                       and c['value'] != candidates[0]['value'] for c in candidates[1:])


def transfer_labels(mapping, book):
    overlap = [(code, text) for code, text in mapping.items()
               if text != '\ufffd' and len(text) == 1 and code in book['labels']]
    conflicts = [code for code, text in overlap if text != book['labels'][code]['value']]
    if conflicts or len(overlap) < 10:
        return None
    return [code for code, _ in overlap]


def approximate_labels(entries, view, book):
    """Masked checks never learn the hidden code/Unicode from another document."""
    known = {c: e for c, e in entries.items()
             if _thai(e['observed']) and 0x390 <= int(c, 16) <= 0x3E0}
    if len(known) < 5:
        return {}, {'reason': 'Offset method needs at least five readable target glyphs'}
    distances = []
    for code, entry in known.items():
        for mode in ('code', 'unicode'):
            visible = {c: e for c, e in known.items()
                       if (c != code if mode == 'code' else e['observed'] != entry['observed'])}
            offsets = _offsets(view, book, exclude_code=code if mode == 'code' else None,
                               exclude_unicode=entry['observed'] if mode == 'unicode' else None)
            candidates = _candidates(code, entry, book, offsets, visible)
            if not _unambiguous(candidates) or candidates[0]['value'] != entry['observed']:
                return {}, {'reason': f'Masked offset check failed at {code} ({mode})'}
            distances.append(candidates[0]['distance'])
    limit = max(distances)
    offsets = _offsets(view, book)
    resolved = {}
    for code, entry in entries.items():
        if entry['observed'] != '\ufffd' or not 0x390 <= int(code, 16) <= 0x3E0:
            continue
        candidates = _candidates(code, entry, book, offsets, known)
        if _unambiguous(candidates) and candidates[0]['distance'] <= limit:
            resolved[code] = {**candidates[0], 'alternatives': candidates, 'distance_limit': limit}
    return resolved, {'known_glyphs_checked': len(known), 'masked_modes': ['code', 'unicode'],
                      'distance_limit': limit, 'offsets': offsets}


@dataclass
class RepairPlan:
    fonts: list = field(default_factory=list)
    changes: list = field(default_factory=list)
    issues: list = field(default_factory=list)
    _patches: list = field(default_factory=list, repr=False)

    def apply(self):
        for obj, expected, _ in self._patches:
            if obj['/ToUnicode'].get_object().get_data() != expected:
                raise ValueError('ToUnicode changed since inspection')
        for obj, _, patched in self._patches:
            stream = DecodedStreamObject(); stream.set_data(patched)
            obj[NameObject('/ToUnicode')] = stream


def inspect(reader, view):
    from knowledge import equivalent, features, signature
    plan = RepairPlan()
    try:
        usage = used_codes(reader)
    except Exception as exc:
        plan.issues.append({'reason': f'Unsupported PDF content: {exc}'})
        return plan
    books = view.compatible_regular_groups()
    for obj, item in font_objects(reader):
        item.update(unknown_codes=[], unresolved_codes=[], status='readable')
        plan.fonts.append(item)
        try:
            if '/ToUnicode' not in obj:
                if obj.get('/Subtype') in {'/TrueType', '/Type1'} and obj.get('/Encoding') in {
                        '/WinAnsiEncoding', '/MacRomanEncoding', '/StandardEncoding'}:
                    continue
                raise ValueError('Missing ToUnicode and no supported named encoding')
            original = obj['/ToUnicode'].get_object().get_data()
            raw = original.decode('latin1'); mapping = read_mapping(raw)
            missing = usage.get(id(obj), set()) - mapping.keys()
            if missing:
                raise ValueError(f'Text codes missing from ToUnicode: {sorted(missing)}')
            unknown = [c for c, t in mapping.items() if t == '\ufffd']
            item['unknown_codes'] = unknown
            if not unknown and (obj.get('/Subtype') != '/Type0' or
                                not any(r['style'] == item['style'] for r in view.refs)):
                continue
            with embedded_font(obj) as font:
                entries = {code: {'observed': text, 'shape': signature(outline(font, int(code, 16))),
                                  'features': features(font, int(code, 16))} for code, text in mapping.items()}
            for code, entry in entries.items():
                values, _ = view.exact(item['style'], entry['shape'])
                if entry['observed'] != '\ufffd' and values and not any(equivalent(v, entry['observed']) for v in values):
                    raise ValueError(f'Reference conflicts with known Unicode at {code}')
            proposals = {code: [] for code in unknown}
            blocked = set()
            for code in unknown:
                values, evidence = view.exact(item['style'], entries[code]['shape'])
                if len(values) == 1:
                    proposals[code].append({'value': next(iter(values)), 'method': 'exact normalized outline',
                                            'evidence': evidence})
                elif values:
                    blocked.add(code)
            if item['style'] in TRANSFER_STYLES:
                eligible = [(book, transfer_labels(mapping, book)) for book in books]
                eligible = [(book, anchors) for book, anchors in eligible if anchors is not None]
                if not eligible:
                    item['transfer_diagnostic'] = 'No Regular profile with ten matching anchors and zero conflicts'
                for book, anchors in eligible:
                    blocked.update(book['conflicts'])
                    for code in unknown:
                        label = book['labels'].get(code)
                        if not proposals[code] and label:
                            proposals[code].append({'value': label['value'], 'method': 'verified Regular transfer',
                                                    'matching_known_codes': len(anchors), 'anchor_codes': anchors,
                                                    'evidence': label['evidence']})
                        elif label and proposals[code] and proposals[code][0]['method'] == 'verified Regular transfer':
                            proposals[code].append({'value': label['value'], 'method': 'verified Regular transfer',
                                                    'matching_known_codes': len(anchors), 'anchor_codes': anchors,
                                                    'evidence': label['evidence']})
            elif item['style'] in OFFSET_STYLES and any(not proposals[c] for c in unknown):
                item['offset_checks'] = []
                for book in books:
                    labels, diagnostic = approximate_labels(entries, view, book)
                    item['offset_checks'].append(diagnostic)
                    for code, label in labels.items():
                        if not proposals[code] or proposals[code][0]['method'] == 'approximate offset':
                            proposals[code].append({**label, 'method': 'approximate offset',
                                                    'approximate': True, 'known_glyphs_checked': diagnostic['known_glyphs_checked']})
            selected, changes = {}, []
            for code in unknown:
                candidates = proposals[code]
                values = {c['value'] for c in candidates}
                if code in blocked or len(values) != 1:
                    item['unresolved_codes'].append(code)
                    continue
                proposal = candidates[0]
                selected[code] = proposal['value']
                changes.append({**{k: item[k] for k in ('object_id', 'style', 'first_page', 'subset_index')},
                                'code': code, 'unicode': f"U+{ord(proposal['value']):04X}",
                                **proposal})
            if selected:
                def patch_block(block):
                    def replace(entry):
                        code = entry[1].upper()
                        return (f'<{entry[1]}> <{selected[code].encode("utf-16-be").hex().upper()}>'
                                if code in selected else entry[0])
                    return block[0].replace(block[2], ENTRY.sub(replace, block[2]), 1)
                patched = BLOCK.sub(patch_block, re.sub(r'%[^\r\n]*', '', raw)).encode('latin1')
                if read_mapping(patched.decode('latin1')) != {**mapping, **selected}:
                    raise ValueError('Patched mapping verification failed')
                plan._patches.append((obj, original, patched)); plan.changes.extend(changes)
            item['status'] = 'partial' if item['unresolved_codes'] else ('repairable' if selected else 'readable')
            if item['unresolved_codes']:
                plan.issues.append({**{k: item[k] for k in ('object_id', 'style', 'first_page')},
                                    'codes': item['unresolved_codes'], 'reason': 'Insufficient or conflicting evidence'})
        except Exception as exc:
            item['status'] = 'unsupported'
            plan.issues.append({**{k: item[k] for k in ('object_id', 'style', 'first_page')}, 'reason': str(exc)})
    return plan


def font_objects(reader):
    """Yield each actual font object, including fonts inside nested Form XObjects."""
    seen_fonts, seen_forms = set(), set()

    def walk(resources, page):
        if not resources:
            return
        resources = resources.get_object()
        font_resources = resources.get("/Font")
        for label, ref in font_resources.get_object().items() if font_resources else ():
            obj = ref.get_object()
            key = (ref.idnum, ref.generation) if hasattr(ref, "idnum") else id(obj)
            if key not in seen_fonts:
                seen_fonts.add(key)
                yield obj, {"object_id": getattr(ref, "idnum", None),
                            "first_page": page, "resource": str(label),
                            "base_font": str(obj.get("/BaseFont", "")),
                            "style": font_name(obj.get("/BaseFont", ""))}
        xobjects = resources.get("/XObject")
        if xobjects:
            for ref in xobjects.get_object().values():
                obj = ref.get_object()
                key = (ref.idnum, ref.generation) if hasattr(ref, "idnum") else id(obj)
                if obj.get("/Subtype") == "/Form" and key not in seen_forms:
                    seen_forms.add(key)
                    yield from walk(obj.get("/Resources") or resources, page)

    subset_index = 0
    for page, obj in enumerate(reader.pages, 1):
        for font, metadata in walk(obj.get("/Resources"), page):
            metadata['subset_index'] = subset_index
            subset_index += 1
            yield font, metadata


def used_codes(reader):
    """Find actual two-byte Type0 text codes, including inherited font state in forms."""
    used = {}

    def walk(content, resources, font=None, ancestors=()):
        if content is None or resources is None:
            return
        resources = resources.get_object()
        font_refs = resources.get("/Font")
        font_refs = font_refs.get_object() if font_refs else {}
        forms = resources.get("/XObject")
        forms = forms.get_object() if forms else {}
        saved = []
        for operands, operator in ContentStream(content, reader).operations:
            if operator == b"q":
                saved.append(font)
            elif operator == b"Q":
                font = saved.pop() if saved else font
            elif operator == b"Tf":
                ref = font_refs.get(operands[0])
                if ref is None:
                    raise ValueError(f"Missing text font resource: {operands[0]}")
                obj = ref.get_object()
                font = obj if obj.get("/Subtype") == "/Type0" else None
            elif operator == b"Do":
                ref = forms.get(operands[0])
                if ref is None:
                    raise ValueError(f"Missing XObject resource: {operands[0]}")
                obj = ref.get_object()
                if obj.get("/Subtype") == "/Form":
                    if id(obj) in ancestors:
                        raise ValueError("Recursive Form XObject")
                    walk(obj, obj.get("/Resources") or resources, font, ancestors + (id(obj),))
            elif operator in (b"Tj", b"TJ", b"'", b'"') and font is not None:
                value = operands[-1]
                for segment in value if isinstance(value, list) else [value]:
                    if isinstance(segment, (int, float)):
                        continue
                    raw = segment if isinstance(segment, bytes) else segment.original_bytes
                    if len(raw) % 2:
                        raise ValueError("Unsupported Type0 text code width")
                    used.setdefault(id(font), set()).update(
                        raw[i:i + 2].hex().upper() for i in range(0, len(raw), 2))

    for page in reader.pages:
        walk(page.get_contents(), page.get("/Resources"))
    return used


def read_mapping(raw):
    """Supported subset: two-byte bfchar entries with valid UTF-16BE labels."""
    raw = re.sub(r"%[^\r\n]*", "", raw)
    if re.search(r"\b(?:beginbfrange|usecmap)\b", raw):
        raise ValueError("Unsupported ToUnicode: bfrange or usecmap")
    matches = list(BLOCK.finditer(raw))
    if not matches or len(matches) != len(re.findall(r"\bbeginbfchar\b", raw)):
        raise ValueError("Missing or malformed bfchar block")
    mapping = {}
    for block in matches:
        entries = list(ENTRY.finditer(block[2]))
        if len(entries) != int(block[1]) or ENTRY.sub("", block[2]).strip():
            raise ValueError("Malformed bfchar entries or unsupported source-code width")
        for entry in entries:
            code, value = entry[1].upper(), entry[2].upper()
            if code in mapping:
                raise ValueError(f"Duplicate ToUnicode code: {code}")
            try:
                text = bytes.fromhex(value).decode("utf-16-be")
            except (ValueError, UnicodeError) as exc:
                raise ValueError(f"Invalid Unicode label: {code}") from exc
            if not text:
                raise ValueError(f"Empty Unicode label: {code}")
            if "\ufffd" in text and text != "\ufffd":
                raise ValueError(f"Unsupported partial replacement label: {code}")
            mapping[code] = text
    return mapping


def embedded_font(obj):
    if obj.get("/Subtype") != "/Type0" or obj.get("/Encoding") not in {"/Identity-H", "/Identity-V"}:
        raise ValueError("Repair requires a Type0 font with Identity encoding")
    descendants = obj.get("/DescendantFonts")
    descendants = descendants.get_object() if descendants else None
    if not descendants or len(descendants) != 1:
        raise ValueError("Unsupported descendant fonts")
    descendant = descendants[0].get_object()
    if descendant.get("/Subtype") != "/CIDFontType2" or str(descendant.get("/CIDToGIDMap", "/Identity")) != "/Identity":
        raise ValueError("Repair requires CIDFontType2 with Identity CID-to-GID")
    descriptor = descendant.get("/FontDescriptor")
    if descriptor:
        descriptor = descriptor.get_object()
        if "/FontFile2" in descriptor:
            return TTFont(io.BytesIO(descriptor["/FontFile2"].get_object().get_data()))
    raise ValueError("Missing supported embedded TrueType font")
