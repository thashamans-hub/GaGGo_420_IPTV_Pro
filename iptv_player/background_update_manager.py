import re, json, queue, time, ssl, sqlite3, threading, sys, traceback, socket, ipaddress, base64
from urllib.parse import quote, quote_plus, unquote, urlparse, parse_qs
from urllib.request import urlopen, Request
from PyQt5.QtCore import QObject, pyqtSignal

# Verified TLS for every outgoing request (never disable certificate checks).
SSL_CONTEXT = ssl.create_default_context()

# Hard limit for a single response body (8 MB) to prevent memory exhaustion.
MAX_BYTES = 8 * 1024 * 1024

# Punctuation frequently glued to URLs by search snippets / Reddit markdown.
URL_TRAILING_PUNCT = """),.];}'"""

# Sort fields accepted from the GUI; anything else falls back to the default.
ARCHIVE_SORT_OPTIONS = frozenset((
    'addeddate+desc', 'addeddate+asc', 'date+desc', 'date+asc',
    'title+asc', 'title+desc', 'year+desc', 'year+asc',
    'downloads+desc', 'downloads+asc', 'views+desc', 'views+asc'
))

_LINK_RE = re.compile(r"https?://[^\s\x22\x27<>]+")
_M3U_LINK_RE = re.compile(r"https?://[^\s\x22\x27<>]+\.m3u8?(?:\?[^\s\x22\x27<>]*)?", re.I)
_M3U_TEST_RE = re.compile(r"\.m3u8?(\?|$)", re.I)
_BARE_LINK_RE = re.compile(r"https?://\S+")
_REDDIT_M3U_RE = re.compile(r"https?://\S+\.m3u8?", re.I)


def _unwrap_search_link(link):
    """V34: turn search-engine redirect wrappers into the real target URL."""
    try:
        if not link:
            return ''
        low = link.lower()
        if 'uddg=' in low:  # DuckDuckGo: //duckduckgo.com/l/?uddg=<encoded>
            full = link if '//' in link else 'https:' + link
            target = (parse_qs(urlparse(full).query).get('uddg') or [''])[0]
            return unquote(target) or link
        if 'google.' in low and '/url?' in low:  # Google: /url?q=<target>
            target = (parse_qs(urlparse(link).query).get('q') or [''])[0]
            return target or link
        if 'bing.com/ck/' in low and 'u=a1' in low:  # Bing: u=a1<base64url>
            token = (parse_qs(urlparse(link).query).get('u') or [''])[0]
            if token.startswith('a1'):
                token = token[2:]
                token += '=' * (-len(token) % 4)
                return base64.urlsafe_b64decode(token).decode('utf-8', 'ignore') or link
    except Exception:
        return link
    return link


def _strip_trailing_punct(url):
    """Remove search/markdown punctuation glued to the end of a URL."""
    return str(url).rstrip(URL_TRAILING_PUNCT)


def _clean_captured_url(raw):
    """Decode HTML entities BEFORE percent-decoding, then drop query junk."""
    return _strip_trailing_punct(unquote(str(raw).replace('&amp;', '&')).split('&')[0])


def _is_public_url(url):
    """Only allow routable http/https/udp/rtmp hosts (SSRF guard).

    Blocks localhost, loopback, link-local (169.254.169.254 included),
    10/8, 192.168/16, 172.16/12 and other non-public address ranges.
    """
    try:
        parsed = urlparse(str(url))
    except Exception:
        return False
    if parsed.scheme.lower() not in ('http', 'https', 'udp', 'rtmp'):
        return False
    host = (parsed.hostname or '').lower().rstrip('.')
    if not host or host == 'localhost' or host.endswith('.localhost'):
        return False
    candidates = [host]
    try:
        candidates.append(socket.gethostbyname(host))
    except Exception:
        pass
    for candidate in candidates:
        try:
            ip = ipaddress.ip_address(candidate)
        except ValueError:
            continue
        if (ip.is_private or ip.is_loopback or ip.is_link_local or
                ip.is_reserved or ip.is_multicast or ip.is_unspecified):
            return False
    return True


