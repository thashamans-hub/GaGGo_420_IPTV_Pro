"""
Provider interfaces for the Discover feature.

Design rule: a provider may only expose content the user is authorised to
play.  There is intentionally no generic "find streams on any site" provider
and no HTML/m3u8 harvesting here.
"""
from abc import ABC, abstractmethod
from itertools import islice
from pathlib import Path
import json
import re
import sqlite3
import ssl
import urllib.parse
import urllib.request

from .models import MediaItem, MediaKind, MediaSource, SourceType
from .settings import tmdb_api_key

VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v", ".ts"}


class MediaProvider(ABC):
    """Base class every authorised source implements."""

    source_type = SourceType.TMDB
    display_name = "Provider"

    def __init__(self):
        self.status = "Not refreshed yet"

    def is_configured(self, source: MediaSource) -> bool:
        return bool(source and source.enabled)

    @abstractmethod
    def discover(self, source: MediaSource, kind: MediaKind, sort: str = "popular"):
        """Return a list[MediaItem] for this source."""

    def search(self, source: MediaSource, query: str):
        return [i for i in self.discover(source, MediaKind.MOVIE) if query.lower() in i.title.lower()]

    def resolve(self, source: MediaSource, uid: str):
        """Return a playback URL for an item, or None. Optional for now."""
        return None


class TmdbMetadataProvider(MediaProvider):
    """Licensed metadata, trailers and 'where to watch' links via TMDB.

    Uses the official TMDB v3 API with stdlib urllib.  An API key is read from
    ``TMDB_API_KEY`` or the local config file.  No stream URLs are handled.
    """

    source_type = SourceType.TMDB
    display_name = "TMDB · New releases & trailers"
    API = "https://api.themoviedb.org/3"
    IMAGE = "https://image.tmdb.org/t/p"

    def is_configured(self, source: MediaSource):
        return super().is_configured(source) and bool(tmdb_api_key())

    # ---------- low level ----------
    def _get(self, path, params=None):
        key = tmdb_api_key()
        if not key:
            self.status = "TMDB API key missing"
            return {}
        query = dict(params or {})
        query["api_key"] = key
        url = f"{self.API}{path}?{urllib.parse.urlencode(query)}"
        try:
            request = urllib.request.Request(
                url,
                headers={"Accept": "application/json", "User-Agent": "GaGGo420IPTV/1.0"},
            )
            with urllib.request.urlopen(request, timeout=10) as response:
                return json.loads(response.read().decode("utf-8", "replace"))
        except Exception as exc:
            self.status = f"TMDB request failed: {exc}"
            return {}

    def _sort_param(self, kind, sort):
        if sort == "new":
            return "first_air_date.desc" if kind == MediaKind.SERIES else "release_date.desc"
        if sort == "top":
            return "vote_average.desc"
        return "popularity.desc"

    def _to_item(self, record, kind, source):
        date = record.get("release_date") or record.get("first_air_date") or ""
        year = int(date[:4]) if date[:4].isdigit() else None
        poster = record.get("poster_path")
        backdrop = record.get("backdrop_path")
        return MediaItem(
            uid=f"tmdb:{kind.value}:{record.get('id')}",
            title=record.get("title") or record.get("name") or "Untitled",
            kind=kind,
            year=year,
            overview=record.get("overview", "") or "",
            rating=float(record.get("vote_average") or 0) or None,
            poster_url=f"{self.IMAGE}/w342{poster}" if poster else "",
            backdrop_url=f"{self.IMAGE}/w780{backdrop}" if backdrop else "",
            source_type=SourceType.TMDB,
            source_id=getattr(source, "id", "") or "",
            tags=[str(g) for g in (record.get("genre_ids") or [])],
        )

    @staticmethod
    def _watch_region(source=None):
        """source.config['region'] wins; otherwise the app's watch_region setting."""
        region = ""
        config = getattr(source, "config", None) if source is not None else None
        if isinstance(config, dict):
            region = str(config.get("region") or "").strip()
        if not region:
            try:
                from PyQt5.QtCore import QSettings

                region = str(
                    QSettings("GaGGo", "IPTVPro").value("watch_region", "SE") or "SE"
                ).strip()
            except Exception:
                region = "SE"
        return region or "SE"

    # ---------- public interface ----------
    def discover(self, source: MediaSource, kind: MediaKind, sort: str = "popular"):
        if not self.is_configured(source):
            self.status = "TMDB API key missing — set TMDB_API_KEY or use Sources"
            return []
        params = {"sort_by": self._sort_param(kind, sort), "page": 1}
        if sort == "top":
            params["vote_count.gte"] = 100
        path = "/discover/tv" if kind == MediaKind.SERIES else "/discover/movie"
        data = self._get(path, params)
        records = (data.get("results") or [])[:40]
        items = [self._to_item(record, kind, source) for record in records]
        if records:
            self.status = f"TMDB {kind.value}: {len(items)} items"
        return items

    def search(self, source: MediaSource, query: str):
        if not self.is_configured(source):
            return []
        data = self._get("/search/multi", {"query": query, "page": 1})
        items = []
        for record in (data.get("results") or [])[:40]:
            media_type = record.get("media_type")
            if media_type == "movie":
                kind = MediaKind.MOVIE
            elif media_type == "tv":
                kind = MediaKind.SERIES
            else:
                continue
            items.append(self._to_item(record, kind, source))
        if items:
            self.status = f"TMDB search: {len(items)} results"
        return items

    # ---------- on-demand extras ----------
    def trailer(self, item: MediaItem, source=None):
        tmdb_id = item.uid.rsplit(":", 1)[-1]
        if not tmdb_id.isdigit():
            return ""
        path = "tv" if item.kind == MediaKind.SERIES else "movie"
        data = self._get(f"/{path}/{tmdb_id}/videos")
        videos = data.get("results") or []
        for video in videos:
            if video.get("site") == "YouTube" and video.get("type") == "Trailer":
                return f"https://www.youtube.com/watch?v={video.get('key')}"
        for video in videos:
            if video.get("site") == "YouTube":
                return f"https://www.youtube.com/watch?v={video.get('key')}"
        return ""

    def watch_link(self, item: MediaItem, source=None):
        tmdb_id = item.uid.rsplit(":", 1)[-1]
        if not tmdb_id.isdigit():
            return ""
        region = self._watch_region(source)
        path = "tv" if item.kind == MediaKind.SERIES else "movie"
        data = self._get(f"/{path}/{tmdb_id}/watch/providers")
        regions = data.get("results") or {}
        chosen = regions.get(region) or {}
        if chosen.get("link"):
            return chosen["link"]
        for entry in regions.values():
            if entry.get("link"):
                return entry["link"]
        return ""

    def recommendations(self, item: MediaItem, limit=8):
        """TMDB 'similar titles' — metadata only, never a playback URL."""
        uid = str(getattr(item, "uid", "") or "")
        tmdb_id = uid.rsplit(":", 1)[-1]
        if not tmdb_id.isdigit():
            return []
        kind = MediaKind.SERIES if getattr(item, "kind", None) == MediaKind.SERIES else MediaKind.MOVIE
        path = "tv" if kind == MediaKind.SERIES else "movie"
        data = self._get(f"/{path}/{tmdb_id}/recommendations", {"page": 1})
        records = (data.get("results") or [])[: max(0, int(limit or 0))]
        items = [self._to_item(record, kind, None) for record in records if isinstance(record, dict)]
        if items:
            self.status = f"TMDB recommendations: {len(items)} items"
        return items


