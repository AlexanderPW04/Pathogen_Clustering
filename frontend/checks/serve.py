"""Serve the pages saved by render_pages.py under the application's exact Content-Security-Policy (test tooling).

Usage: python serve.py <render output folder> <repository folder> [port]      (binds 127.0.0.1 only; default 5941)
  /page/<name>                       pages/<name>.html with a fresh nonce, as Flask would send it
  /static/...                        <repository folder>/static/... (the files the pages link)
  /results/<id>/chart-data/<name>    the chart files render_pages.py saved
Standard library only. Stop it with Ctrl+C (or kill the process).
"""
import re
import secrets
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RENDERED = Path(sys.argv[1]).resolve()
STATIC = Path(sys.argv[2]).resolve() / "static"
PORT = int(sys.argv[3]) if len(sys.argv) > 3 else 5941

# Copied character for character from app.py (CONTENT_SECURITY_POLICY, app.py:111-113).
CONTENT_SECURITY_POLICY = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
                           "script-src 'self' 'nonce-{nonce}'; connect-src 'self'; form-action 'self'; "
                           "base-uri 'none'; object-src 'none'; frame-ancestors 'none'")
TYPES = {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".woff2": "font/woff2",
         ".json": "application/json", ".png": "image/png", ".svg": "image/svg+xml", ".txt": "text/plain"}


class Handler(BaseHTTPRequestHandler):
    def send_body(self, status, body, content_type, nonce):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CONTENT_SECURITY_POLICY.format(nonce=nonce))
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, folder, relative, nonce):
        target = (folder / relative).resolve()
        if folder in target.parents and target.is_file():
            return self.send_body(200, target.read_bytes(), TYPES.get(target.suffix, "application/octet-stream"), nonce)
        return self.send_body(404, b"not found", "text/plain", nonce)

    def do_GET(self):
        nonce = secrets.token_urlsafe(16)
        path = self.path.split("?", 1)[0]
        page = re.fullmatch(r"/page/([a-z0-9_]+)", path)
        if page and (RENDERED / "pages" / f"{page.group(1)}.html").is_file():
            html = (RENDERED / "pages" / f"{page.group(1)}.html").read_text(encoding="utf-8")
            html = re.sub(r'nonce="[^"]*"', f'nonce="{nonce}"', html)  # the app writes a fresh nonce per response
            return self.send_body(200, html.encode("utf-8"), "text/html; charset=utf-8", nonce)
        chart = re.fullmatch(r"/results/([A-Za-z0-9_-]+)/chart-data/([a-z_]+(?:/\d+)?\.json)", path)
        if chart:
            return self.send_file(RENDERED / "chartdata", f"{chart.group(1)}/{chart.group(2)}", nonce)
        if path.startswith("/static/"):
            return self.send_file(STATIC, path[len("/static/"):], nonce)
        return self.send_body(404, b"not found", "text/plain", nonce)

    def log_message(self, fmt, *args):
        pass  # quiet: the driver reports failed requests itself


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
