"""Data models for the upcoming movies/series Discover feature."""
from dataclasses import asdict, dataclass, field, fields
from enum import Enum
from typing import Dict, List, Optional
import zlib


class MediaKind(str, Enum):
    MOVIE = "movie"
    SERIES = "series"


class SourceType(str, Enum):
    """Only authorised source categories are represented here."""

    TMDB = "tmdb_metadata"       # licensed metadata + trailers, no streams
    ARCHIVE = "archive_org"      # public-domain / Creative Commons catalogue
    LOCAL = "local_folder"       # files the user owns
    XTREAM = "xtream_vod"        # the user's own paid IPTV subscription


@dataclass
class MediaItem:
    uid: str
    title: str
    kind: MediaKind = MediaKind.MOVIE
    year: Optional[int] = None
    overview: str = ""
    rating: Optional[float] = None
    poster_url: str = ""
    backdrop_url: str = ""
    trailer_url: str = ""
    watch_url: str = ""          # link to a legal viewing option
    playback_url: str = ""       # direct URL/path ONLY from an authorised source
    source_type: SourceType = SourceType.TMDB
    source_id: str = ""
    tags: List[str] = field(default_factory=list)

    def to_channel(self):
        """Return a player-ready dict, or None when no authorised stream exists.

        A metadata-only item (e.g. a TMDB result) is never playable here.  The
        user must either pick a legal watch link or configure an authorised
        source that supplies a real playback URL.
        """
        if not self.playback_url:
            return None
        # A numeric id lets the existing dead_url / failover code treat local
        # and archive items like ordinary channels.  zlib.crc32 is deterministic
        # across processes (unlike hash() for strings), so the id stays stable.
        channel_id = zlib.crc32(str(self.uid).encode("utf-8", "replace")) & 0x7FFFFFFF
        try:
            source_type = (
                self.source_type
                if isinstance(self.source_type, SourceType)
                else SourceType(self.source_type)
            )
        except (TypeError, ValueError):
            source_type = SourceType.LOCAL
        return {
            "id": channel_id,
            "name": self.title,
            "url": self.playback_url,
            "group_name": f"Discover · {source_type.value}",
            "backup_urls": [],
        }

    def to_row(self):
        data = asdict(self)
        data["kind"] = self.kind.value if isinstance(self.kind, MediaKind) else self.kind
        data["source_type"] = (
            self.source_type.value
            if isinstance(self.source_type, SourceType)
            else self.source_type
        )
        data["tags"] = ",".join(self.tags)
        return data

    @staticmethod
    def _safe_int(value):
        if value is None or value == "":
            return None
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _safe_float(value):
        if value is None or value == "":
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @classmethod
    def from_row(cls, row):
        """Build an item from a DB row, tolerating malformed legacy values."""
        values = dict(row or {})
        try:
            values["kind"] = MediaKind(values.get("kind") or MediaKind.MOVIE.value)
        except (TypeError, ValueError):
            values["kind"] = MediaKind.MOVIE
        try:
            values["source_type"] = SourceType(
                values.get("source_type") or SourceType.LOCAL.value
            )
        except (TypeError, ValueError):
            values["source_type"] = SourceType.LOCAL
        values["year"] = cls._safe_int(values.get("year"))
        values["rating"] = cls._safe_float(values.get("rating"))
        tags = values.get("tags") or ""
        values["tags"] = [t.strip() for t in str(tags).split(",") if t.strip()]
        allowed = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in values.items() if k in allowed})


@dataclass
class MediaSource:
    """A user-configured source. Credentials are stored locally, never in code."""

    id: str
    name: str
    type: SourceType
    enabled: bool = True
    config: Dict[str, str] = field(default_factory=dict)

    def to_row(self):
        import json

        return {
            "id": self.id,
            "name": self.name,
            "type": self.type.value if isinstance(self.type, SourceType) else self.type,
            "enabled": 1 if self.enabled else 0,
            "config": json.dumps(self.config, ensure_ascii=False),
        }
