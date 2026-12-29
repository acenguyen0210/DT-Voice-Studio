"""Diagnostics-only app intake. Product analytics keeps its existing transport."""
from __future__ import annotations

import json
import os
from pathlib import Path
import platform
import queue
import re
import threading
import time
from urllib.parse import urlsplit

from core.analytics_transport import _HTTPConnection, _HTTPSConnection, valid_url

_ROOT = Path(__file__).resolve().parents[2]
_GENERATED_CONFIG = _ROOT / 'config' / 'supermetry-app.generated.json'
_ANALYTICS_CONFIG = _ROOT / 'config' / 'analytics.json'
_TAGS = ('category', 'source', 'stage', 'error_code', 'engine_id', 'uptime_bucket', 'elapsed_bucket', 'memory_bucket', 'disk_bucket', 'schema_version')
_DROPS = {'too_old', 'invalid', 'duplicate', 'rate_limited'}
_MAX_BODY = 16384
_MAX_EVENTS = 20


def _config(path):
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, TypeError, RecursionError):
        return {}


def _host(value):
    if not isinstance(value, str):
        return None
    value = value.strip().rstrip('/')
    if not valid_url(value, origin=True):
        return None
    parsed = urlsplit(value)
    return value if parsed.scheme == 'https' or parsed.hostname in {'localhost', '127.0.0.1', '::1'} else None


def app_destination():
    """Remote Supermetry diagnostic intake is permanently disabled in DT Voice Studio."""
    return {}


def normalized_platform(value):
    value = value.lower() if isinstance(value, str) else ''
    return {'darwin': 'macos', 'mac': 'macos', 'osx': 'macos', 'win32': 'windows', 'win': 'windows'}.get(value, value if value in {'windows', 'macos', 'linux', 'ios', 'android', 'web'} else 'other')


def normalized_arch(value):
    value = value.lower() if isinstance(value, str) else ''
    return {'x64': 'x64', 'amd64': 'x64', 'x86_64': 'x64', 'arm64': 'arm64', 'aarch64': 'arm64', 'ia32': 'x86', 'x86': 'x86', 'arm': 'arm', 'armv7l': 'arm'}.get(value, 'other')


def diagnostic_app_event(props, *, event_id, timestamp_ms, profile_id, session_id=None):
    """Map already sanitized closed diagnostic fields once; no messages or URLs."""
    category = props.get('category')
    crash = category in {'app_crash', 'backend_crash', 'renderer_crash'}
    kind = ('crash' if crash else category if category in {'install_failed', 'install_stalled', 'incompatibility'}
            else 'operation_failed' if category in {'generation_failed', 'model_load_failed', 'engine_failed', 'download_failed', 'operation_failed'} else 'error')
    event = {'id': event_id, 'ts': timestamp_ms, 'install_id': profile_id, 'runtime': 'python',
             'kind': kind, 'level': 'fatal' if crash else 'error', 'handled': not crash}
    for source, target, limit in (('app_version', 'release', 64), ('build_commit', 'build', 64),
                                  ('device_family', 'device_class', 32), ('reason', 'exit_reason', 32),
                                  ('error_type', 'error_type', 64), ('signal', 'signal', 32),
                                  ('frames', 'frames', 1800), ('fingerprint', 'fingerprint', 64)):
        value = props.get(source)
        if isinstance(value, str) and value and len(value.encode('utf-8')) <= limit:
            event[target] = value
    event['platform'] = normalized_platform(props.get('platform'))
    event['arch'] = normalized_arch(props.get('arch'))
    for name in ('exit_code', 'occurrences'):
        if type(props.get(name)) is int:
            event[name] = props[name]
    event['tags'] = {name: props[name] for name in _TAGS if name in props and
                     (type(props[name]) in (int, bool) or isinstance(props[name], str) and props[name] and len(props[name].encode('utf-8')) <= 200)}
    if session_id is not None:
        event['session_id'] = session_id
    return event


def _body(destination, events):
    return json.dumps({'site': destination['app_id'], 'events': events}, allow_nan=False, separators=(',', ':')).encode('utf-8')


def split_batches(destination, events):
    """Never construct an oversized wire request, including multibyte values."""
    batch = []
    for event in events:
        if len(_body(destination, [event])) > _MAX_BODY:
            raise ValueError('Diagnostic event exceeds app intake limit')
        if batch and (len(batch) == _MAX_EVENTS or len(_body(destination, [*batch, event])) > _MAX_BODY):
            yield batch
            batch = []
        batch.append(event)
    if batch:
        yield batch


def app_results(status, data, count):
    """Return exact per-index outcomes; ambiguity cannot acknowledge evidence."""
    if status != 202:
        if status is not None and status < 500 and status not in {400,401,429}:
            return [(None, 'unexpected_status')] * count
        return [(status, 'invalid' if status == 400 else 'rate_limited' if status == 429 else None)] * count
    if not isinstance(data, dict) or type(data.get('accepted')) is not int or not isinstance(data.get('dropped'), list):
        return [(None, None)] * count
    dropped = {}
    for entry in data['dropped']:
        if not isinstance(entry, dict) or type(entry.get('index')) is not int or not 0 <= entry['index'] < count or entry['index'] in dropped or entry.get('reason') not in _DROPS:
            return [(None, None)] * count
        dropped[entry['index']] = entry['reason']
    if data['accepted'] != count - len(dropped):
        return [(None, None)] * count
    return [(429, 'rate_limited') if dropped.get(i) == 'rate_limited' else (202, dropped.get(i, 'accepted')) for i in range(count)]


class AppDiagnosticTransport:
    """Hard-disabled no-op diagnostic transport in DT Voice Studio: zero network traffic."""

    def __init__(self, destination, should_send, *, on_result=None, on_warning=None, ttl_ms=604800000):
        self.destination = destination
        self.should_send = should_send
        self.on_result = on_result
        self.on_warning = on_warning
        self.ttl_ms = min(ttl_ms, 604800000) if type(ttl_ms) is int and ttl_ms > 0 else 604800000
        self._queue = queue.Queue(maxsize=64)
        self._stopped = threading.Event()
        self._stopped.set()
        self._lock = threading.Lock()
        self._connection = None
        self._ids = set()
        self.paused = True

    def capture(self, event, properties, profile_id=None, path='/diagnostics', *, event_id=None, timestamp_ms=None, session_id=None):
        return False

    def capture_session(self, profile_id, session_id, event_id, timestamp_ms, app_version):
        return False

    def _send(self, events):
        return None, None

    def shutdown(self):
        self._stopped.set()
        self.paused = True
