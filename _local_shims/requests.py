"""Tiny stdlib-only subset of the requests library (JSON POST)."""
import json as _json
import urllib.error
import urllib.request


class _Resp:
    def __init__(self, status_code, text):
        self.status_code = status_code
        self.text = text

    def json(self):
        return _json.loads(self.text)


def post(url, json=None, headers=None, timeout=30, **kw):
    data = None
    hdrs = dict(headers or {})
    if json is not None:
        data = _json.dumps(json).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return _Resp(r.status, r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return _Resp(e.code, e.read().decode("utf-8", "replace"))
