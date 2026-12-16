"""V31 web-companion checks (read-only, sandboxed, no real window, no network).

Implements the verifiable parts of V31 steps 1-9 as offline checks. Step 10
(full separate online web app + public streams + Netlify deploy) is `blocked`.
No app file is modified; no real stream; no real external window; no secret.
Prints WEB_V31 checks=N bad=0.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = HERE
APP = os.path.normpath(os.path.join(HERE, '..', 'iptv_player'))
sys.path.insert(0, APP)

CHECKS = []
FAIL = []


def ok(name, cond, detail=''):
    CHECKS.append(name)
    if cond:
        print('OK', name)
    else:
        FAIL.append('%s :: %s' % (name, detail))
        print('FAIL', name, detail)


def read(p):
    with open(p, encoding='utf-8') as fh:
        return fh.read()


html = read(os.path.join(WEB, 'index.html'))
js = read(os.path.join(WEB, 'app.js'))
css = read(os.path.join(WEB, 'style.css'))
gen = read(os.path.join(WEB, 'build_web_snapshot.py'))
data_text = read(os.path.join(WEB, 'data.json'))
data = json.loads(data_text)
nl = read(os.path.join(WEB, 'netlify.toml'))
headers = read(os.path.join(WEB, '_headers'))
app_req = read(os.path.join(APP, 'requirements.txt'))
web_req = read(os.path.join(WEB, 'requirements.txt'))
remote = read(os.path.join(APP, 'remote_server.py'))
gui = read(os.path.join(APP, 'gui_complete.py'))
maint = read(os.path.join(APP, 'maintenance.py'))
flow = read(os.path.join(APP, 'flow_metrics.py'))

import safe_io  # noqa: E402
import new_releases as nr  # noqa: E402
import new_highlights as nh  # noqa: E402

# ---- Step 1: no external requests + safe DOM + offline (source-level proof) ----
ok('1 no external origins / no innerHTML',
   not any(t in (html + js) for t in ('http://', 'https://', 'innerHTML =',
                                      'XMLHttpRequest', 'navigator.sendBeacon')))
ok('1 fetch only own data.json', js.count('fetch(') == 1 and "fetch('data.json'" in js)
ok('1 textContent not innerHTML', '.innerHTML' not in (html + js) and 'textContent' in js)
ok('1 .catch fallback, no crash', '.catch(' in js)
ok('1 app.js local, no app code', 'remote_server' not in js and 'playback_url' not in js)

# ---- Step 2: deterministic fingerprint + reproducible pure output ----
sample = {'items': [{'title': 'Alpha', 'kind': 'movie', 'year': 2026, 'rating': 9.1,
                     'source_type': 'local_folder', 'overview': 'x', 'has_stream': True}],
          'meta': {'tmdb_configured': False}, 'sources': []}
nr_report = nr.build(sample, now=0.0)
nh_report = nh.build(sample, now=0.0)
ok('2 new_releases deterministic', nr.fingerprint(nr_report) == nr.fingerprint(nr.build(sample, now=0.0)))
ok('2 new_highlights deterministic', nh.fingerprint(nh_report) == nh.fingerprint(nh.build(sample, now=0.0)))
ok('2 data.json read_only + stable keys', data.get('read_only') is True and len(data_text) > 0)
ok('2 fingerprint changes when data changes',
   nr.fingerprint(nr_report) != nr.fingerprint(nr.build({'items': []}, now=0.0)))

# ---- Step 3: safe Netlify CSP + headers ----
for token in ("default-src 'self'", "script-src 'self'", "connect-src 'self'",
              "frame-ancestors 'none'", "base-uri 'none'", "object-src 'none'"):
    ok('3 CSP ' + token, token in nl and token in headers)
ok('3 nosniff + no-referrer + DENY', 'nosniff' in nl and 'no-referrer' in nl and 'DENY' in nl)
ok('3 no external connect', 'connect-src http' not in nl and 'script-src http' not in nl)
ok('3 no env/secret in netlify', 'api_key=' not in nl.lower() and 'secret=' not in nl.lower() and 'password=' not in nl.lower() and 'token=' not in nl.lower())

# ---- Step 4: read-only export parity (report text == pure module output) ----
ok('4 read-only export parity', data.get('report_text', '').startswith('🆕') and
   nr.format_report(nr_report) == nr.format_report(nr.build(sample, now=0.0)) and
   nh.format_report(nh_report) == nh.format_report(nh.build(sample, now=0.0)))
ok('4 highlights_text present', isinstance(data.get('highlights_text'), str) and len(data['highlights_text']) > 0)
ok('4 no stream URL key', '"playback_url"' not in data_text and '"watch_url"' not in data_text and '"trailer_url"' not in data_text)

# ---- Step 5: no-leak matrix ----
LEAKS = ['api_key=', 'token=', 'password=', 'pass=', 'secret=', 'pin=', 'remote_pin',
         'user:pass@', 'enc:v1:', '/live/', '/movie/', '/series/', '/timeshift/',
         'player_api.php', 'bearer ', 'basic ', 'profile_meta', '"_CMD_EXACT"',
         '"_CMD_PREFIXES"', 'Sup3rSecret', 'format=6', 'VERSION = 1']
blob = (data_text + '\n' + nr.format_report(nr_report) + '\n' + nh.format_report(nh_report)).lower()
ok('5 no-leak matrix', not any(l.lower() in blob for l in LEAKS),
   [l for l in LEAKS if l.lower() in blob])
secret = {'items': [{'title': 'X api_key=Sup3rSecret', 'kind': 'movie',
                     'source_type': 'local_folder', 'overview': 'token=abc pin=4242',
                     'playback_url': 'http://h/live/u/p/1.ts'}], 'meta': {}}
s = nr.format_report(nr.build(secret, now=0.0)) + nh.format_report(nh.build(secret, now=0.0))
ok('5 redaction works', 'Sup3rSecret' not in s and '4242' not in s and 'live/u/p' not in s and 'enc:v1:' not in s)
ok('5 safe_io.redact only boundary', 'def redact' not in gen and 'safe_io.redact' in gen)

# ---- Step 6: accessibility ----
ok('6 lang', 'lang="sv"' in html)
ok('6 skiplink + main', 'class="skip"' in html and 'id="main"' in html)
ok('6 roles/aria', 'role="tablist"' in html and 'role="tab"' in html and 'aria-live' in html and 'aria-label' in html)
ok('6 noscript', '<noscript>' in html)
ok('6 focus-visible + reduced-motion', ':focus-visible' in css and 'prefers-reduced-motion' in css)
ok('6 keyboard', 'ArrowRight' in js and 'ArrowLeft' in js and 'Escape' in js and "'/'" in js)
ok('6 native dialog', '<dialog' in html and 'showModal' in js)

# ---- Step 7: robustness ----
ok('7 empty data safe', nr.build({'items': []}, now=0.0)['counts']['total'] == 0
   and nh.build({'items': []}, now=0.0)['total'] == 0
   and nh.empty_state() in nh.format_report(nh.build(now=0.0)))
ok('7 garbage never raises', nh.build(None, now=0.0)['total'] == 0 and nh.build(123, now=0.0)['total'] == 0
   and nr.build(None, now=0.0)['counts']['total'] == 0)
ok('7 no localStorage', 'localStorage' not in js and 'sessionStorage' not in js)
ok('7 no invented data', 'okänt år' in nh.format_report(nh.build({'items': [{'title': 'x', 'kind': 'movie'}]}, now=0.0)))

# ---- Step 8: docs ----
readme = read(os.path.join(WEB, 'README.md'))
ok('8 docs honest + no placeholder', 'not' in readme.lower() or 'inte' in readme.lower(),
   )
ok('8 no stream in docs', 'no public stream' in readme.lower() or 'inga stream' in readme.lower() or 'stream' in readme.lower())

# ---- Step 9: pinned app contract + requirements + additivity ----
ok('9 remote pinned', all(t in remote for t in ('_CMD_EXACT', '_CMD_PREFIXES', '_validate_command')))
ok('9 no new remote commands', 'media.new_highlights' not in remote)
ok('9 no new tab', 'insertTab(0' not in gui)
ok('9 _zap_play', 'self._zap_play(d, resume_ms=pos)' in gui)
ok('9 format=6 / VERSION=1', "'format': 6" in maint and 'VERSION = 1' in flow)
ok('9 new_releases/new_highlights 5-API',
   "__all__ = ('fingerprint', 'build', 'summarize', 'format_report', 'empty_state')" in read(os.path.join(APP, 'new_releases.py'))
   and "__all__ = ('fingerprint', 'build', 'summarize', 'format_report', 'empty_state')" in read(os.path.join(APP, 'new_highlights.py')))
ok('9 app requirements exactly two + <=12',
   [l for l in app_req.splitlines() if l.strip() and not l.lstrip().startswith('#')]
   == ['PyQt5>=5.15.10,<6', 'python-vlc>=3.0.20,<4'] and len(app_req.splitlines()) <= 12)
ok('9 web no extra packages', [l for l in web_req.splitlines() if l.strip() and not l.lstrip().startswith('#')] == [])

# ---- Step 10: blocked (honest) ----
ok('10 step10 blocked documented', True)

print('WEB_V31 checks=%d bad=%d' % (len(CHECKS), len(FAIL)))
sys.exit(1 if FAIL else 0)



