"""SQLite storage for the media catalog (shares the app's iptv.db)."""
import json
import sqlite3
from pathlib import Path
from typing import Iterable, List, Optional

from .models import MediaItem, MediaSource, SourceType

DEFAULT_DB = Path(__file__).resolve().parent.parent / "iptv.db"

# V11: credentials and Xtream playback URLs never sit in the database as plain
# text. They are DPAPI-wrapped with purpose-bound entropy and only unwrapped in
# memory for the current Windows user. The prefix marks encrypted values so
# legacy plaintext rows keep working (and are rewritten on the next refresh).
_ENC_PREFIX = 'enc:v1:'
_SOURCE_SECRETS = ('username', 'password', 'api_key', 'token')


def _vault():
    try:
        import credential_vault
        return credential_vault if credential_vault.available() else None
    except Exception:
        return None


def _encode_secret(value, purpose):
    text = str(value or '')
    if not text:
        return ''
    vault = _vault()
    if vault:
        token = vault.protect(text, purpose)
        if token:
            return _ENC_PREFIX + token
    return text


def _decode_secret(value, purpose):
    text = str(value or '')
    if not text.startswith(_ENC_PREFIX):
        return text  # legacy plaintext row
    vault = _vault()
    return vault.unprotect(text[len(_ENC_PREFIX):], purpose) if vault else ''


def encode_source_config(config, source_id):
    """Serialise a source config with all credential fields encrypted."""
    data = dict(config or {})
    for key in _SOURCE_SECRETS:
        if data.get(key):
            data[key] = _encode_secret(data[key], f'xtream:{source_id}:{key}')
    return json.dumps(data, ensure_ascii=False)


