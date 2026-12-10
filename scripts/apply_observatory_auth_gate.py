"""Add the optional interface gate only to the curated Pages output.
No source, Firebase rules or canonical data are modified.
"""
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'scripts' / 'auth_gate'

def apply_gate(out: Path):
    template = (ASSETS / 'landing.html').read_text(encoding='utf-8')
    for rel in ('index.html', 'publications.html', 'research/index.html', 'reportage/index.html'):
        p = out / rel
        if not p.is_file():
            raise RuntimeError('Missing Observatory page: ' + rel)
        payload = p.with_name(p.name + '.txt')
        if payload.exists():
            raise RuntimeError('Unexpected payload collision: ' + rel)
        shutil.copyfile(p, payload)
        prefix = '../' if '/' in rel else ''
        p.write_text(template.replace('__PREFIX__', prefix).replace('__PAYLOAD__', payload.name), encoding='utf-8')
    for folder, name in [('js', 'observatory-auth-gate.js'), ('css', 'observatory-auth-gate.css')]:
        dest = out / 'assets' / folder / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ASSETS / name, dest)
    # The public demo is no longer an alternate entry point.
    (out / 'restricted/index.html').write_text('<!doctype html><html><head><meta charset="utf-8"><meta name="robots" content="noindex,nofollow"></head><body><a href="secure.html">Open secure area</a><script>location.replace("secure.html"+location.search+location.hash)</script></body></html>', encoding='utf-8')
    print('PASS Observatory interface gate applied to four canonical pages.')
