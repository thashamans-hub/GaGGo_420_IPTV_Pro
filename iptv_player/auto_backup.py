"""Small, local, daily database snapshots for GaGGo 420 IPTV Pro (V10).

Uses SQLite's online backup API (safe while the app is running), stores a
compressed copy under ``backups/`` and keeps only a handful of generations.
V10 verifies both the copied database and the ZIP *before* the snapshot is
published and the daily stamp is written — a corrupt copy can no longer become
the newest "good" backup and suppress retries for 24 h.
Nothing leaves the machine and no credentials are ever included.
"""
import os
import sqlite3
import tempfile
import time
import zipfile

DB_PATH = 'iptv.db'
BACKUP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'backups')
PREFIX = 'gaggo420_auto_'
KEEP = 7
INTERVAL = 24 * 3600


def _log(kind, message, detail=''):
    """Best-effort local logging; backup must never crash because of logging."""
    try:
        import activity_log
        activity_log.log(kind, message, detail)
    except Exception:
        pass
    try:
        import error_guard
        error_guard.log_event(message, detail)
    except Exception:
        pass


def _verify_db(path):
    """True only when SQLite itself says the copied DB is healthy."""
    conn = None
    try:
        conn = sqlite3.connect(path, timeout=30.0)
        row = conn.execute('PRAGMA quick_check').fetchone()
        return bool(row and str(row[0]).lower() == 'ok')
    except sqlite3.Error:
        return False
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _stamp_path(backup_dir):
    return os.path.join(backup_dir, 'last_auto_backup.txt')


def _last_run(backup_dir):
    try:
        with open(_stamp_path(backup_dir), 'r', encoding='ascii') as fh:
            return float(fh.read().strip())
    except (OSError, ValueError):
        return 0.0


def _write_stamp(backup_dir, now):
    try:
        path = _stamp_path(backup_dir)
        fd, tmp = tempfile.mkstemp(prefix='stamp_', suffix='.tmp', dir=backup_dir)
        try:
            with os.fdopen(fd, 'w', encoding='ascii') as fh:
                fh.write(str(float(now)))
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    except OSError:
        pass


def _rotate(backup_dir, keep=KEEP):
    try:
        names = sorted((n for n in os.listdir(backup_dir)
                        if n.startswith(PREFIX) and n.endswith('.zip')), reverse=True)
        for name in names[max(0, int(keep)):]:
            try:
                os.remove(os.path.join(backup_dir, name))
            except OSError:
                pass
    except OSError:
        pass


def maybe_backup(db_path=DB_PATH, interval=INTERVAL, backup_dir=BACKUP_DIR, now=None):
    """Create at most one snapshot per interval. Returns its path or ``None``."""
    now = float(now if now is not None else time.time())
    if now - _last_run(backup_dir) < max(60, int(interval)):
        return None
    if not os.path.isfile(db_path):
        return None
    try:
        os.makedirs(backup_dir, exist_ok=True)
    except OSError:
        return None
    stamp = time.strftime('%Y%m%d_%H%M%S', time.localtime(now))
    target = os.path.join(backup_dir, f'{PREFIX}{stamp}.zip')
    fd, tmp_db = tempfile.mkstemp(prefix='autodb_', suffix='.sqlite', dir=backup_dir)
    os.close(fd)
    src = dst = None
    try:
        src = sqlite3.connect(db_path, timeout=30.0)
        dst = sqlite3.connect(tmp_db)
        src.backup(dst)
        dst.commit()
        # V10: a copy that fails SQLite's own check is not a backup.
        if not _verify_db(tmp_db):
            raise sqlite3.DatabaseError('quick_check failed on backup copy')
        src.close(); src = None
        dst.close(); dst = None
        tmp_zip = target + '.tmp'
        with zipfile.ZipFile(tmp_zip, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.write(tmp_db, arcname='iptv.db')
        # V10: verify the archive before publishing it or stamping the run.
        with zipfile.ZipFile(tmp_zip) as check:
            if check.testzip() is not None or 'iptv.db' not in check.namelist():
                raise zipfile.BadZipFile('backup archive failed verification')
        os.replace(tmp_zip, target)
        _write_stamp(backup_dir, now)
        _rotate(backup_dir)
        _log('backup', f'Automatisk backup verifierad · {os.path.basename(target)}')
        return target
    except (OSError, sqlite3.Error, zipfile.BadZipFile) as exc:
        _log('warn', f'Automatisk backup misslyckades · {exc}')
        try:
            if os.path.exists(target + '.tmp'):
                os.remove(target + '.tmp')
        except OSError:
            pass
        return None
    finally:
        for conn in (src, dst):
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
        try:
            if os.path.exists(tmp_db):
                os.remove(tmp_db)
        except OSError:
            pass