def _extinf_attr(line, key):
    """Read a quoted #EXTINF attribute (double or single quotes)."""
    for pattern in (r'\b' + re.escape(key) + r'="([^"]*)"',
                    r'\b' + re.escape(key) + r"='([^']*)'"):
        m = re.search(pattern, line)
        if m:
            return m.group(1).strip()
    return ''


class PlaylistParser:
    @staticmethod
    def parse_m3u(content):
        channels, cur = list(), None
        for line in content.splitlines():
            line = line.strip()
            if line.startswith('#EXTINF:'):
                name = line.rsplit(',', 1).pop() if ',' in line else 'Unknown'
                group = _extinf_attr(line, 'group-title')
                cur = {
                    'name': name.strip() or 'Unknown',
                    'group_name': group or 'General',
                    'tvg_logo': _extinf_attr(line, 'tvg-logo'),
                    'tvg_id': _extinf_attr(line, 'tvg-id'),
                    'url': ''
                }
            elif cur and re.match(r'^(?:https?|udp|rtmp)://', line, re.I):
                cur['url'] = line
                channels.append(cur)
                cur = None
        return channels


class BackgroundUpdateManager(QObject):
    scan_complete = pyqtSignal(dict)
    scan_progress = pyqtSignal(str)

    def __init__(self, db_path='iptv.db', parent=None):
        super().__init__(parent)
        self.db_path = db_path
        self._busy = False
        self._busy_lock = threading.Lock()
        # V12: cooperative cancellation on exit + single-flight archive scans.
        self._stop_event = threading.Event()
        self._archive_lock = threading.Lock()
        self._archive_partial = False
        self._ctx = SSL_CONTEXT
        conn = sqlite3.connect(self.db_path, timeout=60.0, isolation_level=None)
        try:
            conn.execute('PRAGMA journal_mode=WAL')
            conn.execute('CREATE TABLE IF NOT EXISTS scanned_sources (url TEXT PRIMARY KEY, scanned_at REAL)')
            conn.execute('CREATE TABLE IF NOT EXISTS crawler_state (k TEXT PRIMARY KEY, v INTEGER)')
        finally:
            conn.close()

    def request_stop(self):
        """V12: tell running scan loops to unwind before the DB is closed."""
        self._stop_event.set()

    def stopped(self):
        return self._stop_event.is_set()

    def get_scanned_count(self):
        conn = sqlite3.connect(self.db_path, timeout=60.0, isolation_level=None)
        try:
            row = conn.execute('SELECT COUNT(*) FROM scanned_sources').fetchone()
            return next(iter(row or ()), 0)
        finally:
            conn.close()

    def _next_cycle(self):
        conn = sqlite3.connect(self.db_path, timeout=60.0, isolation_level=None)
        try:
            conn.execute('BEGIN IMMEDIATE')
            try:
                row = conn.execute("SELECT v FROM crawler_state WHERE k='v9_cycle'").fetchone()
                c = next(iter(row or ()), 0) + 1
                conn.execute("INSERT OR REPLACE INTO crawler_state (k, v) VALUES ('v9_cycle', ?)", (c,))
                conn.execute('COMMIT')
                return c
            except Exception:
                try:
                    conn.execute('ROLLBACK')
                except sqlite3.Error:
                    pass
                raise
        finally:
            conn.close()

    def _is_scanned(self, url):
        conn = sqlite3.connect(self.db_path, timeout=60.0, isolation_level=None)
        try:
            row = conn.execute('SELECT scanned_at FROM scanned_sources WHERE url = ?', (url,)).fetchone()
            return bool(row and (time.time() - next(iter(row or ()), 0)) < 21600)
        finally:
            conn.close()

    def _mark_scanned(self, url):
        conn = sqlite3.connect(self.db_path, timeout=60.0, isolation_level=None)
        try:
            conn.execute('INSERT OR REPLACE INTO scanned_sources (url, scanned_at) VALUES (?, ?)', (url, time.time()))
        finally:
            conn.close()

    def _fetch(self, url, timeout=10):
        if not _is_public_url(url) or self.stopped():
            return ''
        try:
            req = Request(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0'})
            with urlopen(req, timeout=timeout, context=self._ctx) as resp:
                data = resp.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                return ''
            return data.decode('utf-8', 'ignore')
        except Exception:
            return ''

    def _get_global_catalogs(self):
        base = 'https://' + 'iptv-org.github.io' + '/iptv/'
        mjh = 'https://' + 'i.mjh.nz' + '/'
        ftv = 'https://' + 'raw.' + 'githubusercontent.com' + '/Free-TV/IPTV/master/'
        seeds = [
            base + 'index.m3u', base + 'index.country.m3u', base + 'index.category.m3u', base + 'index.language.m3u',
            ftv + 'playlist.m3u8', ftv + 'playlists/playlist_sweden.m3u8', ftv + 'playlists/playlist_norway.m3u8',
            ftv + 'playlists/playlist_denmark.m3u8', ftv + 'playlists/playlist_uk.m3u8', ftv + 'playlists/playlist_usa.m3u8',
            ftv + 'playlists/playlist_albania.m3u8', ftv + 'playlists/playlist_germany.m3u8', ftv + 'playlists/playlist_turkey.m3u8',
            mjh + 'SamsungTVPlus/all.m3u8', mjh + 'PlutoTV/all.m3u8', mjh + 'Plex/all.m3u8', mjh + 'Roku/all.m3u8',
            mjh + 'DistroTV/all.m3u8', mjh + 'PBS/all.m3u8', mjh + 'Stirr/all.m3u8'
        ]
        for reg in ('se','us','gb','de','es','fr','it','ca','au','br','mx','in','kr','jp','dk','no','fi','at','ch'):
            seeds.append(f'{mjh}SamsungTVPlus/{reg}.m3u8')
            seeds.append(f'{mjh}PlutoTV/{reg}.m3u8')
        for cat in ('movies','series','sports','news','documentary','entertainment','music','kids','science','animation','comedy','lifestyle','culture','classic'):
            seeds.append(f'{base}categories/{cat}.m3u')
        for lang in ('swe','eng','nor','dan','fin','deu','spa','fra','ita','por','ara','tur','rus','pol','nld','jpn','kor','sqi','bos','hrv','srp'):
            seeds.append(f'{base}languages/{lang}.m3u')
        for cc in ('se','no','dk','fi','is','uk','us','ca','au','nz','de','at','ch','nl','be','fr','es','pt','it','pl','cz','gr','tr','jp','kr','in','br','mx','ar','za','ae','al','xk','ba','hr','rs','mk','me','ro','bg','ua'):
            seeds.append(f'{base}countries/{cc}.m3u')
        # V34: public M3U mirrors confirmed by a deep GitHub discovery run -
        # each one answered #EXTM3U with real channels when added.
        for u in (
            'https://raw.githubusercontent.com/imDazui/Tvlist-awesome-m3u-m3u8/master/m3u/3100%E4%B8%AA%E5%85%A8%E9%83%A8%E6%9C%89%E6%95%88.m3u8',
            'https://raw.githubusercontent.com/imDazui/Tvlist-awesome-m3u-m3u8/master/m3u/5000%E4%B8%AA%E7%9B%B4%E6%92%AD%E6%BA%90%E5%85%A8%E9%83%A8%E6%9C%89%E6%95%88.m3u',
            'https://raw.githubusercontent.com/imDazui/Tvlist-awesome-m3u-m3u8/master/m3u/1300%E4%B8%AA%E7%9B%B4%E6%92%AD%E6%BA%90%E5%85%A8%E9%83%A8%E6%9C%89%E6%95%88%E3%80%90%E5%85%A8%E9%83%A84k%E8%80%81%E7%94%B5%E8%84%91%E5%88%AB%E7%94%A8%E3%80%91.m3u8',
            'https://raw.githubusercontent.com/fanmingming/live/main/radio/m3u/index.m3u',
            'https://raw.githubusercontent.com/fanmingming/live/main/radio/m3u/fm.m3u',
            'https://raw.githubusercontent.com/Zaman-Topu/Ip-tv-Collection/main/FINAL_IPTV_ACTIVE.m3u',
            'https://raw.githubusercontent.com/Zaman-Topu/Ip-tv-Collection/main/FINAL_IPTV_COMPLETE.m3u',
            'https://raw.githubusercontent.com/Zaman-Topu/Ip-tv-Collection/main/FINAL_IPTV_GEO.m3u',
            'https://raw.githubusercontent.com/Zaman-Topu/Ip-tv-Collection/main/FINAL_MOVIES_COMPLETE.m3u',
            'https://raw.githubusercontent.com/nexonic-technologies/nexonic-iptv/main/playlists/all.m3u',
            'https://raw.githubusercontent.com/nexonic-technologies/nexonic-iptv/main/playlists/categories/culture.m3u',
            'https://raw.githubusercontent.com/DangJin/awesome-iptv/main/IPTV.m3u',
            'https://raw.githubusercontent.com/akiralereal/iptv/main/from-the-web/from-the-web.m3u',
            'https://raw.githubusercontent.com/akiralereal/iptv/main/IPTV-overseas.m3u',
            'https://raw.githubusercontent.com/abusaeeidx/Mrgify-BDIX-IPTV/main/playlist.m3u',
            'https://raw.githubusercontent.com/Hasibfy37/Iptv/main/Final.m3u',
            'https://raw.githubusercontent.com/drangjchen/IPTV/main/M3U/Global.m3u',
            'https://raw.githubusercontent.com/junguler/m3u-radio-music-playlists/main/%2Bchecked%2B/0-9/00s.m3u',
        ):
            seeds.append(u)
        return [u for u in seeds if not self._is_scanned(u)]

    def _search_web_and_github(self, c=None):
        queries = [
            '"#EXTM3U" m3u8 playlist', 'iptv m3u playlist github raw', 'sweden tv m3u8 playlist',
            'nordic iptv m3u github', 'albania tv m3u8 playlist', 'balkan iptv m3u github',
            'free live tv m3u8 playlist', 'sports live tv m3u8 github', 'movies vod m3u8 playlist',
            'pastebin raw EXTM3U iptv', 'pluto tv m3u8 all', 'samsung tv plus m3u8 github',
            'iptv-org m3u8 raw', 'gitlab iptv m3u raw', 'uk usa live tv m3u8',
            'turkey tv m3u8 github', 'germany tv m3u8 github', '4k uhd iptv m3u8 playlist'
        ]
        if c is None:
            c = self._next_cycle()
        batch_q = [queries[(c * 4 + i) % len(queries)] for i in range(4)]
        page = ((c * 4) // len(queries)) + 1
        m3u_urls, page_urls = set(), list()
        self.scan_progress.emit(f'🌐 Deep Search (Round {c}): {batch_q.pop(0)} + {len(batch_q)} queries...')

        for q in (queries[(c * 4) % len(queries)], queries[(c * 4 + 1) % len(queries)], queries[(c * 4 + 2) % len(queries)], queries[(c * 4 + 3) % len(queries)]):
            for ep in ('https://html.duckduckgo.com/html/?q=' + quote_plus(q),
                       'https://www.bing.com/search?format=rss&q=' + quote_plus(q),
                       'https://www.google.com/search?num=20&q=' + quote_plus(q),
                       'https://www.mojeek.com/search?q=' + quote_plus(q)):
                if not _is_public_url(ep):
                    continue
                html = self._fetch(ep, 10)
                for raw_link in _LINK_RE.findall(html):
                    link = _clean_captured_url(_unwrap_search_link(raw_link))
                    if any(b in link for b in ('duckduckgo.com', 'bing.com', 'microsoft.com', 'w3.org', 'google.com', 'mojeek.com')):
                        continue
                    if not _is_public_url(link):
                        continue
                    clean_l = link.replace('/blob/', '/raw/')
                    if _M3U_TEST_RE.search(clean_l):
                        m3u_urls.add(clean_l)
                    elif not self._is_scanned(clean_l) and len(page_urls) < 25:
                        page_urls.append(clean_l)

            gh_url = ('https://api.github.com/search/repositories?q=' + quote_plus(q)
                      + f'&sort=updated&order=desc&per_page=20&page={page}')
            gh_data = self._fetch(gh_url, 10)
            if 'full_name' in gh_data:
                try:
                    repos = json.loads(gh_data).get('items', list()) or []
                except (ValueError, TypeError, AttributeError):
                    repos = []
                for repo in repos:
                    fn, br = repo.get('full_name'), repo.get('default_branch', 'main')
                    if fn:
                        for f in ('index.m3u', 'playlist.m3u', 'playlist.m3u8', 'channels.m3u', 'tv.m3u', 'live.m3u8', 'movies.m3u', 'sweden.m3u', 'all.m3u', 'iptv.m3u'):
                            u = 'https://' + 'raw.' + 'githubusercontent.com' + f'/{fn}/{br}/{f}'
                            if not self._is_scanned(u):
                                m3u_urls.add(u)

            gl_url = ('https://gitlab.com/api/v4/projects?search=' + quote_plus(q)
                      + f'&order_by=last_activity_at&per_page=20&page={page}')
            gl_data = self._fetch(gl_url, 10)
            if 'path_with_namespace' in gl_data:
                try:
                    projects = json.loads(gl_data) or []
                except (ValueError, TypeError):
                    projects = []
                for proj in projects:
                    path, br = proj.get('path_with_namespace'), proj.get('default_branch') or 'main'
                    if path:
                        for f in ('index.m3u', 'playlist.m3u', 'playlist.m3u8', 'channels.m3u', 'tv.m3u', 'live.m3u8', 'movies.m3u', 'iptv.m3u', 'all.m3u'):
                            u = f'https://gitlab.com/{path}/raw/{br}/{f}'
                            if _is_public_url(u) and not self._is_scanned(u):
                                m3u_urls.add(u)

        for p_url in page_urls:
            if not _is_public_url(p_url):
                continue
            body = self._fetch(p_url, 8)
            if not body:
                continue
            if '#EXTM3U' in body and '#EXTINF:' in body:
                m3u_urls.add(p_url)
            for fm in _M3U_LINK_RE.findall(body):
                cand = _strip_trailing_punct(fm.replace('/blob/', '/raw/').replace('&amp;', '&'))
                if _is_public_url(cand):
                    m3u_urls.add(cand)
            self._mark_scanned(p_url)
        return [u for u in m3u_urls if _is_public_url(u) and not self._is_scanned(u)]

    def _search_reddit(self, c):
        r_queries = (
            'iptv m3u8 playlist', 'free tv m3u github', 'sweden iptv m3u8',
            'sports live stream m3u8', 'nordic tv m3u', 'movies vod m3u8',
            'balkan albania iptv m3u', 'pluto samsung tv m3u8', 'pastebin EXTM3U'
        )
        rq = r_queries[c % len(r_queries)]
        self.scan_progress.emit(f'👽 Searching Reddit: {rq}...')
        found = set()
        api = 'https://www.reddit.com/search.json?q=' + quote_plus(rq) + '&sort=new&limit=35'
        raw = self._fetch(api, 10)
        if 'children' in raw:
            try:
                items = json.loads(raw).get('data', dict()).get('children', list()) or []
            except (ValueError, TypeError, AttributeError):
                items = []
            for item in items:
                d = item.get('data') or dict()
                blob = f"{d.get('url','')} {d.get('selftext','')}"
                for link in _BARE_LINK_RE.findall(blob):
                    cl = _clean_captured_url(link.replace('/blob/', '/raw/'))
                    if not _is_public_url(cl):
                        continue
                    if _M3U_TEST_RE.search(cl):
                        found.add(cl)
                    elif any(h in cl for h in ('://pastebin.com', 'rentry.co/', '://hastebin.com', '://githubusercontent.com')):
                        body = self._fetch(cl, 8)
                        if '#EXTINF:' in body:
                            found.add(cl)
                        for sub in _REDDIT_M3U_RE.findall(body):
                            cand = _strip_trailing_punct(sub.replace('&amp;', '&'))
                            if _is_public_url(cand):
                                found.add(cand)
        return [u for u in found if _is_public_url(u) and not self._is_scanned(u)]

    def run_scan(self):
        if self.stopped():
            return
        with self._busy_lock:
            if self._busy:
                return
            self._busy = True
        t0 = time.time()
        try:
            from database import get_database
            db = get_database(self.db_path)
            c_now = self._next_cycle()
            targets = (self._get_global_catalogs()
                       + self._search_web_and_github(c_now)
                       + self._search_reddit(c_now))
            seen, all_ch, sub_lists = set(), list(), list()
            for u in targets[:220]:
                if self.stopped():
                    break
                if not _is_public_url(u):
                    continue
                self.scan_progress.emit('🕷 Crawling: ' + u.split('/').pop()[:36])
                txt = self._fetch(u, 10)
                if '#EXT' not in txt:
                    continue
                self._mark_scanned(u)
                for sub in _M3U_LINK_RE.findall(txt):
                    cand = _strip_trailing_punct(sub.replace('/blob/', '/raw/').replace('&amp;', '&'))
                    if _is_public_url(cand) and not self._is_scanned(cand) and len(sub_lists) < 60:
                        sub_lists.append(cand)
                for ch in PlaylistParser.parse_m3u(txt):
                    if ch.get('url') and ch.get('url') not in seen:
                        seen.add(ch.get('url')); all_ch.append(ch)
            for su in sub_lists:
                if self.stopped():
                    break
                if not _is_public_url(su):
                    continue
                stxt = self._fetch(su, 8)
                if '#EXTINF:' in stxt:
                    self._mark_scanned(su)
                    for ch in PlaylistParser.parse_m3u(stxt):
                        if ch.get('url') and ch.get('url') not in seen:
                            seen.add(ch.get('url')); all_ch.append(ch)
            if self.stopped():
                # V13: a cancelled scan must not emit completion or write a
                # partial batch — the GUI may already be gone.
                return
            # V9: one transaction for the whole scan + persist tvg-id for the
            # new XMLTV mapping editor. Previously each row caused its own
            # commit (tens of thousands of fsyncs on a large playlist).
            if self.stopped():
                return
            with db.batch():
                saved = sum(1 for c in all_ch if db.add_channel(
                    c.get('name'), c.get('url'), c.get('group_name'),
                    c.get('tvg_logo'), c.get('tvg_id')))
            if self.stopped():
                return
            self.scan_complete.emit({
                'scanned': len(all_ch),
                'saved': saved,
                'sources': self.get_scanned_count(),
                'seconds': round(time.time() - t0, 1)
            })
        except Exception:
            print('Background scan failed:', file=sys.stderr)
            traceback.print_exc(file=sys.stderr)
            if not self.stopped():
                self.scan_complete.emit({
                    'scanned': 0, 'saved': 0, 'sources': 0,
                    'seconds': round(time.time() - t0, 1)
                })
        finally:
            with self._busy_lock:
                self._busy = False

    def scan_archive_movies(self, max_items=60, query='', sort_by='addeddate+desc', category_tag='Archive.org'):
        """Populate the local VOD library from public-domain Archive.org items.

        Only metadata and direct download links are used — no stream scraping.

        V12: one archive scan at a time (startup and Discover search both call
        this), cooperative cancellation, and an explicit ``partial`` status
        when workers were still running after the join deadline.
        """
        if self.stopped() or not self._archive_lock.acquire(blocking=False):
            return 0
        try:
            return self._scan_archive_locked(max_items, query, sort_by, category_tag)
        finally:
            self._archive_lock.release()

    def _scan_archive_locked(self, max_items=60, query='', sort_by='addeddate+desc',
                             category_tag='Archive.org'):
        try:
            limit = int(max_items)
        except (TypeError, ValueError):
            limit = 60
        limit = max(1, min(100, limit))
        if sort_by not in ARCHIVE_SORT_OPTIONS:
            sort_by = 'addeddate+desc'
        base_q = 'mediatype:(movies)'
        if query:
            safe_terms = re.sub(r'[^\w\s-]', ' ', str(query)).strip()
            if safe_terms:
                base_q += f' AND ({safe_terms})'
        search_url = (
            'https://archive.org/advancedsearch.php?q=' + quote_plus(base_q)
            + '&fl%5B%5D=identifier&fl%5B%5D=title&fl%5B%5D=year'
            + f'&sort%5B%5D={sort_by}&rows={limit}&page=1&output=json'
        )
        raw = self._fetch(search_url, 20)
        if not raw:
            self.scan_progress.emit('📦 Archive.org: kunde inte nå katalogen')
            return 0
        try:
            docs = (json.loads(raw).get('response') or {}).get('docs') or []
        except (ValueError, TypeError, AttributeError):
            docs = []

        def resolve(doc):
            identifier = doc.get('identifier')
            if not identifier:
                return None
            title = (doc.get('title') or ['Untitled'])[0] if isinstance(doc.get('title'), list) else (doc.get('title') or 'Untitled')
            year = doc.get('year')
            if isinstance(year, list) and year:
                year = year[0]
            meta_raw = self._fetch('https://archive.org/metadata/' + quote(str(identifier), safe=''), 15)
            if not meta_raw:
                return None
            try:
                files = (json.loads(meta_raw) or {}).get('files') or []
            except (ValueError, TypeError):
                return None
            video_ext = ('.mp4', '.m4v', '.ogv', '.mkv', '.webm', '.avi', '.mov', '.ts')
            videos = [f for f in files if f.get('name', '').lower().endswith(video_ext)]
            if not videos:
                return None
            # Prefer conventional formats over raw transport streams.
            videos.sort(key=lambda f: 0 if f['name'].lower().endswith(
                ('.mp4', '.m4v', '.webm', '.mkv')) else 1)
            chosen = videos[0]['name']
            media_url = f'https://archive.org/download/{quote(str(identifier), safe="")}/{quote(chosen, safe="/()_-.")}'
            label = f'{title} ({year})' if year else str(title)
            return (label[:180], media_url)

        # Daemon workers never delay application shutdown.
        tasks = queue.Queue()
        for doc in docs:
            tasks.put(doc)
        resolved = list()
        resolved_lock = threading.Lock()

        def consume():
            while not self.stopped():
                try:
                    doc = tasks.get_nowait()
                except queue.Empty:
                    return
                try:
                    item = resolve(doc)
                    if item:
                        with resolved_lock:
                            resolved.append(item)
                except Exception:
                    pass

        workers = [threading.Thread(target=consume, daemon=True)
                   for _ in range(min(8, max(1, len(docs))))]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=30)

        incomplete = self.stopped() or any(w.is_alive() for w in workers)
        self._archive_partial = incomplete
        if self.stopped():
            return 0
        saved = 0
        conn = sqlite3.connect(self.db_path, timeout=60.0)
        try:
            conn.execute(
                'CREATE TABLE IF NOT EXISTS vod_movies '
                '(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT UNIQUE, url TEXT, '
                'category TEXT DEFAULT "Movies")'
            )
            before = conn.total_changes
            for label, media_url in resolved:
                try:
                    conn.execute(
                        'INSERT OR IGNORE INTO vod_movies (title, url, category) VALUES (?, ?, ?)',
                        (label, media_url, category_tag),
                    )
                except sqlite3.Error:
                    pass
            saved = conn.total_changes - before
            conn.commit()
        finally:
            conn.close()
        if self.stopped():
            return saved
        if incomplete:
            self.scan_progress.emit(
                f'📦 Archive.org: {saved} public-domain items synced '
                '(delvis — avbruten eller tidsgräns)')
        else:
            self.scan_progress.emit(f'📦 Archive.org: {saved} public-domain items synced')
        return saved