def decode_source_config(raw, source_id):
    """Load a source config, decrypting credentials for in-memory use only."""
    try:
        data = json.loads(raw or '{}')
    except (TypeError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    for key in _SOURCE_SECRETS:
        if data.get(key):
            data[key] = _decode_secret(data[key], f'xtream:{source_id}:{key}')
    return data

SCHEMA = """
CREATE TABLE IF NOT EXISTS media_items (
    uid          TEXT PRIMARY KEY,
    kind         TEXT NOT NULL DEFAULT 'movie',
    title        TEXT NOT NULL,
    year         INTEGER,
    overview     TEXT,
    rating       REAL,
    poster_url   TEXT,
    backdrop_url TEXT,
    trailer_url  TEXT,
    watch_url    TEXT,
    playback_url TEXT,
    source_type  TEXT,
    source_id    TEXT,
    tags         TEXT,
    updated_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_media_items_kind ON media_items(kind);
CREATE INDEX IF NOT EXISTS idx_media_items_source ON media_items(source_type);

CREATE TABLE IF NOT EXISTS media_sources (
    id      TEXT PRIMARY KEY,
    name    TEXT NOT NULL,
    type    TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    config  TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS media_saved (
    uid      TEXT PRIMARY KEY,
    title    TEXT NOT NULL,
    kind     TEXT NOT NULL,
    saved_at TEXT
);
"""


class MediaStore:
    def __init__(self, db_path=None):
        self.db_path = str(db_path or DEFAULT_DB)
        self.ensure_schema()

    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row
        return conn

    def ensure_schema(self):
        conn = self._connect()
        try:
            conn.executescript(SCHEMA)
            conn.commit()
        finally:
            conn.close()

    # ---------- items ----------
    def upsert_items(self, items: Iterable[MediaItem]) -> int:
        from datetime import datetime

        rows = []
        for item in items:
            data = item.to_row()
            # V11: an Xtream playback URL carries user:pass in its path. Wrap it
            # before it reaches SQLite; every read unwraps it in memory.
            if data.get("playback_url"):
                data["playback_url"] = _encode_secret(
                    data["playback_url"], 'playback_url')
            data["updated_at"] = datetime.now().isoformat(timespec="seconds")
            rows.append(
                (
                    data["uid"], data["kind"], data["title"], data["year"],
                    data["overview"], data["rating"], data["poster_url"],
                    data["backdrop_url"], data["trailer_url"], data["watch_url"],
                    data["playback_url"], data["source_type"], data["source_id"],
                    data["tags"], data["updated_at"],
                )
            )
        if not rows:
            return 0
        conn = self._connect()
        try:
            conn.executemany(
                """INSERT INTO media_items
                   (uid, kind, title, year, overview, rating, poster_url,
                    backdrop_url, trailer_url, watch_url, playback_url,
                    source_type, source_id, tags, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(uid) DO UPDATE SET
                    title=excluded.title, kind=excluded.kind, year=excluded.year,
                    overview=excluded.overview, rating=excluded.rating,
                    poster_url=excluded.poster_url, backdrop_url=excluded.backdrop_url,
                    trailer_url=excluded.trailer_url, watch_url=excluded.watch_url,
                    playback_url=excluded.playback_url, source_type=excluded.source_type,
                    source_id=excluded.source_id, tags=excluded.tags,
                    updated_at=excluded.updated_at""",
                rows,
            )
            conn.commit()
            return len(rows)
        finally:
            conn.close()

    def list_items(self, kind=None, query="", limit=300, sort="top") -> List[MediaItem]:
        sql = "SELECT * FROM media_items WHERE 1=1"
        params = []
        if kind:
            sql += " AND kind = ?"
            params.append(str(kind.value if hasattr(kind, "value") else kind))
        if query:
            sql += " AND (LOWER(title) LIKE ? OR LOWER(overview) LIKE ?)"
            like = f"%{query.lower()}%"
            params.extend((like, like))
        order = {
            "trending": "updated_at DESC, COALESCE(rating, 0) DESC",
            "new": "year DESC, title ASC",
            "top": "COALESCE(rating, 0) DESC, title ASC",
        }.get(sort, "COALESCE(rating, 0) DESC, title ASC")
        sql += f" ORDER BY {order} LIMIT ?"
        params.append(int(limit))
        conn = self._connect()
        try:
            items = [MediaItem.from_row(r) for r in conn.execute(sql, params)]
            for item in items:
                if item.playback_url:
                    item.playback_url = _decode_secret(
                        item.playback_url, 'playback_url')
            return items
        finally:
            conn.close()

    def count_items(self) -> int:
        conn = self._connect()
        try:
            return int(conn.execute("SELECT COUNT(*) FROM media_items").fetchone()[0])
        finally:
            conn.close()

    def clear_items(self, source_type=None):
        conn = self._connect()
        try:
            if source_type:
                value = source_type.value if hasattr(source_type, "value") else source_type
                conn.execute("DELETE FROM media_items WHERE source_type = ?", (value,))
            else:
                conn.execute("DELETE FROM media_items")
            conn.commit()
        finally:
            conn.close()

    def prune_items(self, source_type, keep, exclude_saved=True):
        """Keep only the ``keep`` newest rows of a source type.

        Used to bound the TMDB live-search cache.  Saved/watchlist rows are
        never removed.  Returns the number of deleted rows.
        """
        keep = max(0, int(keep or 0))
        value = source_type.value if hasattr(source_type, "value") else source_type
        conn = self._connect()
        try:
            rows = conn.execute(
                """SELECT uid FROM media_items
                   WHERE source_type = ?
                   ORDER BY updated_at DESC, rowid DESC
                   LIMIT -1 OFFSET ?""",
                (value, keep),
            ).fetchall()
            stale = [row[0] for row in rows]
            if exclude_saved and stale:
                saved = {row[0] for row in conn.execute("SELECT uid FROM media_saved")}
                stale = [uid for uid in stale if uid not in saved]
            if not stale:
                return 0
            conn.executemany("DELETE FROM media_items WHERE uid = ?", [(uid,) for uid in stale])
            conn.commit()
            return len(stale)
        finally:
            conn.close()

    def update_links(self, uid, trailer_url=None, watch_url=None):
        """Cache on-demand links so they only need fetching once."""
        sets, params = [], []
        if trailer_url:
            sets.append("trailer_url = ?"); params.append(trailer_url)
        if watch_url:
            sets.append("watch_url = ?"); params.append(watch_url)
        if not sets:
            return
        params.append(uid)
        conn = self._connect()
        try:
            conn.execute(f"UPDATE media_items SET {', '.join(sets)} WHERE uid = ?", params)
            conn.commit()
        finally:
            conn.close()

    # ---------- saved / watchlist ----------
    def saved_uids(self):
        conn = self._connect()
        try:
            return {row[0] for row in conn.execute("SELECT uid FROM media_saved")}
        finally:
            conn.close()

    def toggle_saved(self, item: MediaItem) -> bool:
        from datetime import datetime

        conn = self._connect()
        try:
            exists = conn.execute("SELECT 1 FROM media_saved WHERE uid = ?", (item.uid,)).fetchone()
            if exists:
                conn.execute("DELETE FROM media_saved WHERE uid = ?", (item.uid,))
                saved = False
            else:
                conn.execute(
                    "INSERT INTO media_saved (uid, title, kind, saved_at) VALUES (?, ?, ?, ?)",
                    (item.uid, item.title,
                     item.kind.value if hasattr(item.kind, "value") else str(item.kind),
                     datetime.now().isoformat(timespec="seconds")),
                )
                saved = True
            conn.commit()
            return saved
        finally:
            conn.close()

    # ---------- sources ----------
    def list_sources(self) -> List[MediaSource]:
        conn = self._connect()
        try:
            result = []
            migrate = []
            for row in conn.execute("SELECT * FROM media_sources ORDER BY rowid"):
                raw_config = str(row["config"] or '')
                config = decode_source_config(raw_config, row["id"])
                # Legacy rows written before V11 are silently upgraded on read.
                # Test the *stored* value: decoded secrets are plaintext again.
                try:
                    stored = json.loads(raw_config or '{}')
                except (TypeError, ValueError):
                    stored = {}
                if _vault() and isinstance(stored, dict) and any(
                        stored.get(k) and not str(stored[k]).startswith(_ENC_PREFIX)
                        for k in _SOURCE_SECRETS):
                    migrate.append(row["id"])
                try:
                    source_type = SourceType(row["type"])
                except ValueError:
                    continue
                result.append(
                    MediaSource(
                        id=row["id"], name=row["name"],
                        type=source_type, enabled=bool(row["enabled"]),
                        config=config,
                    )
                )
            for source in result:
                if source.id in migrate:
                    self.save_source(source)
            return result
        finally:
            conn.close()

    def save_source(self, source: MediaSource):
        conn = self._connect()
        try:
            data = source.to_row()
            data["config"] = encode_source_config(source.config, source.id)
            conn.execute(
                """INSERT INTO media_sources (id, name, type, enabled, config)
                   VALUES (:id, :name, :type, :enabled, :config)
                   ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name, type=excluded.type,
                    enabled=excluded.enabled, config=excluded.config""",
                data,
            )
            conn.commit()
        finally:
            conn.close()

    def remove_source(self, source_id: str):
        conn = self._connect()
        try:
            conn.execute("DELETE FROM media_sources WHERE id = ?", (source_id,))
            conn.commit()
        finally:
            conn.close()

    def source_count(self) -> int:
        conn = self._connect()
        try:
            return int(conn.execute("SELECT COUNT(*) FROM media_sources").fetchone()[0])
        finally:
            conn.close()
