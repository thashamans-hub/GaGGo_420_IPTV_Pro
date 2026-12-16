"""Recording library housekeeping for GaGGo 420 IPTV Pro (V7).

Local-only: manages the .ts files the player already writes. Cleanup *moves*
old recordings into a local .trash folder instead of deleting them, so nothing
is lost irreversibly and a later version can add an undo action.
"""
import json
import os
import shutil
import time

VIDEO_EXT = ('.ts', '.mp4', '.mkv', '.webm')
TRASH_NAME = '.trash'


def recordings_dir():
    path = os.path.expanduser(os.path.join('~', 'Videos', 'IPTV_Recordings'))
    os.makedirs(path, exist_ok=True)
    return path


def trash_dir():
    path = os.path.join(recordings_dir(), TRASH_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def list_recordings(limit=500):
    result = []
    try:
        for name in os.listdir(recordings_dir()):
            path = os.path.join(recordings_dir(), name)
            if not os.path.isfile(path) or not name.lower().endswith(VIDEO_EXT):
                continue
            stat = os.stat(path)
            result.append({
                'name': name, 'path': path, 'size': int(stat.st_size),
                'mtime': float(stat.st_mtime),
                'when': time.strftime('%Y-%m-%d %H:%M', time.localtime(stat.st_mtime)),
                'meta': read_metadata(path),
            })
    except OSError:
        pass
    result.sort(key=lambda item: item['mtime'], reverse=True)
    return result[:max(0, int(limit))]


def total_bytes():
    return sum(item['size'] for item in list_recordings(limit=100000))


def metadata_path(video_path):
    return os.path.splitext(video_path)[0] + '.json'


def read_metadata(video_path):
    path = metadata_path(video_path)
    if not os.path.isfile(path) or os.path.getsize(path) > 65536:
        return {}
    try:
        with open(path, 'r', encoding='utf-8') as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_metadata(video_path, channel='', title='', start=0, stop=0):
    meta = {
        'channel': str(channel or ''), 'title': str(title or ''),
        'start': float(start or 0), 'stop': float(stop or 0),
        'saved_at': time.time(),
    }
    try:
        with open(metadata_path(video_path), 'w', encoding='utf-8') as fh:
            json.dump(meta, fh, ensure_ascii=False, indent=2)
        return True
    except OSError:
        return False


def cleanup(max_gb=20.0, keep_min=4):
    """Move oldest recordings to .trash until the library fits the quota.

    Returns the list of moved item names.
    """
    try:
        budget = max(0.1, float(max_gb)) * 1024 ** 3
    except (TypeError, ValueError):
        budget = 20.0 * 1024 ** 3
    items = list_recordings(limit=100000)
    used = sum(item['size'] for item in items)
    keep = max(0, int(keep_min))
    moved = []
    for item in reversed(items):
        if used <= budget or len(items) - len(moved) <= keep:
            break
        try:
            target = os.path.join(trash_dir(), item['name'])
            if os.path.exists(target):
                target = os.path.join(trash_dir(),
                                      f'{int(time.time())}_{item["name"]}')
            shutil.move(item['path'], target)
            side = metadata_path(item['path'])
            if os.path.isfile(side):
                shutil.move(side, metadata_path(target))
            used -= item['size']
            moved.append(item['name'])
        except OSError:
            continue
    return moved


def trashed():
    result = []
    try:
        for name in os.listdir(trash_dir()):
            path = os.path.join(trash_dir(), name)
            if os.path.isfile(path) and name.lower().endswith(VIDEO_EXT):
                stat = os.stat(path)
                result.append({'name': name, 'path': path,
                               'mtime': float(stat.st_mtime)})
    except OSError:
        pass
    result.sort(key=lambda item: item['mtime'], reverse=True)
    return result


def trash(path):
    """Move a recording to .trash without ever overwriting an older trashed file.

    V11: the previous direct ``os.replace`` silently destroyed an existing
    trash entry with the same filename. Returns the stored name, or ''.
    """
    source = os.path.abspath(str(path or ''))
    if not os.path.isfile(source) or os.path.dirname(source) != os.path.abspath(recordings_dir()):
        return ''
    name = os.path.basename(source)
    target = os.path.join(trash_dir(), name)
    if os.path.abspath(target) == source:
        return ''
    if os.path.exists(target):
        stem, ext = os.path.splitext(name)
        target = os.path.join(trash_dir(), f'{stem}_{int(time.time())}{ext}')
        name = os.path.basename(target)
    try:
        os.replace(source, target)
        side = metadata_path(source)
        if os.path.isfile(side):
            os.replace(side, metadata_path(target))
        return name
    except OSError:
        return ''


def restore(name):
    """Move a trashed recording back into the library."""
    source = os.path.join(trash_dir(), os.path.basename(str(name or '')))
    if not os.path.isfile(source):
        return False
    target = os.path.join(recordings_dir(), os.path.basename(source))
    if os.path.exists(target):
        target = os.path.join(recordings_dir(), f'restored_{int(time.time())}_{os.path.basename(source)}')
    try:
        shutil.move(source, target)
        side = metadata_path(source)
        if os.path.isfile(side):
            shutil.move(side, metadata_path(target))
        return True
    except OSError:
        return False
