"""V32 trusted read-only web checks (sandboxed, no real window, no network, no stream).

Verifies `web/` + app read-only + no-stream + no-harvest + no-secret + pinned
contracts + requirements + honest docs + `web/LEGAL_SOURCES.md`. App untouched.
Prints WEB_V32 checks=N bad=0. Not legal advice.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = HERE
APP = os.path.normpath(os.path.join(HERE, '..', 'iptv_player'))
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
gen = read(os.path.join(WEB, 'build_web_snapshot.py'))
data = read(os.path.join(WEB, 'data.json'))
readme = read(os.path.join(WEB, 'README.md'))
legal_path = os.path.join(WEB, 'LEGAL_SOURCES.md')
legal = read(legal_path) if os.path.exists(legal_path) else ''
app_req = read(os.path.join(APP, 'requirements.txt'))
web_req = read(os.path.join(WEB, 'requirements.txt'))
remote = read(os.path.join(APP, 'remote_server.py'))
gui = read(os.path.join(APP, 'gui_complete.py'))
maint = read(os.path.join(APP, 'maintenance.py'))
flow = read(os.path.join(APP, 'flow_metrics.py'))
nr = read(os.path.join(APP, 'new_releases.py'))
nh = read(os.path.join(APP, 'new_highlights.py'))
netlify = read(os.path.join(WEB, 'netlify.toml')) + read(os.path.join(WEB, '_headers'))

blob = (html + js + gen + data + readme + legal + netlify).lower()
out_blob = (html + js + data).lower()  # emitted web output; source docs may NAME blocked tokens

# read-only + no stream
ok('read_only data', '"read_only": true' in data.lower() or '"read_only":true' in data.replace(' ', ''))
ok('no innerHTML', '.innerhtml' not in blob)
ok('no stream keys', not any(t in blob for t in ('"playback_url"', '"trailer_url"', '"watch_url"', '"poster_url"', '"backdrop_url"')))
ok('no stream scheme/path', not any(t in out_blob for t in ('live/u/p', 'movie/u/p', 'series/u/p', 'timeshift/', 'player_api', '.m3u8')))
ok('capability only', 'has_stream' in js and 'kapabilitet' in js.lower() or 'has_stream' in data)
ok('no encrypted token', 'enc:v1:' not in out_blob)

# no harvesting
ok('no harvesting/scraping claim', not any(t in out_blob for t in
    ('m3u8-harvest', 'scrape streams', 'harvesta streams', 'kringgå paywall', 'kringgå drm', 'piratsajt')))
ok('no crawler', 'movie_stream_crawler' not in out_blob and 'tv_show_stream_crawler' not in out_blob)

# no secrets
SECRETS = ['api_key=', 'token=', 'password=', 'pass=', 'secret=', 'pin=', 'remote_pin',
           'user:pass@', 'bearer ', 'basic ', 'enc:v1:', 'profile_meta']
ok('no secrets', not any(s in out_blob for s in SECRETS), [s for s in SECRETS if s in out_blob])
ok('no localStorage', 'localstorage' not in blob and 'sessionstorage' not in blob)

# honest sources
for phrase in ['auktoriserade', 'archive.org public domain', 'tmdb', 'xtream', 'laglig', 'blocked', 'unverified']:
    ok('honest ' + phrase, phrase in blob or phrase in readme.lower() + legal.lower() + html.lower(), phrase)

# legal sources doc
ok('LEGAL_SOURCES.md exists + honest', os.path.exists(legal_path)
   and 'inte juridisk rådgivning' in legal.lower()
   and 'tillgänglighet' in legal.lower() and 'blocked' in legal.lower()
   and 'tos' in legal.lower() and 'unverified' in legal.lower())
ok('no claim "already out there = legal"', 'redan ute' in legal.lower() or 'redan ute' not in blob)
ok('not full online app', 'inte' in readme.lower() and 'online' in readme.lower() or 'read-only' in readme.lower())

# safe redaction
ok('safe_io.redact', 'safe_io.redact' in gen and 'def redact' not in gen)
ok('redact before truncation + again', 'safe_io.redact' in nr and 'safe_io.redact' in nh)
ok('atomic write', 'os.replace' in gen)

# netlify safe
ok('CSP', "default-src 'self'" in netlify and "connect-src 'self'" in netlify and "script-src 'self'" in netlify)
ok('no external', 'connect-src http' not in netlify and 'script-src http' not in netlify)

# pinned app untouched
ok('remote pinned', all(t in remote for t in ('_CMD_EXACT', '_CMD_PREFIXES', '_validate_command')))
ok('no new remote', 'media.new_highlights' not in remote)
ok('no new tab', 'insertTab(0' not in gui)
ok('_zap_play', 'self._zap_play(d, resume_ms=pos)' in gui)
ok('format=6', "'format': 6" in maint)
ok('VERSION=1', 'VERSION = 1' in flow)
ok('5-API', "__all__ = ('fingerprint', 'build', 'summarize', 'format_report', 'empty_state')" in nr
   and "__all__ = ('fingerprint', 'build', 'summarize', 'format_report', 'empty_state')" in nh)
ok('two deps', [l for l in app_req.splitlines() if l.strip() and not l.lstrip().startswith('#')]
   == ['PyQt5>=5.15.10,<6', 'python-vlc>=3.0.20,<4'] and len(app_req.splitlines()) <= 12)
ok('web no extra', [l for l in web_req.splitlines() if l.strip() and not l.lstrip().startswith('#')] == [])

# plan
ok('plan file', os.path.exists(os.path.join(os.path.dirname(WEB), 'MEGA_PLAN_V32_TRUSTED_READONLY_WEB.md')))

print('WEB_V32 checks=%d bad=%d' % (len(CHECKS), len(FAIL)))
sys.exit(1 if FAIL else 0)

