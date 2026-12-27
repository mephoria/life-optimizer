"""Local browser interface for logging, reports, the fridge, planning and the catalog."""

import argparse
from dataclasses import asdict
from functools import reduce
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import operator
from pathlib import Path
import sys
import threading
import traceback
from urllib.parse import parse_qsl, urlsplit

SOURCE_ROOT = Path(__file__).resolve().parents[1]
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from inputs.load_configs import load_config, resolve_config_path
from models.food import extract_measurement, parse_foods
from scripts.daily_log import _load_loggable_foods
from scripts import ui_api


ASSETS = SOURCE_ROOT / "meal_ui"
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/features.js": ("features.js", "text/javascript"),
    "/harvest.png": ("harvest.png", "image/png"),
    "/foods.png": ("foods.png", "image/png"),
    "/mark.svg": ("mark.svg", "image/svg+xml"),
}


def catalog_config():
    """Return the config and the catalog path to read right now."""
    config = load_config()
    path = resolve_config_path(
        config["paths"]["products_json"], field_name="[paths].products_json"
    )
    # Fresh clones include the backup but ignore products.json.
    if not path.exists() and Path(f"{path}.bak").is_file():
        path = Path(f"{path}.bak")
        config = config | {"paths": config["paths"] | {"products_json": str(path)}}
    return config, path


def load_catalog():
    config, path = catalog_config()
    foods = {}
    options = []
    for food in _load_loggable_foods(config).values():
        serving, unit = extract_measurement(food.nutrients.per)
        if serving <= 0 or not unit:
            continue
        foods[food.name] = food
        options.append({
            "name": food.name,
            "serving": serving,
            "unit": unit,
            "calories": food.nutrients.calories.value,
        })
    if not foods:
        raise ValueError(f"No foods with usable servings in {path}")
    # List the rest too, so a new food without label data isn't silently missing.
    listed = {name.strip().casefold() for name in foods}
    for food in parse_foods(path=path):
        key = (food.name or "").strip().casefold()
        if key and key not in listed:
            listed.add(key)
            options.append({"name": food.name, "unavailable": True})
    print(f"Loaded {len(foods)} foods from {path} "
          f"({len(options) - len(foods)} without usable nutrition data)", flush=True)
    return foods, options


class Catalog:
    """Serve the food catalog, reloading it whenever its file changes."""

    def __init__(self):
        self.lock = threading.Lock()
        self.signature = self.read_signature()
        self.load()

    @staticmethod
    def read_signature():
        _, path = catalog_config()
        stat = path.stat()
        return path, stat.st_mtime_ns, stat.st_size

    def load(self):
        foods, options = load_catalog()
        body = encode(options)
        self.state = foods, body, f'"{hashlib.sha256(body).hexdigest()}"'

    def current(self):
        """Return (foods, encoded options, ETag) for the latest readable catalog."""
        with self.lock:
            try:
                signature = self.read_signature()
                if signature != self.signature:
                    self.load()
                    # Recorded after loading so a failed read is retried, but taken
                    # before it so a write during loading triggers another reload.
                    self.signature = signature
            except Exception as exc:
                # The file may be half written. Keep serving the last good catalog.
                print(f"Catalog not reloaded, will retry: {exc}", file=sys.stderr, flush=True)
            return self.state


def calculate_meal(items, foods):
    records = ui_api.meal_records(items, foods)
    total = reduce(operator.add, records)
    return {
        "calories": [record.calories for record in records],
        "total": asdict(total) | {"date": total.date.isoformat(), "item": "Meal"},
    }


def encode(data):
    return json.dumps(data, allow_nan=False, ensure_ascii=False).encode()


class MealHandler(BaseHTTPRequestHandler):
    def send_data(self, body, content_type="application/json", status=200, etag=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if etag:
            self.send_header("ETag", etag)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def is_local(self):
        """Refuse other websites, including ones that point their domain at this machine."""
        port = self.server.server_port
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        origin = self.headers.get("Origin")
        return self.headers.get("Host") in hosts and (
            origin is None or origin in {f"http://{host}" for host in hosts}
        )

    def respond(self, action):
        """Send an action's result, or its validation message as a 400."""
        try:
            body, status = encode(action()), 200
        except (ValueError, OverflowError, RecursionError) as exc:
            body, status = encode({"error": str(exc)}), 400
        except Exception as exc:
            traceback.print_exc()
            body, status = encode({"error": f"Unexpected error: {exc}"}), 500
        self.send_data(body, status=status)

    def do_GET(self):
        url = urlsplit(self.path)
        if not self.is_local():
            self.send_error(403)
        elif url.path == "/api/foods":
            _, body, etag = self.server.catalog.current()
            if self.headers.get("If-None-Match") == etag:
                self.send_data(b"", status=304, etag=etag)
            else:
                self.send_data(body, etag=etag)
        elif url.path in ui_api.GET:
            self.respond(lambda: ui_api.GET[url.path](
                catalog_config()[0], dict(parse_qsl(url.query))
            ))
        elif url.path in FILES:
            filename, content_type = FILES[url.path]
            self.send_data((ASSETS / filename).read_bytes(), content_type)
        else:
            self.send_error(404)

    def do_POST(self):
        if not self.is_local():
            self.send_error(403)
        elif self.path == "/api/meal" or self.path in ui_api.POST:
            self.respond(self.handle_post)
        else:
            self.send_error(404)

    def handle_post(self):
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= 256_000 or self.headers.get_content_type() != "application/json":
            raise ValueError("Invalid request.")
        payload = json.loads(self.rfile.read(length))
        foods = self.server.catalog.current()[0]
        if self.path == "/api/meal":
            return calculate_meal(payload, foods)
        if not isinstance(payload, dict):
            raise ValueError("Invalid request.")
        # Serialize writes so concurrent requests cannot interleave file updates.
        with ui_api.WRITE_LOCK:
            return ui_api.POST[self.path](catalog_config()[0], payload, foods)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    catalog = Catalog()
    with ThreadingHTTPServer(("127.0.0.1", args.port), MealHandler) as server:
        server.catalog = catalog
        print(f"Open http://127.0.0.1:{server.server_port}/ (Ctrl+C to stop)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            ui_api.SCRAPER.stop()


if __name__ == "__main__":
    main()
