"""Collect all fixtures first, then recover them against a fresh central library."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parent


def main():
    manifest = json.loads((ROOT / 'manifest.json').read_text())
    for item in manifest['files']:
        if sha256((ROOT / item['path']).read_bytes()).hexdigest() != item['sha256']:
            raise ValueError(f"Fixture changed: {item['path']}")
    dest = ROOT / 'results' / datetime.now(ZoneInfo('Asia/Bangkok')).strftime('%Y%m%d-%H%M%S-%f')
    command = [sys.executable, str(PROJECT / 'pipeline.py'), str(ROOT / 'pdfs'),
               '--references', str(ROOT / 'fonts'), '--knowledge', str(dest / 'knowledge.sqlite'),
               '--output', str(dest / 'output')]
    result = subprocess.run(command)
    if result.returncode not in (0, 3):
        return result.returncode
    expected = {'controlled-broken': ('accepted', 1), 'controlled-readable': ('accepted', 0),
                'handheld-vacuum-cleaner': ('accepted', 23), 'smart-camera-4-pro-ai': ('accepted', 20),
                'smart-camera-5-pro-ai-dual-lens': ('partial', 32),
                'smart-multi-function-cooker': ('accepted', 41), 'smart-weight-scale': ('accepted', 19)}
    checks = []
    for report_path in sorted((dest / 'output').glob('*/report.json')):
        report = json.loads(report_path.read_text())
        name = Path(report['source']).stem
        status, repairs = expected[name]
        tests = {'status': report['status'] == status, 'mapping_changes': report['repaired_entries'] == repairs,
                 'source_preserved': sha256(Path(report['source']).read_bytes()).hexdigest() == report['source_sha256'],
                 'complete_outputs': {p.name for p in report_path.parent.iterdir()} == {'repaired.pdf', 'document.md', 'report.json'}}
        text = (report_path.parent / 'document.md').read_text()
        if name.startswith('controlled-'):
            tests['known_thai_text'] = all(line in text for line in ['ภาษาไทย การทดลอง กา กา', 'การแปลงภาษาไทย การทดลอง'])
        if status == 'accepted':
            tests['no_replacement_characters'] = '\ufffd' not in text
        if name == 'smart-multi-function-cooker':
            tests['approximate_repairs'] = sum(c.get('approximate', False) for c in report['mapping_changes']) == 11
        if name == 'smart-camera-5-pro-ai-dual-lens':
            tests['unsupported_font_reported'] = any(i.get('style') == 'kozgopr6n-regular' for i in report['issues'])
            tests['approximate_repairs'] = sum(c.get('approximate', False) for c in report['mapping_changes']) == 3
        passed = all(tests.values())
        checks.append({'case': name, 'passed': passed, 'checks': tests})
        print(f"{'PASS' if passed else 'FAIL'}: {name}")
    passed = len(checks) == len(expected) and all(c['passed'] for c in checks)
    (dest / 'checks.json').write_text(json.dumps({'passed': passed, 'cases': checks}, ensure_ascii=False, indent=2) + '\n')
    print(f'Results: {dest}')
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
