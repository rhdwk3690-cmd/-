"""Persist the last actually-received KIS values across sessions.

Streamlit sessions and redeploys drop in-memory caches, which made the
index cards fall back to '수신 대기' even after a successful receive.
The last received snapshot/flow is kept in a small JSON file (actual
received values only, always shown with their receive time) so the UI
can show it immediately while a fresh lookup runs behind it.
"""
import json
import os
import tempfile
import threading
from datetime import datetime

_LOCK = threading.Lock()
_PATHS = (
    os.path.join(tempfile.gettempdir(), 'gwangbu_kis_last.json'),
    os.path.join(os.path.dirname(os.path.abspath(__file__)), '.kis_last.json'),
)


def _read_all():
    for path in _PATHS:
        try:
            with open(path, encoding='utf-8') as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                return data
        except (OSError, ValueError):
            continue
    return {}


def _write_all(data):
    for path in _PATHS:
        try:
            tmp = path + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as fh:
                json.dump(data, fh, ensure_ascii=False)
            os.replace(tmp, path)
            return
        except OSError:
            continue


def _update(key, value):
    with _LOCK:
        data = _read_all()
        if data.get(key) == value:
            return
        data[key] = value
        _write_all(data)


def save_snapshot(version, snap):
    """Store a received KIS index snapshot (indices + receive time)."""
    try:
        _update('snapshot', {
            'version': version,
            'received': snap.received.isoformat(),
            'sessions': list(snap.sessions or ()),
            'indices': [
                {'price': q.price, 'change': q.change, 'volume': q.volume,
                 'up': q.up, 'flat': q.flat, 'down': q.down}
                for q in snap.indices
            ],
        })
    except Exception:
        pass


def load_snapshot(version):
    """Return the stored snapshot as a kis_quotes.Snapshot, or None."""
    try:
        rec = _read_all().get('snapshot')
        if not rec or rec.get('version') != version:
            return None
        from scripts.kis_quotes import Index, Snapshot
        indices = tuple(
            Index(float(q['price']), float(q['change']), int(q['volume']),
                  int(q['up']), int(q['flat']), int(q['down']))
            for q in rec['indices']
        )
        if len(indices) != 2:
            return None
        return Snapshot(indices, datetime.fromisoformat(rec['received']),
                        tuple(rec.get('sessions') or ()))
    except Exception:
        return None


def save_flow(version, market, rows, received):
    """Store the last received investor-flow rows for one market."""
    try:
        if not rows:
            return
        _update('flow_' + market, {
            'version': version,
            'received': received.isoformat(),
            'rows': rows[:5],
        })
    except Exception:
        pass


def load_flow(version, market):
    """Return (rows, received_datetime) for the stored flow, or None."""
    try:
        rec = _read_all().get('flow_' + market)
        if not rec or rec.get('version') != version or not rec.get('rows'):
            return None
        return rec['rows'], datetime.fromisoformat(rec['received'])
    except Exception:
        return None
