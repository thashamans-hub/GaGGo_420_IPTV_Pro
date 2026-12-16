"""V33 trusted source audit checks (read-only, sandboxed, no window/network/stream)."""
import json
import os
import sys

APP = r'C:\Users\Genc\Desktop\JarvisProjects\hmm\iptv_player'
ROOT = r'C:\Users\Genc\Desktop\JarvisProjects\hmm'
WEB = os.path.join(ROOT, 'web')
sys.path.insert(0, APP)
os.chdir(APP)

import trust_audit as ta  # noqa: E402
import new_releases as nr  # noqa: E402
import new_highlights as nh  # noqa: E402

CHECKS = []
FAIL = []


def ok(name, cond, detail=''):
    CHECKS.append(name)
    if cond:
        print('OK', name)
    else:
        FAIL.append('%s :: %s' % (name, detail))
        print('FAIL', name, detail)


mod = open(os.path.join(APP, 'trust_audit.py'), encoding='utf-8').read()
remote = open(os.path.join(APP, 'remote_server.py'), encoding='utf-8').read()
gui = open(os.path.join(APP, 'gui_complete.py'), encoding='utf-8').read()
maint = open(os.path.join(APP, 'maintenance.py'), encoding='utf-8').read()
flow = open(os.path.join(APP, 'flow_metrics.py'), encoding='utf-8').read()
app_req = open(os.path.join(APP, 'requirements.txt'), encoding='utf-8').read()

# ---- pure API ----
ok('V33 five-API', tuple(ta.__all__) == ('fingerprint', 'build', 'summarize', 'format_report', 'empty_state')
   and all(callable(getattr(ta, n)) for n in ta.__all__))
ok('V33 clean pure module', all(t not in mod for t in
    ('sqlite3', 'open(', 'urlopen', 'requests', 'QDialog', 'import re', 'urllib', 'socket.')))
ok('V33 safe_io.redact only boundary', 'import safe_io' in mod and 'safe_io.redact' in mod and 'def redact' not in mod)
ok('V33 empty_state', ta.empty_state() == 'Ingen rapport att granska ännu.')

sample_report = nr.build({'items': [{'title': 'Alpha', 'kind': 'movie', 'year': 2026,
                                     'rating': 9.1, 'source_type': 'local_folder',
                                     'overview': 'x', 'has_stream': True}], 'meta': {}}, now=1.0)
audit = ta.build(sample_report, now=1.0)
ok('V33 audit on a good report', audit['read_only'] is True and audit['no_stream'] is True
   and audit['no_secret'] is True and audit['nothing_invented'] is True
   and audit['source_trust'] == 'ok' and audit['legal_advice'] is False, audit)
ok('V29/V32 pure reports are trusted',
   ta.build(nr.build({'items': []}, now=0.0), now=0.0)['ok'] is not False
   and ta.build(nh.build({'items': []}, now=0.0), now=0.0)['no_stream'] is True)

# web snapshot trust
webdata = json.load(open(os.path.join(WEB, 'data.json'), encoding='utf-8'))
wa = ta.build(webdata, now=0.0)
ok('V33 trusts web read-only snapshot', wa['no_stream'] is True and wa['no_secret'] is True
   and wa['nothing_invented'] is True and wa['source_trust'] != 'blocked', wa)

# ---- no-stream ----
streams = {'read_only': True, 'honest': True, 'items': [
    {'title': 'x', 'kind': 'movie', 'source': 'local_folder', 'playback_url': 'http://h/live/u/p/1.ts'}]}
ok('V33 detects stream URL key', ta.build(streams, now=0.0)['no_stream'] is False)
ok('V33 detects .m3u8', ta.build({'read_only': True, 'items': [
    {'title': 'x http://h/x.m3u8', 'kind': 'movie', 'source': 'local_folder'}]}, now=0.0)['no_stream'] is False)
