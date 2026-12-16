"""Orchestration layer for the Discover feature."""
import hashlib
import time
from pathlib import Path
from typing import List

from . import settings
from .models import MediaItem, MediaKind, MediaSource, SourceType
from .providers import provider_for
from .store import MediaStore

FEATURE_STATUS = (
    "Discover ready — add an authorised source, then Refresh. "
    "TMDB needs an API key (TMDB_API_KEY or the Sources dialog)."
)

ONLINE_CACHE_LIMIT = 120       # max TMDB rows kept after a live search
REBUILD_TYPES = (SourceType.LOCAL, SourceType.ARCHIVE)


class MediaCatalogService:
    def __init__(self, db_path=None, base_dir=None):
        self.base_dir = base_dir
        self.settings = settings.load(base_dir)
        self.store = MediaStore(db_path)
        self._providers = {}
        self._last_refresh = {}   # (source type, source id) -> epoch seconds

        # Documented sources in media_catalog.json are imported once, on an
        # empty source table. Unknown types are ignored (authorised types only).
        self._import_configured_sources()

        if not self.store.source_count():
            # Start with a source that needs no credentials: public-domain items.
            self.store.save_source(
                MediaSource(
                    id="archive_public_domain",
                    name="Archive.org · Public domain",
                    type=SourceType.ARCHIVE,
                    enabled=True,
                )
            )
        if self.tmdb_key_configured() and not any(
            s.type == SourceType.TMDB for s in self.sources()
        ):
            self.store.save_source(
                MediaSource(
                    id="tmdb_default",
                    name="TMDB · Metadata",
                    type=SourceType.TMDB,
                    enabled=True,
                    # No hardcoded region: the provider falls back to the app's
                    # watch_region setting (SE by default).
                    config={},
                )
            )

    # ----- configuration -----
    @staticmethod
    def _as_bool(value, default=True):
        if value is None:
            return default
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        return bool(value)

    def _import_configured_sources(self) -> int:
        if self.store.source_count():
            return 0
        imported = 0
        for entry in self.settings.get("sources") or []:
            if not isinstance(entry, dict):
                continue
            try:
                source_type = SourceType(str(entry.get("type") or ""))
            except ValueError:
                continue
            raw_config = entry.get("config")
            config = raw_config if isinstance(raw_config, dict) else {}
            clean_config = {str(k): str(v) for k, v in config.items() if v is not None}
            self.add_source(
                MediaSource(
                    id=str(entry.get("id") or f"config_{source_type.value}_{imported + 1}"),
                    name=str(entry.get("name") or source_type.value),
                    type=source_type,
                    enabled=self._as_bool(entry.get("enabled"), True),
                    config=clean_config,
                )
            )
            imported += 1
        return imported

    def _cache_ttl_seconds(self) -> float:
        try:
            hours = float(self.settings.get("cache_ttl_hours", 6))
        except (TypeError, ValueError):
            hours = 6.0
        return max(0.0, hours) * 3600.0

    def provider(self, source_type: SourceType):
        if source_type not in self._providers:
            instance = provider_for(source_type)
            if instance is not None and hasattr(instance, "db_path"):
                instance.db_path = self.store.db_path
            self._providers[source_type] = instance
        return self._providers[source_type]

    def set_tmdb_key(self, key: str):
        value = settings.set_tmdb_key(key, self.base_dir)
        self.settings = settings.load(self.base_dir)
        # A new key must be used immediately, also when the cached provider was
        # refreshed recently (TTL state is invalidated for TMDB as well).
        self._providers.pop(SourceType.TMDB, None)
        for cache_key in [k for k in self._last_refresh if k[0] == SourceType.TMDB]:
            self._last_refresh.pop(cache_key, None)
        return value

    def tmdb_key_configured(self) -> bool:
        return bool(settings.tmdb_api_key(self.settings, self.base_dir))

    # ----- sources -----
    def sources(self) -> List[MediaSource]:
        return self.store.list_sources()

    def add_source(self, source: MediaSource):
        self.store.save_source(source)
        return source

    def remove_source(self, source_id: str):
        self.store.remove_source(source_id)

    def toggle_source(self, source_id: str, enabled: bool):
        for source in self.sources():
            if source.id == source_id:
                source.enabled = bool(enabled)
                self.store.save_source(source)
                return source
        return None

    # ----- catalogue -----
    def discover(self, kind=None, query="", limit=300, sort="top") -> List[MediaItem]:
        return self.store.list_items(kind=kind, query=query, limit=limit, sort=sort)

    def search(self, query: str, limit=300, sort="top") -> List[MediaItem]:
        return self.store.list_items(query=query, limit=limit, sort=sort)

    def search_online(self, query: str) -> List[MediaItem]:
        """Search TMDB live when configured; results are cached locally.

        Returns an empty list when no TMDB source/key is available, so callers
        can simply fall back to the local catalog.
        """
        if not query or not query.strip():
            return []
        if not self.tmdb_key_configured():
            return []
        tmdb_sources = [
            s for s in self.sources()
            if s.type == SourceType.TMDB and s.enabled
        ]
        if not tmdb_sources:
            return []
        provider = self.provider(SourceType.TMDB)
        if not provider or not hasattr(provider, "search"):
            return []
        items = []
        for source in tmdb_sources:
            try:
                found = provider.search(source, query.strip()) or []
            except Exception as exc:
                provider.status = f"Search failed: {exc}"
                continue
            items.extend(found)
        if items:
            self.store.upsert_items(items)
            self._prune_online()
        return items

    def _prune_online(self):
        """Bound the TMDB live-search cache so it cannot grow without limit."""
        try:
            self.store.prune_items(SourceType.TMDB, ONLINE_CACHE_LIMIT)
        except Exception:
            # Pruning is housekeeping; it must never break a live search.
            pass

    @staticmethod
    def _looks_like_image(data: bytes) -> bool:
        return (
            data.startswith(b'\xff\xd8\xff')
            or data.startswith(b'\x89PNG\r\n\x1a\n')
            or data.startswith((b'GIF87a', b'GIF89a'))
            or (len(data) > 12 and data[4:8] == b'ftyp')
        )

    def poster_path(self, item: MediaItem) -> str:
        """Return a cached local poster file path, downloading once if needed."""
        if not item.poster_url:
            return ""
        root = Path(self.base_dir or Path(__file__).resolve().parent.parent) / "media_cache" / "posters"
        root.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha1(item.poster_url.encode("utf-8")).hexdigest()[:20]
        target = root / f"{digest}.jpg"
        if target.exists() and target.stat().st_size > 0:
            return str(target)
        try:
            import urllib.request
            req = urllib.request.Request(
                item.poster_url, headers={"User-Agent": "GaGGo420IPTV/1.0"}
            )
            with urllib.request.urlopen(req, timeout=8) as response:
                data = response.read(2 * 1024 * 1024)
            if data and self._looks_like_image(data):
                target.write_bytes(data)
                return str(target)
        except Exception:
            pass
        return ""

    def refresh(self, kind=MediaKind.MOVIE, sort="popular", local_only=False) -> int:
        """Pull from configured authorised providers into the local catalog.

        Results are collected first.  LOCAL/ARCHIVE rows are only replaced
        after their provider returned successfully, so a failed/locked source
        can never empty an existing catalog.  The returned count is the number
        of items upserted (the ``discover_refreshed`` signal semantics).
        """
        self.settings = settings.load(self.base_dir)
        total = 0
        kinds = [MediaKind.MOVIE, MediaKind.SERIES] if kind is None else [kind]
        ttl = self._cache_ttl_seconds()
        now = time.time()
        # source_type -> {"items": [...], "ok": n, "failed": n}
        collected_by_type = {}

        for source in self.sources():
            if not source.enabled:
                continue
            if local_only and source.type not in (SourceType.ARCHIVE, SourceType.LOCAL):
                continue
            cache_key = (source.type, source.id)
            if ttl > 0:
                last = self._last_refresh.get(cache_key)
                try:
                    fresh = last is not None and (now - float(last)) < ttl
                except (TypeError, ValueError):
                    fresh = False
                if fresh:
                    continue

            provider = self.provider(source.type)
            if not provider or not provider.is_configured(source):
                continue
            items = []
            successes = 0
            failures = 0
            for media_kind in kinds:
                try:
                    found = provider.discover(source, media_kind, sort) or []
                except Exception as exc:
                    provider.status = f"Failed: {exc}"
                    failures += 1
                    continue
                items.extend(found)
                successes += 1

            bucket = collected_by_type.setdefault(
                source.type, {"items": [], "ok": 0, "failed": 0}
            )
            if successes:
                bucket["items"].extend(items)
                bucket["ok"] += 1
                self._last_refresh[cache_key] = now
            if failures:
                bucket["failed"] += 1

        # Only now replace rows — and only for provider types that succeeded.
        for source_type, bucket in collected_by_type.items():
            if not bucket["ok"]:
                continue
            if bucket["failed"]:
                # A sibling source failed: keep its rows, just add fresh items.
                total += self.store.upsert_items(bucket["items"])
                continue
            if source_type in REBUILD_TYPES:
                self.store.clear_items(source_type)
            total += self.store.upsert_items(bucket["items"])
        return total

    # ----- saved / watchlist -----
    def saved_uids(self):
        return self.store.saved_uids()

    def toggle_saved(self, item: MediaItem) -> bool:
        return self.store.toggle_saved(item)

    # ----- on-demand extras -----
    def trailer_url(self, item: MediaItem) -> str:
        if item.trailer_url:
            return item.trailer_url
        provider = self.provider(item.source_type)
        if item.source_type == SourceType.TMDB and provider and hasattr(provider, "trailer"):
            source = next((s for s in self.sources() if s.id == item.source_id), None)
            url = provider.trailer(item, source) or ""
            if url:
                self.store.update_links(item.uid, trailer_url=url)
                item.trailer_url = url
            return url
        return ""

    def watch_url(self, item: MediaItem) -> str:
        if item.watch_url:
            return item.watch_url
        provider = self.provider(item.source_type)
        if item.source_type == SourceType.TMDB and provider and hasattr(provider, "watch_link"):
            source = next((s for s in self.sources() if s.id == item.source_id), None)
            url = provider.watch_link(item, source) or ""
            if url:
                self.store.update_links(item.uid, watch_url=url)
                item.watch_url = url
            return url
        return ""

    def recommendations(self, item: MediaItem, limit=8) -> List[MediaItem]:
        """Similar titles from TMDB (metadata only). Never raises."""
        try:
            provider = self._providers.get(SourceType.TMDB)
            if provider is None:
                if not self.tmdb_key_configured():
                    return []
                provider = self.provider(SourceType.TMDB)
            if not provider or not hasattr(provider, "recommendations"):
                return []
            return provider.recommendations(item, limit) or []
        except Exception:
            return []

    def provider_status(self) -> str:
        parts = []
        total = self.store.count_items()
        for source in self.sources():
            provider = self.provider(source.type)
            if not provider:
                continue
            if provider.source_type == SourceType.TMDB and not self.tmdb_key_configured():
                parts.append(f"{source.name}: needs TMDB API key")
                continue
            state = "ready" if provider.is_configured(source) else "needs setup"
            parts.append(f"{source.name}: {state} — {provider.status}")
        summary = f"🌿 {total:,} titles in local catalog"
        return summary + ("  |  " + " | ".join(parts) if parts else "  |  " + FEATURE_STATUS)
