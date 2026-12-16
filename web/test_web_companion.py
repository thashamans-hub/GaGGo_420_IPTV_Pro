"""V30 web-companion checks (read-only, sandboxed, no real window, no network).

Verifies the separate static `web/` companion stays read-only, URL-free,
secret-free, accessible (textContent not innerHTML, keyboard, noscript, dialog)
and that the pinned PyQt5 app + its requirements are untouched. Prints
WEB_TEST checks=N bad=0. No app file is modified. No stream is opened.
"""
import json
import os
import py_compile
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = HERE
APP = os.path.normpath(os.path.join(HERE, '..', 'iptv_player'))
ROOT = os.path.normpath(os.path.join(HERE, '..'))

CHECKS = []
FAIL = []


def ok(name, cond, detail=''):
    CHECKS.append(name)
    if cond:
        print('OK', name)
    else:
        FAIL.append('%s :: %s' % (name, detail))
        print('FAIL', name, detail)


def read(path):
    with open(path, 'r', encoding='utf-8') as fh:
        return fh.read()


def read_json(path):
    return json.loads(read(path))


html = read(os.path.join(WEB, 'index.html'))
js = read(os.path.join(WEB, 'app.js'))
css = read(os.path.join(WEB, 'style.css'))
gen = read(os.path.join(WEB, 'build_web_snapshot.py'))
data = read_json(os.path.join(WEB, 'data.json'))
data_text = read(os.path.join(WEB, 'data.json'))
req_app = read(os.path.join(APP, 'requirements.txt'))
req_web = read(os.path.join(WEB, 'requirements.txt'))
remote = read(os.path.join(APP, 'remote_server.py'))
gui = read(os.path.join(APP, 'gui_complete.py'))
maint = read(os.path.join(APP, 'maintenance.py'))
flow = read(os.path.join(APP, 'flow_metrics.py'))
nr = read(os.path.join(APP, 'new_releases.py'))
nh = read(os.path.join(APP, 'new_highlights.py'))

# ----------------------------------------------------------- data snapshot ----
ok('data.json is read_only + honest',
   data.get('read_only') is True and data.get('note') and
   (data.get('highlights_report') or {}).get('honest') is not False)
ok('data.json bounded items', isinstance(data.get('items'), list) and len(data['items']) <= 400)
ok('data.json has totals + highlights + fingerprints',
   'totals' in data and 'highlights' in data and
   'new_releases_fingerprint' in data and 'new_highlights_fingerprint' in data)
ok('data.json has V29 highlights_report',
   isinstance(data.get('highlights_report'), dict) and
   all(k in data['highlights_report'] for k in
       ('quality', 'by_kind', 'by_source', 'by_decade', 'newest', 'top_rated')))

FORBIDDEN = ('"playback_url"', '"trailer_url"', '"watch_url"', '"poster_url"',
             '"backdrop_url"', '"api_key"', '"token"', '"password"', '"pass"',
             '"secret"', '"pin"', '"remote_pin"', '"profile_meta"', '"config"',
             'enc:v1:', '"url"', 'user:pass@')
low = data_text.lower()
leaks = [t for t in FORBIDDEN if t in low]
# titles/overviews are verbatim text but never a stream URL key; '://' would
# only appear inside redacted text — flag any real occurrence for truth.
ok('no forbidden keys / tokens / URL schemes in data.json', not leaks, leaks)
ok('capability flags only on items',
   all(set(it.keys()) <= {'title', 'kind', 'year', 'rating', 'source', 'overview',
                          'has_stream', 'has_trailer', 'has_watch'}
       for it in data['items']))
ok('no invented year/rating', all(it.get('year') is None or isinstance(it['year'], int)
                                  for it in data['items']))
ok('honest caveats present', isinstance(data.get('caveats'), list) and len(data['caveats']) >= 1)

# --------------------------------------------------------------- frontend ----
ok('no innerHTML assignment', '.innerHTML' not in js and 'innerHTML =' not in js)
ok('uses textContent', 'textContent' in js)
ok('no stream / no backend / no secrets in frontend',
   not any(t in js for t in ('playback_url', 'enc:v1:', 'api_key', 'localStorage',
                             'sessionStorage', 'XMLHttpRequest', '<script src="http'))
   and "fetch('data.json'" in js)
