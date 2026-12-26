"""Conservative, versioned cleanup; preserve source wording and Markdown structure."""
import argparse
import hashlib
import json
import re
from pathlib import Path

VERSION = 'whitespace-image-placeholder-v1'

def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()

def clean(text):
    normalized = text.replace('\r\n', '\n').replace('\r', '\n')
    count = normalized.count('<!-- image -->')
    normalized = normalized.replace('<!-- image -->', '')
    lines = [line if line.strip() else '' for line in normalized.split('\n')]
    cleaned = re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip('\n') + '\n'
    if not re.sub(r'<!--.*?-->', '', cleaned, flags=re.S).strip():
        raise ValueError('No readable text after cleanup')
    return cleaned, {'cleaner_version': VERSION, 'raw_sha256': digest(text),
                     'clean_sha256': digest(cleaned), 'removed_image_placeholders': count}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--source-report', type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose a fresh output directory')
    raw = args.source.read_bytes().decode('utf-8')
    cleaned, report = clean(raw)
    report['source_markdown'] = str(args.source.resolve())
    if args.source_report:
        original = json.loads(args.source_report.read_text())
        report.update(extraction_status=original.get('status', 'unknown'),
                      extraction_issues=original.get('issues', []),
                      source_report=str(args.source_report.resolve()))
    else:
        report.update(extraction_status='unknown', extraction_issues=[])
    args.output.mkdir(parents=True)
    (args.output/'document.raw.md').write_bytes(raw.encode('utf-8'))
    (args.output/'document.md').write_text(cleaned, encoding='utf-8')
    (args.output/'clean-report.json').write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report))

if __name__ == '__main__':
    main()