class ArchiveOrgProvider(MediaProvider):
    """Exposes public-domain Archive.org items already synced into ``vod_movies``."""

    source_type = SourceType.ARCHIVE
    display_name = "Archive.org · Public domain"
    MAX_ITEMS = 300
    SERIES_WORDS = re.compile(r"\b(series|serier|serie|television|tv|tvshow|season|episode)\b", re.I)

    def __init__(self):
        super().__init__()
        self.db_path = str(Path(__file__).resolve().parent.parent / "iptv.db")

    @staticmethod
    def _looks_like_archive_item(url):
        """Only real Archive.org rows are public domain; local imports are not."""
        raw = str(url or "").strip()
        if not raw:
            return False
        # Windows/UNC/absolute file paths are never an Archive.org item, even
        # if a folder happens to be named "details".
        if re.match(r"^[A-Za-z]:[\\/]", raw) or raw.startswith("\\\\"):
            return False
        candidate = raw if "://" in raw else "https://" + raw
        try:
            parsed = urllib.parse.urlparse(candidate)
            host = (parsed.hostname or "").lower()
        except ValueError:
            return False
        if parsed.scheme not in ("http", "https") or not host:
            return False
        if "/details/" in parsed.path.lower():
            return True
        return host == "archive.org" or host.endswith(".archive.org")

    @classmethod
    def _is_series(cls, row):
        text = f"{row['category'] or ''} {row['title'] or ''}"
        return bool(cls.SERIES_WORDS.search(text))

    def discover(self, source: MediaSource, kind: MediaKind, sort: str = "popular"):
        db_path = Path(self.db_path)
        if not db_path.exists():
            self.status = "No local database yet"
            return []
        order = {
            "new": "id DESC",
            "trending": "id DESC",
            "popular": "id DESC",
            "top": "title COLLATE NOCASE ASC",
        }.get(sort, "id DESC")
        conn = sqlite3.connect(str(db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute(
                f"SELECT id, title, url, category FROM vod_movies ORDER BY {order} LIMIT 600"
            ).fetchall()
        except sqlite3.Error as exc:
            self.status = f"No Archive.org items in local library ({exc})"
            return []
        finally:
            conn.close()
        items = []
        ignored = 0
        for row in rows:
            if not self._looks_like_archive_item(row["url"]):
                ignored += 1
                continue
            series = self._is_series(row)
            if kind is not None and (kind == MediaKind.SERIES) != series:
                continue
            items.append(
                MediaItem(
                    uid=f"archive:{row['id']}",
                    title=row["title"] or "Untitled",
                    kind=MediaKind.SERIES if series else MediaKind.MOVIE,
                    overview="Public-domain / Creative Commons item from Archive.org",
                    playback_url=row["url"] or "",
                    source_type=SourceType.ARCHIVE,
                    source_id=source.id,
                    tags=[t for t in (row["category"] or "").split(";") if t],
                )
            )
            if len(items) >= self.MAX_ITEMS:
                break
        note = f" ({ignored} non-Archive rows ignored)" if ignored else ""
        self.status = f"{len(items)} public-domain items in local library{note}"
        return items


class LocalLibraryProvider(MediaProvider):
    """Scans a folder of videos the user owns."""

    source_type = SourceType.LOCAL
    display_name = "Local library · Your files"
    MAX_ITEMS = 300
    MAX_SCAN = 4000

    def is_configured(self, source: MediaSource):
        config = getattr(source, "config", None) if source else None
        path = config.get("path", "") if isinstance(config, dict) else ""
        return super().is_configured(source) and bool(path) and Path(path).is_dir()

    def discover(self, source: MediaSource, kind: MediaKind, sort: str = "popular"):
        config = getattr(source, "config", None) if source else None
        config = config if isinstance(config, dict) else {}
        path = str(config.get("path") or "")
        item_kind = MediaKind.SERIES if kind == MediaKind.SERIES else MediaKind.MOVIE
        if item_kind == MediaKind.SERIES:
            include_series = str(config.get("include_series", "")).strip().lower() in {
                "1", "true", "yes", "on"
            }
            series_path = str(config.get("series_path") or "").strip()
            if not include_series and not series_path:
                self.status = "No series folder configured"
                return []
            if series_path:
                path = series_path
        root = Path(path)
        if not root.is_dir():
            self.status = "Folder not found"
            return []
        items = []
        try:
            # islice keeps a huge tree from being materialised in memory.
            for file in islice(root.rglob("*"), self.MAX_SCAN):
                if len(items) >= self.MAX_ITEMS:
                    break
                try:
                    if not file.is_file():
                        continue
                except OSError:
                    continue
                if file.suffix.lower() not in VIDEO_EXTENSIONS or file.name.startswith('.'):
                    continue
                items.append(
                    MediaItem(
                        uid=f"local:{file.as_posix()}",
                        title=file.stem.replace("_", " ").replace(".", " "),
                        kind=item_kind,
                        overview=f"Local file · {file.parent}",
                        playback_url=str(file),
                        source_type=SourceType.LOCAL,
                        source_id=source.id,
                        tags=["local"],
                    )
                )
        except OSError as exc:
            self.status = f"Cannot scan folder: {exc}"
            return items
        self.status = f"{len(items)} local {item_kind.value}s"
        return items


class XtreamProvider(MediaProvider):
    """The user's own paid IPTV VOD, via the official Xtream Codes player API.

    Credentials stay in source.config and are only used in requests to the
    configured base_url.  They are never written to status/log messages.
    """

    source_type = SourceType.XTREAM
    display_name = "IPTV provider · Your subscription VOD"
    TIMEOUT = 8
    MAX_ITEMS = 300
    ACTIONS = (
        "get_vod_categories",
        "get_vod_streams",
        "get_series_categories",
        "get_series",
    )

    @staticmethod
    def _base_url(config):
        raw = str((config or {}).get("base_url") or "").strip().rstrip("/")
        parsed = urllib.parse.urlparse(raw)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError("Xtream base_url must be an http(s) URL with a host")
        return raw

    def is_configured(self, source: MediaSource):
        config = getattr(source, "config", None) if source else None
        config = config if isinstance(config, dict) else {}
        try:
            base_url = self._base_url(config)
        except (TypeError, ValueError):
            return False
        return bool(
            base_url
            and super().is_configured(source)
            and str(config.get("username") or "").strip()
            and str(config.get("password") or "")
        )

    @staticmethod
    def _safe_message(exc, username="", password=""):
        """Strip credentials (and credential query params) from error text."""
        text = str(exc)
        for secret in (password, username):
            if secret:
                text = text.replace(secret, "***")
        text = re.sub(
            r"(?i)(username|password)=[^&\s'\"]+",
            r"\1=***",
            text,
        )
        return text[:200]

    def _api(self, base_url, username, password, action):
        query = urllib.parse.urlencode(
            {"username": username, "password": password, "action": action}
        )
        request = urllib.request.Request(
            f"{base_url}/player_api.php?{query}",
            headers={"Accept": "application/json", "User-Agent": "GaGGo420IPTV/1.0"},
        )
        # create_default_context() verifies TLS certificates by default.
        context = ssl.create_default_context()
        with urllib.request.urlopen(request, timeout=self.TIMEOUT, context=context) as response:
            return json.loads(response.read().decode("utf-8", "replace"))

    @staticmethod
    def _records(payload):
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            for key in ("data", "results", "items", "streams", "series"):
                value = payload.get(key)
                if isinstance(value, list):
                    return value
        return []

    def discover(self, source: MediaSource, kind: MediaKind, sort: str = "popular"):
        config = {}
        username = ""
        password = ""
        try:
            raw_config = getattr(source, "config", None) if source else None
            config = raw_config if isinstance(raw_config, dict) else {}
            base_url = self._base_url(config)
            username = str(config.get("username") or "").strip()
            password = str(config.get("password") or "")
            if not username or not password:
                raise ValueError("Xtream credentials missing")

            is_series = kind == MediaKind.SERIES
            category_action = "get_series_categories" if is_series else "get_vod_categories"
            stream_action = "get_series" if is_series else "get_vod_streams"
            payloads = {}
            for action in self.ACTIONS:
                try:
                    payloads[action] = self._api(base_url, username, password, action)
                except Exception:
                    # A provider may not expose the half we are not using; only
                    # fail when the endpoints for the requested kind are down.
                    if action in (category_action, stream_action):
                        raise

            categories = {}
            for category in self._records(payloads.get(category_action)):
                if isinstance(category, dict) and category.get("category_id") is not None:
                    categories[str(category["category_id"])] = str(
                        category.get("category_name") or ""
                    )

            segment = "series" if is_series else "movie"
            items = []
            for record in self._records(payloads.get(stream_action)):
                if len(items) >= self.MAX_ITEMS:
                    break
                if not isinstance(record, dict) or record.get("stream_id") in (None, ""):
                    continue
                stream_id = record["stream_id"]
                container = str(
                    record.get("container") or "mkv"
                ).lstrip(".").strip().lower() or "mkv"
                playback_url = (
                    f"{base_url}/{segment}/{username}/{password}/{stream_id}.{container}"
                )
                year = MediaItem._safe_int(record.get("year"))
                rating_text = str(record.get("rating") or "").split("/")[0].strip()
                rating = MediaItem._safe_float(rating_text)
                category = categories.get(str(record.get("category_id")), "")
                items.append(
                    MediaItem(
                        uid=f"xtream:{getattr(source, 'id', '')}:{segment}:{stream_id}",
                        title=record.get("title") or record.get("name") or "Untitled",
                        kind=MediaKind.SERIES if is_series else MediaKind.MOVIE,
                        year=year,
                        overview=str(record.get("plot") or ""),
                        rating=rating,
                        poster_url=str(record.get("cover") or record.get("poster") or ""),
                        backdrop_url=str(record.get("backdrop_path") or ""),
                        playback_url=playback_url,
                        source_type=SourceType.XTREAM,
                        source_id=getattr(source, "id", "") or "",
                        tags=[t for t in (category, str(record.get("genre") or "")) if t],
                    )
                )
            if sort == "new":
                items.sort(key=lambda i: i.year or 0, reverse=True)
            elif sort == "top":
                items.sort(key=lambda i: i.rating or 0, reverse=True)
            self.status = f"Xtream {segment}: {len(items)} items"
            return items
        except Exception as exc:
            self.status = f"Xtream sync failed: {self._safe_message(exc, username, password)}"
            return []


PROVIDERS = {
    SourceType.TMDB: TmdbMetadataProvider,
    SourceType.ARCHIVE: ArchiveOrgProvider,
    SourceType.LOCAL: LocalLibraryProvider,
    SourceType.XTREAM: XtreamProvider,
}


def provider_for(source_type: SourceType):
    cls = PROVIDERS.get(source_type)
    return cls() if cls else None
