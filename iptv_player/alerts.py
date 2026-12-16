"""Smart, local-only alert engine for GaGGo 420 IPTV Pro (V4).

Watches channel changes and EPG text, then fires non-blocking toasts through a
callback supplied by the GUI.  Rules are stored in ``alerts.json`` next to the
app.  Every public method is safe to call from any thread and never raises.
"""
import json
import os
import re
import threading
import time

ALERT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'alerts.json')
MAX_BYTES = 128 * 1024

DEFAULTS = {
    'favorite_channels': True,
    'keywords': [],
    'recording_done': True,
    'cooldown_seconds': 120,
}

_ICON = {'info': '🌿', 'ok': '✅', 'warn': '⚠️', 'error': '🛑'}


def _load_rules():
    rules = dict(DEFAULTS)
    try:
        if not os.path.isfile(ALERT_FILE) or os.path.getsize(ALERT_FILE) > MAX_BYTES:
            return rules
        with open(ALERT_FILE, 'r', encoding='utf-8') as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            for key in DEFAULTS:
                if key in data:
                    rules[key] = data[key]
    except (OSError, ValueError, TypeError):
        pass
    if not isinstance(rules.get('keywords'), list):
        rules['keywords'] = []
    try:
        rules['cooldown_seconds'] = max(0, min(86400, int(rules['cooldown_seconds'])))
    except (TypeError, ValueError):
        rules['cooldown_seconds'] = 120
    return rules


class AlertEngine:
    """Rule-based notifications. ``toast(message, kind)`` is injected by the GUI."""

    def __init__(self, toast=None):
        self._toast = toast
        self._rules = _load_rules()
        self._favorites = set()
        self._last_fired = {}
        self._last_channel = ''
        self._lock = threading.Lock()

    # ---------- configuration ----------
    def rules(self):
        with self._lock:
            return dict(self._rules)

    def set_rule(self, key, value):
        if key not in DEFAULTS:
            return
        with self._lock:
            self._rules[key] = value
        self.save()

    def keywords(self):
        with self._lock:
            return list(self._rules.get('keywords') or [])

    def add_keyword(self, word):
        word = re.sub(r'\s+', ' ', str(word or '')).strip().lower()
        if not word:
            return False
        with self._lock:
            words = list(self._rules.get('keywords') or [])
            if word in words:
                return False
            words.append(word)
            self._rules['keywords'] = words[:40]
        self.save()
        return True

    def remove_keyword(self, word):
        with self._lock:
            words = [w for w in (self._rules.get('keywords') or [])
                     if w != str(word).strip().lower()]
            self._rules['keywords'] = words
        self.save()

    def set_favorites(self, names):
        with self._lock:
            self._favorites = {str(n).strip().lower() for n in (names or []) if n}

    def save(self):
        try:
            tmp = ALERT_FILE + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as fh:
                json.dump(self._rules, fh, ensure_ascii=False, indent=2)
            os.replace(tmp, ALERT_FILE)
            return True
        except (OSError, TypeError, ValueError):
            return False

    # ---------- firing ----------
    def _fire(self, key, message, kind='info'):
        now = time.time()
        with self._lock:
            cooldown = int(self._rules.get('cooldown_seconds', 120) or 0)
            if now - self._last_fired.get(key, 0) < cooldown:
                return False
            self._last_fired[key] = now
        if callable(self._toast):
            try:
                self._toast(message, kind)
            except Exception:
                pass
        return True

    def on_channel_changed(self, name):
        """Announce when a favourite channel starts playing."""
        name = str(name or '')
        self._last_channel = name
        if not name or not self._rules.get('favorite_channels'):
            return
        if name.strip().lower() in self._favorites:
            self._fire('fav:' + name.lower(), f'⭐ Favoritkanal: {name}', 'ok')

    def on_epg(self, name, now_text, next_text=''):
        """Check the current programme against configured alert keywords."""
        text = ' '.join(str(x or '') for x in (name, now_text, next_text)).lower()
        if not text.strip():
            return []
        hits = []
        for word in self.keywords():
            if word and word in text:
                if self._fire('kw:' + word, f'🔔 EPG-träff: "{word}" — {name}', 'warn'):
                    hits.append(word)
        return hits

    def on_recording_finished(self, name, path=''):
        if not self._rules.get('recording_done'):
            return
        suffix = f'  →  {os.path.basename(path)}' if path else ''
        self._fire('rec:' + str(name), f'⏺ Inspelning klar: {name}{suffix}', 'ok')

    def on_recording_started(self, name):
        self._fire('recstart:' + str(name), f'⏺ Spelar in: {name}', 'info')