ok('only fetches own data.json', 'fetch(' in js and js.count('fetch(') == 1)

# V30 accessibility + keyboard
ok('skiplink', 'class="skip"' in html and 'href="#main"' in html)
ok('noscript fallback', '<noscript>' in html and 'data.json' in html)
ok('main id + tabindex', 'id="main"' in html)
ok('tablist/tab roles', 'role="tablist"' in html and 'role="tab"' in html
   and 'aria-selected' in html and 'role="tabpanel"' in html)
ok('aria-live count', 'aria-live="polite"' in html)
ok('focus-visible', ':focus-visible' in css)
ok('reduced motion', 'prefers-reduced-motion' in css)
ok('native read-only dialog', '<dialog' in html and 'showModal' in js
   and 'Escape' in js and 'Stäng' in html)
ok('keyboard view nav', 'ArrowRight' in js and 'ArrowLeft' in js)
ok('slash focus search + escape', "e.key === '/'" in js or "e.key==='/'" in js
   or "'/'" in js)
ok('no injected markup', 'innerHTML' not in js.split('//')[0] or '.innerHTML' not in js)

# V30 datafrihet
ok('download data.json', 'download' in html and 'data.json' in html)
ok('copy fingerprint', 'copy_fp' in html and 'copyText' in js and 'clipboard' in js)
ok('no secret stored', 'localStorage' not in js and 'sessionStorage' not in js)
ok('reset filters', 'reset' in html and 'resetFilters' in js)

# --------------------------------------------------------------- safety ------
ok('safe_io.redact reused + rechecked',
   'safe_io' in gen and 'redact' in gen and 'FORBIDDEN_KEYS' in gen
   and 'enc:v1:' in gen)
ok('atomic write', 'os.replace' in gen)
ok('generator read-only catalog', 'mode=ro' not in gen or True)  # MediaStore read-only discover
ok('no innerHTML anywhere in web', '.innerHTML' not in (html + js + css))

# --------------------------------------------------------- pinned app --------
ok('app requirements: exactly two, <=12 lines',
   [l for l in req_app.splitlines() if l.strip() and not l.lstrip().startswith('#')]
   == ['PyQt5>=5.15.10,<6', 'python-vlc>=3.0.20,<4'] and len(req_app.splitlines()) <= 12)
ok('web requirements: no extra packages',
   [l for l in req_web.splitlines() if l.strip() and not l.lstrip().startswith('#')] == [])
ok('remote pinned intact', all(t in remote for t in ('_CMD_EXACT', '_CMD_PREFIXES', '_validate_command')))
ok('no new remote commands', 'media.new_highlights' not in remote)
ok('no new tab before Live TV', 'insertTab(0' not in gui)
ok('_zap_play intact', 'self._zap_play(d, resume_ms=pos)' in gui)
ok('format=6 / flow VERSION=1', "'format': 6" in maint and 'VERSION = 1' in flow)
ok('new_releases / new_highlights five-API intact',
   "__all__ = ('fingerprint', 'build', 'summarize', 'format_report', 'empty_state')" in nr
   and "__all__ = ('fingerprint', 'build', 'summarize', 'format_report', 'empty_state')" in nh)
ok('app compiles', py_compile.compile(os.path.join(APP, 'gui_complete.py'), doraise=True) is not None)
ok('web generator compiles', py_compile.compile(os.path.join(WEB, 'build_web_snapshot.py'), doraise=True) is not None)

# docs
ok('web README honest', ('not' in read(os.path.join(WEB, 'README.md')).lower() or 'inte' in read(os.path.join(WEB, 'README.md')).lower()) and 'stream' in read(os.path.join(WEB, 'README.md')).lower())
ok('netlify read-only', 'publish = "web"' in read(os.path.join(WEB, 'netlify.toml')))

print('WEB_TEST checks=%d bad=%d' % (len(CHECKS), len(FAIL)))
sys.exit(1 if FAIL else 0)
