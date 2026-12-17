"""Tiny stdlib-only subset of Flask used by lead_finder_app.py."""
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

_local = threading.local()


class _Request:
    def __init__(self, query, body):
        self.args = {k: v[-1] if len(v) == 1 else v for k, v in parse_qs(query, keep_blank_values=True).items()}
        self._body = body
        self.headers = {}

    def get_json(self):
        try:
            return json.loads(self._body or b"null")
        except Exception:
            return None


class _RequestProxy:
    def __getattr__(self, name):
        return getattr(_local.request, name)


request = _RequestProxy()


class Response:
    def __init__(self, body=b"", status=200, mimetype="text/html", headers=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.body = body or b""
        self.status = status
        self.mimetype = mimetype
        self.headers = dict(headers or {})


def jsonify(*args, **kwargs):
    if args and not kwargs:
        payload = args[0] if len(args) == 1 else list(args)
    else:
        payload = kwargs
    return Response(json.dumps(payload), mimetype="application/json")


def _to_response(res):
    status = 200
    if isinstance(res, tuple):
        status = res[1] if len(res) > 1 else 200
        res = res[0]
    if isinstance(res, str):
        res = Response(res)
    res.status = status
    return res


class Flask:
    def __init__(self, name):
        self.routes = []

    def route(self, rule, methods=("GET",)):
        pattern = re.compile("^" + re.sub(r"<(\w+)>", r"(?P<\1>[^/]+)", rule) + "$")

        def decorator(fn):
            self.routes.append((pattern, {m.upper() for m in methods}, fn))
            return fn

        return decorator

    def get(self, rule):
        return self.route(rule, ("GET",))

    def post(self, rule):
        return self.route(rule, ("POST",))

    def run(self, host="127.0.0.1", port=5000, debug=False, **kw):
        app = self

        class Handler(BaseHTTPRequestHandler):
            def _handle(self, method):
                parsed = urlparse(self.path)
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                req = _Request(parsed.query, body)
                req.headers = dict(self.headers)
                _local.request = req
                result = None
                for pattern, methods_, fn in app.routes:
                    if method not in methods_:
                        continue
                    m = pattern.match(parsed.path)
                    if m:
                        try:
                            result = _to_response(fn(**m.groupdict()))
                        except Exception as exc:
                            result = Response(f"Internal error: {exc}", status=500)
                        break
                if result is None:
                    result = Response("Not found", status=404)
                self.send_response(result.status)
                self.send_header("Content-Type", result.mimetype + ("; charset=utf-8" if result.mimetype.startswith("text/") or result.mimetype == "application/json" else ""))
                for k, v in result.headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(result.body)))
                self.end_headers()
                if method != "HEAD":
                    self.wfile.write(result.body)

            def do_GET(self):
                self._handle("GET")

            def do_POST(self):
                self._handle("POST")

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer((host, port), Handler)
        print(f" * Running on http://{host}:{port}", flush=True)
        server.serve_forever()
