"""Explicit, reviewed panel regions; never infer a universal leaflet order."""
import math
import re
from docling_core.types.doc import ContentLayer


def _compact(text):
    return re.sub(r'\s+', '', text.replace('\\', ''))


def body_texts(document):
    return [t for t in document.texts
            if t.content_layer == ContentLayer.BODY and t.text.strip()]


def coverage(document, markdown):
    rendered = _compact(markdown)
    texts = body_texts(document)
    return {'text_items': len(texts),
            'missing_text_items': [t.self_ref for t in texts if _compact(t.text) not in rendered]}


def export_panels(document, layout):
    if layout.get('coordinate_origin') != 'TOPLEFT':
        raise ValueError('Panel layout must use TOPLEFT coordinates')
    sizes = layout.get('page_sizes', {})
    actual_sizes = {str(n): [p.size.width, p.size.height] for n, p in document.pages.items()}
    if sizes != actual_sizes:
        raise ValueError('Panel layout page sizes do not match this document')
    panels = layout.get('panels', [])
    if not panels or len({p['id'] for p in panels}) != len(panels):
        raise ValueError('Panel layout requires unique panel IDs in reading order')
    for i, panel in enumerate(panels):
        box = panel['bbox']
        size = sizes.get(str(panel['page_no']))
        if (size is None or len(box) != 4 or not all(math.isfinite(v) for v in box)
                or not 0 <= box[0] < box[2] <= size[0]
                or not 0 <= box[1] < box[3] <= size[1]):
            raise ValueError('Invalid panel bounding box')
        for previous in panels[:i]:
            a = previous['bbox']
            if (previous['page_no'] == panel['page_no'] and
                    min(a[2], box[2]) > max(a[0], box[0]) and
                    min(a[3], box[3]) > max(a[1], box[1])):
                raise ValueError('Panel bounding boxes overlap')
    if document.tables or document.key_value_items:
        raise ValueError('Panel text export does not support tables or key-value items')
    groups = [[] for _ in panels]
    for text in body_texts(document):
        if len(text.prov) != 1:
            raise ValueError(f'Text needs exactly one provenance: {text.self_ref}')
        prov = text.prov[0]
        box = prov.bbox.to_top_left_origin(document.pages[prov.page_no].size.height)
        # Match the entire box, not just its center; crossing a panel is ambiguous.
        matches = [i for i, p in enumerate(panels)
                   if p['page_no'] == prov.page_no
                   and p['bbox'][0] <= box.l and p['bbox'][2] >= box.r
                   and p['bbox'][1] <= box.t and p['bbox'][3] >= box.b]
        if len(matches) != 1:
            raise ValueError(f'Text outside or crossing panel regions: {text.self_ref}')
        groups[matches[0]].append((box, text))
    if any(not g for g in groups):
        raise ValueError('Panel has no extracted body text; review its region and extraction')
    parts = []
    assignments = []
    for panel, group in zip(panels, groups):
        # Group boxes on the same top baseline (within one PDF point), then left-to-right.
        rows = []
        for box, text in sorted(group, key=lambda pair: (pair[0].t, pair[0].l)):
            if not rows or abs(box.t - rows[-1][0][0].t) > 1:
                rows.append([])
            rows[-1].append((box, text))
        ordered = [pair for row in rows for pair in sorted(row, key=lambda pair: pair[0].l)]
        parts.append('## Panel ' + panel['id'] + '\n\n' + '\n'.join(
            ' '.join(text.text for _, text in sorted(row, key=lambda pair: pair[0].l))
            for row in rows))
        assignments.append({'panel_id': panel['id'], 'page_no': panel['page_no'],
                            'text_refs': [text.self_ref for _, text in ordered]})
    markdown = '\n\n'.join(parts) + '\n'
    quality = coverage(document, markdown)
    quality.update(mode='explicit_panels', reading_order='explicit_panel_order',
                   assigned_text_items=sum(len(g) for g in groups), panels=assignments,
                   review_issues=layout.get('review_issues', []),
                   scope='Extracted body text only; text inside screenshots is not verified')
    return markdown, quality


def export_document(document, panel_layout=None):
    if panel_layout is not None:
        return export_panels(document, panel_layout)
    markdown = document.export_to_markdown(traverse_pictures=True)
    quality = coverage(document, markdown)
    picture_text = any(p.children for p in document.pictures)
    quality.update(mode='docling', reading_order='unverified' if picture_text else 'docling',
                   picture_children_present=picture_text)
    if not _compact(re.sub(r'<!--.*?-->', '', markdown, flags=re.S)):
        raise ValueError('Markdown has no readable content')
    return markdown, quality