ok('V33 detects enc token', 'enc:v1:' and ta.build({'read_only': True, 'items': [
    {'title': 'x enc:v1:ZZZ', 'kind': 'movie', 'source': 'local_folder'}]}, now=0.0)['no_secret'] is False)

# ---- no-secret ----
secret = {'read_only': True, 'items': [{'title': 'x api_key=Sup3rSecret pass=hunter2 pin=4242',
                                        'kind': 'movie', 'source': 'local_folder',
                                        'overview': 'token=abc secret=top user:pass@h'}]}
sa = ta.build(secret, now=0.0)
ok('V33 no-secret detects', sa['no_secret'] is False and sa['blocked'] is True
   and 'Sup3rSecret' not in ta.format_report(sa) and '4242' not in ta.format_report(sa), sa['reasons'])

# ---- source trust + nothing invented ----
ok('V33 unknown source -> unverified not fake', ta.build({'read_only': True, 'items': [
    {'title': 'x', 'kind': 'movie', 'source': 'pirat'}]}, now=0.0)['source_trust'] == 'unverified')
ok('V33 no invented year/rating', ta.build({'read_only': True, 'items': [
    {'title': 'x', 'kind': 'movie', 'source': 'local_folder', 'year': 9999, 'rating': 99}]},
    now=0.0)['nothing_invented'] is False)
ok('V33 None year/rating honest', ta.build({'read_only': True, 'items': [
    {'title': 'x', 'kind': 'movie', 'source': 'local_folder', 'year': None, 'rating': None}]},
    now=0.0)['nothing_invented'] is True)
ok('V33 allowed sources only', set(ta.ALLOWED_SOURCES) ==
   {'tmdb_metadata', 'archive_org', 'local_folder', 'xtream_vod', 'unknown'})

# ---- no legal claim ----
ok('V33 no legal advice', audit['legal_advice'] is False and 'Olaglighet påstås inte' in ta.format_report(audit))

# ---- robust ----
ok('V33 never raises', ta.build(None, now=0.0)['ok'] is not None and ta.build(123, now=0.0)['counts']['items'] == 0
   and ta.build('x', now=0.0)['checks'] is not None)
ok('V33 bounded', len(ta.format_report(audit)) <= ta.MAX_REPORT)

# ---- fingerprint ----
ok('V33 fingerprint deterministic sha256', ta.fingerprint(audit) == ta.fingerprint(ta.build(sample_report, now=1.0))
   and len(ta.fingerprint(audit)) == 64 and ta.fingerprint(audit) == ta.fingerprint(audit).upper())
ok('V33 fingerprint differs', ta.fingerprint(audit) != ta.fingerprint(sa))
ok('V33 format_report redacted + honest', 'blocked' in ta.format_report(sa) or '✗' in ta.format_report(sa))

# ---- pinned app untouched ----
ok('V33 no app stream added', 'trust_audit' not in remote and not any(t in remote for t in ('playback_url', 'enc:v1:')))
ok('remote pinned', all(t in remote for t in ('_CMD_EXACT', '_CMD_PREFIXES', '_validate_command')))
ok('no new remote', 'trust_audit' not in remote)
ok('no new tab', 'insertTab(0' not in gui)
ok('_zap_play', 'self._zap_play(d, resume_ms=pos)' in gui)
ok('format=6', "'format': 6" in maint)
ok('VERSION=1', 'VERSION = 1' in flow)
ok('new_releases 5-API', tuple(nr.__all__) == ('fingerprint', 'build', 'summarize', 'format_report', 'empty_state'))
ok('new_highlights 5-API', tuple(nh.__all__) == ('fingerprint', 'build', 'summarize', 'format_report', 'empty_state'))
ok('two deps', [l for l in app_req.splitlines() if l.strip() and not l.lstrip().startswith('#')]
   == ['PyQt5>=5.15.10,<6', 'python-vlc>=3.0.20,<4'] and len(app_req.splitlines()) <= 12)

print('WEB_V33 checks=%d bad=%d' % (len(CHECKS), len(FAIL)))
sys.exit(1 if FAIL else 0)

