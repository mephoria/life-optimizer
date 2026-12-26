"""Local, read-only browser interface for the notebook's meal calculation."""

import argparse
from dataclasses import asdict
from functools import reduce
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import operator
from pathlib import Path
import sys

SOURCE_ROOT = Path(__file__).resolve().parents[1]
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from inputs.load_configs import load_config, resolve_config_path
from models.food import extract_measurement
from models.records import ConsumptionRecord
from scripts.daily_log import _load_loggable_foods


ASSETS = SOURCE_ROOT / "meal_ui"
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/harvest.png": ("harvest.png", "image/png"),
    "/foods.png": ("foods.png", "image/png"),
    "/mark.svg": ("mark.svg", "image/svg+xml"),
}


def load_catalog():
    config = load_config()
    path = resolve_config_path(
        config["paths"]["products_json"], field_name="[paths].products_json"
    )
    # Fresh clones include the backup but ignore products.json.
    if not path.exists() and Path(f"{path}.bak").is_file():
        path = Path(f"{path}.bak")
        config["paths"]["products_json"] = str(path)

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
    print(f"Loaded {len(foods)} foods from {path}")
    return foods, options


def calculate_meal(items, foods):
    if not isinstance(items, list) or not items:
        raise ValueError("Add a food to calculate a meal.")

    records = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            raise ValueError("Select a food from the catalog.")
        food = foods.get(item["name"])
        if food is None:
            raise ValueError("A food is no longer available. Remove it and search again.")
        amount = item.get("amount")
        if type(amount) not in (int, float) or not math.isfinite(amount) or amount <= 0:
            raise ValueError("Enter an amount greater than zero.")
        # Like the daily importer, pass only the selected food to the matcher.
        records.append(ConsumptionRecord.construct_consumption(
            food.name, amount, [food], cutoff=1.0
        ))

    total = reduce(operator.add, records)
    return {
        "calories": [record.calories for record in records],
        "total": asdict(total) | {"date": total.date.isoformat(), "item": "Meal"},
    }


def encode(data):
    return json.dumps(data, allow_nan=False, ensure_ascii=False).encode()


class MealHandler(BaseHTTPRequestHandler):
    def send_data(self, body, content_type="application/json", status=200):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/foods":
            self.send_data(self.server.options)
        elif self.path in FILES:
            filename, content_type = FILES[self.path]
            self.send_data((ASSETS / filename).read_bytes(), content_type)
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path != "/api/meal":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 256_000 or self.headers.get_content_type() != "application/json":
                raise ValueError("Invalid meal request.")
            items = json.loads(self.rfile.read(length))
            result = encode(calculate_meal(items, self.server.foods))
        except (ValueError, OverflowError, RecursionError) as exc:
            self.send_data(encode({"error": str(exc)}), status=400)
            return
        self.send_data(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    foods, options = load_catalog()
    with ThreadingHTTPServer(("127.0.0.1", args.port), MealHandler) as server:
        server.foods = foods
        server.options = encode(options)
        print(f"Open http://127.0.0.1:{server.server_port}/ (Ctrl+C to stop)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
