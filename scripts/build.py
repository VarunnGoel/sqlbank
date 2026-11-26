from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / 'web'
DIST = ROOT / 'dist'
DIST.mkdir(parents=True, exist_ok=True)

html = (WEB / 'index.html').read_text(encoding='utf-8')
css = (WEB / 'style.css').read_text(encoding='utf-8')
js = (WEB / 'app.js').read_text(encoding='utf-8')

for name, text in [('index.html', html), ('style.css', css), ('app.js', js)]:
    if not text.strip():
        raise SystemExit(f'{name} is empty')

required = ['id="browserPage"', 'id="learnPage"', 'id="progressPage"', 'id="workspacePage"',
            'id="problemPane"', 'id="editorPane"', 'id="schemaPane"', 'id="resultsPane"']
missing = [x for x in required if x not in html]
if missing:
    raise SystemExit(f'missing required UI roots: {missing}')

if 'expected_output' in js or 'historical_result_hash' in js:
    raise SystemExit('frontend contains forbidden answer-key fields')

for filename in ('index.html', 'style.css', 'app.js'):
    (DIST / filename).write_bytes((WEB / filename).read_bytes())

manifest = f'''SQLBank static build\nscreens: problems explorer, LearnSQL, progress dashboard, 3-pane SQL workspace\nassets: {sum(p.stat().st_size for p in DIST.iterdir())} bytes\nsource: web/\n'''
(DIST / 'BUILD_MANIFEST.txt').write_text(manifest, encoding='utf-8')
print('production static build: PASS')
print('dist:', DIST)
print('assets:', ', '.join(p.name for p in DIST.iterdir()))
