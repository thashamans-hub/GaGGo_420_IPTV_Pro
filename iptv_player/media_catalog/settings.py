"""Local configuration for the media catalog.

The file ``media_catalog.json`` lives next to the app and is never committed.
Environment variables override the API key so it can be kept out of the file:

    set TMDB_API_KEY=your_key_here
"""
import json
import os
from pathlib import Path

CONFIG_NAME = "media_catalog.json"

DEFAULTS = {
    "enabled": False,
    "tmdb_api_key": "",
    "sources": [],
    "cache_ttl_hours": 6,
}


def config_path(base_dir=None):
    base = Path(base_dir) if base_dir else Path(__file__).resolve().parent.parent
    return base / CONFIG_NAME


def _normalised(data=None):
    """Fill missing/invalid values with the documented defaults."""
    result = dict(DEFAULTS)
    if isinstance(data, dict):
        result.update(data)
    result["enabled"] = bool(result.get("enabled", DEFAULTS["enabled"]))
    try:
        ttl = int(result.get("cache_ttl_hours", DEFAULTS["cache_ttl_hours"]))
    except (TypeError, ValueError):
        ttl = DEFAULTS["cache_ttl_hours"]
    result["cache_ttl_hours"] = max(0, ttl)
    sources = result.get("sources")
    result["sources"] = [s for s in sources if isinstance(s, dict)] if isinstance(sources, (list, tuple)) else []
    result["tmdb_api_key"] = str(result.get("tmdb_api_key") or "")
    return result


def _vault():
    """V11: DPAPI-backed secret storage with a safe legacy fallback."""
    try:
        import credential_vault
        return credential_vault if credential_vault.available() else None
    except Exception:
        return None


def _base_dir(base_dir=None):
    return Path(base_dir) if base_dir else Path(__file__).resolve().parent.parent


def load(base_dir=None):
    path = config_path(base_dir)
    data = dict(DEFAULTS)
    if path.exists():
        try:
            with path.open("r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                data.update(loaded)
        except (OSError, ValueError):
            pass
    return _normalised(data)


def save(data, base_dir=None):
    """Write via a temporary file and os.replace so readers never see a partial file."""
    path = config_path(base_dir)
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tmp.open("w", encoding="utf-8") as fh:
            json.dump(_normalised(data), fh, indent=2, ensure_ascii=False)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(str(tmp), str(path))
        return path
    except OSError:
        # Never leave a stray .tmp behind; the caller still gets the error so a
        # failed settings save is not silently reported as successful.
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        raise


def set_tmdb_key(key, base_dir=None):
    """Persist the TMDB key encrypted when DPAPI is available (V11)."""
    value = (key or "").strip()
    data = load(base_dir)
    vault = _vault()
    if vault:
        vpath = vault.vault_path(_base_dir(base_dir))
        if value:
            if vault.write_secret(vpath, 'tmdb_api_key', value, 'tmdb'):
                # Keep the key out of the portable plaintext config entirely.
                data["tmdb_api_key"] = ''
                save(data, base_dir)
                return value
        else:
            # Clearing the field must really clear it — otherwise the old key
            # would still be served from the vault on the next lookup.
            vault.delete_secret(vpath, 'tmdb_api_key', 'tmdb')
    data["tmdb_api_key"] = value
    save(data, base_dir)
    return value


def tmdb_api_key(settings=None, base_dir=None):
    """Environment wins, then the encrypted vault, then legacy plaintext."""
    env_key = os.environ.get("TMDB_API_KEY", "").strip()
    if env_key:
        return env_key
    vault = _vault()
    if vault:
        vpath = vault.vault_path(_base_dir(base_dir))
        stored = vault.read_secret(vpath, 'tmdb_api_key', 'tmdb')
        if stored:
            return stored
    return str((settings or load(base_dir)).get("tmdb_api_key", "")).strip()
