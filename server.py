"""Lokaler Webserver des Raid-Planers. Nur Standardbibliothek, nur auf 127.0.0.1 erreichbar.

Aufruf: python server.py [--port 8765] [--no-browser]
"""
import argparse
import json
import os
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
from app import service  # noqa: E402

WEB_DIR = os.path.join(ROOT, "web")
MAX_BODY = 1024 * 1024
# Schutz gegen fremde Webseiten, die an localhost anfragen (DNS-Rebinding, Cross-Site-POST).
CSRF_HEADER = "X-Planner"

# Feste Typen statt mimetypes: Das liest die Windows-Registry, und dort ist .js auf manchen PCs text/plain.
# Zusammen mit nosniff würde der Browser das Skript dann verweigern und die Seite bliebe leer.
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8", ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml", ".png": "image/png", ".webp": "image/webp", ".ico": "image/x-icon",
}


def make_handler(planner):
    class Handler(BaseHTTPRequestHandler):
        server_version = "RaidPlaner"

        def log_message(self, *args):  # nichts in die Konsole schreiben: Pfade und Parameter bleiben privat
            pass

        # --- Hilfen ---------------------------------------------------------------------------------------------

        def _allowed_host(self):
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
            return host in ("127.0.0.1", "localhost")

        def _send(self, status, body, content_type="application/json; charset=utf-8"):
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(body)

        def _json_body(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                raise ValueError("Request too large")
            raw = self.rfile.read(length) if length else b"{}"
            return json.loads(raw or b"{}")

        # --- Routen ---------------------------------------------------------------------------------------------

        def do_GET(self):
            if not self._allowed_host():
                return self._send(403, {"error": "Host not allowed"})
            path = unquote(urlparse(self.path).path)
            try:
                if path.startswith("/api/"):
                    return self._api_get(path)
                return self._static(path)
            except Exception:  # keine Details nach außen, die Oberfläche zeigt eine allgemeine Meldung
                return self._send(500, {"error": "Internal error"})

        def do_POST(self):
            if not self._allowed_host():
                return self._send(403, {"error": "Host not allowed"})
            origin = self.headers.get("Origin")
            if (origin and urlparse(origin).hostname not in ("127.0.0.1", "localhost")) or not self.headers.get(CSRF_HEADER):
                return self._send(403, {"error": "Request not allowed"})
            path = unquote(urlparse(self.path).path)
            try:
                return self._api_post(path, self._json_body())
            except service.SetupError as error:
                return self._send(400, {"error": str(error)})
            except ValueError:
                return self._send(400, {"error": "Invalid request"})
            except Exception:
                return self._send(500, {"error": "Internal error"})

        def _api_get(self, path):
            parts = path.strip("/").split("/")[1:]
            if parts == ["state"]:
                return self._send(200, planner.state())
            if parts == ["maps"]:
                return self._send(200, planner.maps())
            if len(parts) == 2 and parts[0] == "map":
                view = planner.map_view(parts[1])
                return self._send(200, view) if view else self._send(404, {"error": "Map or data missing"})
            if len(parts) == 3 and parts[0] == "quest" and parts[2] == "predecessors":
                result = planner.predecessors(parts[1])
                return self._send(200, result) if result else self._send(404, {"error": "Unknown quest"})
            return self._send(404, {"error": "Unknown"})

        def _api_post(self, path, body):
            if path == "/api/setup":
                return self._send(200, planner.setup(body))
            if path == "/api/check-log-dir":
                return self._send(200, planner.check_log_dir(body.get("path")))
            if path == "/api/update-data":
                return self._send(200, planner.update_data())
            if path == "/api/plan":
                result = planner.plan(body.get("map"), [q for q in body.get("quests", []) if isinstance(q, str)])
                return self._send(200, result) if result else self._send(404, {"error": "Map or data missing"})
            if path in ("/api/route", "/api/export"):
                args = (body.get("map"), [q for q in body.get("quests", []) if isinstance(q, str)], body.get("spawn"),
                        body.get("extract"), [s for s in body.get("order") or [] if isinstance(s, str)])
                if path == "/api/export":
                    filename, document = planner.export_html(*args)
                    return self._send(200, {"filename": filename, "html": document})
                result = planner.route_view(*args)
                return self._send(200, result) if result else self._send(404, {"error": "Map or data missing"})
            if path == "/api/override-many":
                ids = [q for q in body.get("quests", []) if isinstance(q, str)]
                return self._send(200, {"marked": planner.set_overrides(ids, body.get("state"))})
            if path == "/api/anywhere":
                planner.set_anywhere(body.get("quest"), body.get("value"))
                return self._send(200, {"ok": True})
            if path == "/api/override":
                planner.set_override(body.get("quest"), body.get("state"))
                return self._send(200, {"ok": True})
            if path == "/api/predecessors/mark":
                return self._send(200, {"marked": planner.mark_predecessors(body.get("quest"))})
            if path == "/api/predecessors/unmark":
                planner.unmark_predecessors(body.get("quest"))
                return self._send(200, {"ok": True})
            return self._send(404, {"error": "Unknown"})

        def _static(self, path):
            if path in ("", "/"):
                path = "/index.html"
            base = WEB_DIR
            if path.startswith("/maps/") and path.endswith(".svg"):  # Kartenbilder liegen in data/maps
                base, path = planner.maps_dir, path[len("/maps"):]
            full = os.path.realpath(os.path.join(base, path.lstrip("/")))
            if not full.startswith(os.path.realpath(base) + os.sep) or not os.path.isfile(full):
                return self._send(404, {"error": "Not found"})
            with open(full, "rb") as handle:
                data = handle.read()
            content_type = CONTENT_TYPES.get(os.path.splitext(full)[1].lower(), "application/octet-stream")
            return self._send(200, data, content_type)

    return Handler


def create_server(planner, port):
    """Bindet an 127.0.0.1. Ist der Port belegt, wird bis zu 20 Ports weiter probiert."""
    last_error = None
    for candidate in range(port, port + 20) if port else [0]:
        try:
            return ThreadingHTTPServer(("127.0.0.1", candidate), make_handler(planner))
        except OSError as error:
            last_error = error
    raise last_error


def main():
    parser = argparse.ArgumentParser(description="Tarkov-Raid-Planer")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    server = create_server(service.Planner(ROOT), args.port)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"Raid Planner running at {url}  (Ctrl+C quits)")
    if not args.no_browser:
        threading.Timer(0.5, webbrowser.open, args=[url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")


if __name__ == "__main__":
    main()
