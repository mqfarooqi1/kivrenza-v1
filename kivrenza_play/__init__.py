"""Local Kivrenza workbench. No general filesystem route or user-selected path."""
import argparse
import csv
import json
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from subprocess import DEVNULL, PIPE, TimeoutExpired, run

import kivrenza

ROOT = Path(__file__).resolve().parent
GALLERY = json.loads((ROOT / "gallery.json").read_text(encoding="utf8"))
MAX_BODY = 4_500_000
RUN_SECONDS = 12


class MemoryFiles:
    def __init__(self, upload=None):
        self.data = {**GALLERY["files"], **GALLERY["modules"]}
        if upload:
            name, content = upload["name"], upload["content"]
            if not isinstance(content, str) or not isinstance(name, str) or not name.lower().endswith(".csv") or len(content.encode("utf8")) > 2000000:
                raise ValueError("Expected a UTF-8 CSV file")
            self.data[name] = content

    def __truediv__(self, key):
        if key.endswith(".kvz") and key not in GALLERY["modules"]:
            raise ValueError("Only bundled modules are available in the playground.")
        if key not in self.data:
            raise ValueError("Load the CSV named in the use statement or choose an example.")
        content = self.data[key]

        class File:
            def read_bytes(self):
                return content.encode("utf8")
        return File()


def execute(request):
    source = request["source"]
    if not isinstance(source, str) or not source.strip() or len(source) > 24000:
        raise ValueError("Enter a program containing 1 to 24,000 characters.")
    return kivrenza._execute(source.encode("utf8"), MemoryFiles(request.get("upload")), 1)


def evidence_action(request):
    """Bounded byte-only evidence exchange; never accept source file paths."""
    import kivrenza_evidence as evidence
    source = request["source"]
    if not isinstance(source,str) or not source.strip() or len(source)>24000:
        raise ValueError("Enter a program containing 1 to 24,000 characters.")
    # The same exact UTF-8 bytes as a normal run; only gallery and one
    # explicitly uploaded CSV are accessible, with no filesystem adapter.
    memory = MemoryFiles(request.get("upload"))
    files = {name:content.encode("utf8") for name,content in memory.data.items()}
    raw = source.encode("utf8")
    if request["action"] == "export-evidence":
        blob = evidence.export_bytes(raw,files)
        return {"evidence":blob.decode("utf8")}
    if request["action"] == "verify-evidence":
        blob = request["evidence"]
        if not isinstance(blob,str) or len(blob.encode("utf8"))>MAX_BODY:
            raise ValueError("Expected a small UTF-8 evidence document.")
        result = evidence.verify_bytes(blob.encode("utf8"),raw,files)
        return {"audit":result}
    raise ValueError("Unknown evidence action.")


def handle_request(request):
    if not isinstance(request, dict):
        raise ValueError("Expected a request object")
    action = request.get("action")
    if action == "format":
        from kvz_source import format_source
        source = request["source"]
        if not isinstance(source, str) or len(source) > 24000:
            raise ValueError("Format supports up to 24,000 characters.")
        formatted = format_source(source)
        if len(formatted) > 24000:
            raise ValueError("Formatted source exceeds the playground limit.")
        return {"formatted": formatted}
    if action in ("export-evidence", "verify-evidence"):
        return evidence_action(request)
    if action is not None:
        raise ValueError("Unknown playground action.")
    return {"report": execute(request)}


def worker():
    from kvz_guard import _bounded_report, _ReportLimit

    raw = sys.stdin.buffer.read(MAX_BODY + 1)
    if len(raw) > MAX_BODY:
        return 2
    try:
        response = handle_request(json.loads(raw))
        encoded = _bounded_report(response, MAX_BODY - 1)
    except (KeyError, TypeError, ValueError, ArithmeticError, csv.Error, RecursionError) as exc:
        try:
            encoded = _bounded_report({"error": str(exc)}, MAX_BODY - 1)
        except _ReportLimit:
            return 2
    except _ReportLimit:
        return 2
    sys.stdout.buffer.write(encoded)
    sys.stdout.buffer.write(b"\n")
    return 0


class Handler(BaseHTTPRequestHandler):
    timeout = RUN_SECONDS

    def log_message(self, *args):
        pass

    def send(self, code, data, mime="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        return self.headers.get_all("Host") == [f"127.0.0.1:{self.server.server_port}"]

    def do_GET(self):
        assets = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                  "/style.css": ("style.css", "text/css"), "/gallery.json": ("gallery.json", "application/json")}
        assets.update({"/docs/": ("docs/index.html", "text/html"),
                       "/docs/site.css": ("docs/site.css", "text/css"),
                       "/docs/site.js": ("docs/site.js", "text/javascript"),
                       "/docs/kivrenza.png": ("docs/kivrenza.png", "image/png")})
        if not self.allowed() or self.path not in assets:
            return self.send(404, b"{}")
        name, mime = assets[self.path]
        self.send(200, (ROOT / name).read_bytes(), mime)

    def do_POST(self):
        if (not self.allowed() or self.path != "/run" or
                self.headers.get_all("Origin") != ["http://" + self.headers["Host"]] or
                self.headers.get_content_type() != "application/json"):
            return self.send(403, b'{"error":"Expected a local request"}')
        lengths = self.headers.get_all("Content-Length", [])
        if (len(lengths) != 1 or "Transfer-Encoding" in self.headers or
                not lengths[0].isascii() or not lengths[0].isdecimal()):
            return self.send(400, b'{"error":"Expected a single request length"}')
        size = lengths[0]
        if len(size) > 8 or int(size) > MAX_BODY:
            return self.send(413, b'{"error":"Request too large. Try a smaller CSV."}')
        try:
            payload = self.rfile.read(int(size))
        except TimeoutError:
            return self.send(408, b'{"error":"Request body timed out"}')
        if len(payload) != int(size):
            return self.send(400, b'{"error":"Incomplete request body"}')
        try:
            job = run([sys.executable, "-E", "-B", "-m", "kivrenza_play", "--worker"],
                      cwd=ROOT.parent, input=payload, stdout=PIPE, stderr=DEVNULL, timeout=RUN_SECONDS)
            if job.returncode or len(job.stdout) > MAX_BODY:
                return self.send(422, b'{"error":"Run failed or report too large. Try fewer groups."}')
            self.send(200, job.stdout)
        except TimeoutExpired:
            self.send(408, b'{"error":"12 second limit reached. Try a smaller example."}')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(url, flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
