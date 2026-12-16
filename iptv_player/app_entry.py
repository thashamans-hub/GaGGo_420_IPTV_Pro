import sys, sqlite3, threading

_orig_connect = sqlite3.connect
_db_mutex = threading.RLock()

def _safe_connect(*args, **kwargs):
    kwargs['timeout'] = 60.0
    kwargs['check_same_thread'] = False
    kwargs['isolation_level'] = None
    with _db_mutex:
        conn = _orig_connect(*args, **kwargs)
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('PRAGMA synchronous=NORMAL')
        conn.execute('PRAGMA busy_timeout=60000')
        return conn

sqlite3.connect = _safe_connect

from gui_complete import main

if __name__ == '__main__':
    main()
