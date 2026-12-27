"""Actions behind the browser interface. Each wraps an existing notebook or CLI workflow.

GET actions take (config, query) and POST actions take (config, payload, foods).
A ValueError's message is shown to the user.
"""

from collections import deque
from copy import deepcopy
from contextlib import redirect_stdout
import csv
from dataclasses import asdict
from datetime import date
from functools import reduce
import io
import json
import math
import operator
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import threading
from urllib.parse import urlsplit

from inputs.load_configs import CONFIG_PATH, _validate_config, resolve_config_path
from models.food import consumption_price, extract_measurement, parse_foods, parse_quantity
from models.fridge import Fridge, FridgeItem
from models.records import ConsumptionRecord, WeightRecord, WorkoutRecord
from reporting.stats import day_stats
from scripts.add_food import add_food
from scripts.daily_log import import_batch
from scripts.rank_foods import nutrient_per_dollar, resolve_nutrient, sort_foods_by_nutrient_price
from scripts.update_food import update_comparison_units, update_foods

WRITE_LOCK = threading.Lock()
SCRAPER_SCRIPT = Path(__file__).with_name("scraping") / "auto_scrape.py"

# Handle the stop signal even if the server was started in the background, where
# interrupts are ignored, so the scraper always gets to close its browser.
RUN_SCRAPER = """
import runpy, signal, sys
signal.signal(getattr(signal, "SIGBREAK", signal.SIGINT), signal.default_int_handler)
runpy.run_path(sys.argv[1], run_name="__main__")
"""


# --- Input and file helpers ---

def config_path(config, field):
    return resolve_config_path(config["paths"][field], field_name=f"[paths].{field}")


def number(payload, key, label, *, minimum=0, exclusive=False, whole=False, maximum=None, optional=False):
    value = payload.get(key)
    if value is None and optional:
        return None
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"{label}: enter a number.")
    if value < minimum or (exclusive and value == minimum):
        raise ValueError(f"{label} must be {'greater than' if exclusive else 'at least'} {minimum}.")
    if maximum is not None and value > maximum:
        raise ValueError(f"{label} must be at most {maximum}.")
    if whole and value != int(value):
        raise ValueError(f"{label} must be a whole number.")
    return int(value) if whole else value


def text(payload, key, label):
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} is required.")
    return value.strip()


def day(payload):
    value = payload.get("date")
    if not value:
        return date.today()
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError("Date must use YYYY-MM-DD.") from None


def weight_unit(payload):
    if payload.get("unit") not in ("lb", "kg"):
        raise ValueError("Unit must be lb or kg.")
    return payload["unit"]


def read_rows(path):
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8-sig") as file:
        return [row for row in csv.DictReader(file) if row.get("date")]


def meal_records(items, foods, recorded=None):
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
        record = ConsumptionRecord.construct_consumption(food.name, amount, [food], cutoff=1.0)
        record.date = recorded or record.date
        records.append(record)
    return records


# --- Daily log ---

def get_log(config, query):
    weights = []
    for row in read_rows(config_path(config, "weight_csv")):
        try:
            weights.append({"date": row["date"][:10], "weight": float(row["weight"]), "unit": row["unit"]})
        except (TypeError, ValueError):
            continue
    workouts = [
        {key: row[key] for key in ("type", "weight", "unit", "reps")} | {"date": row["date"][:10]}
        for row in read_rows(config_path(config, "workout_csv"))
    ]
    return {
        "unit": config["weight"]["unit"],
        "weights": sorted(weights, key=lambda row: row["date"]),
        "workouts": sorted(workouts, key=lambda row: row["date"]),
        "batch_dir": str(config_path(config, "daily_batch_dir")),
    }


def log_weight(config, payload, foods):
    record = WeightRecord(
        date=day(payload),
        weight=number(payload, "weight", "Weight", exclusive=True),
        unit=weight_unit(payload),
    )
    record.to_csv(config_path(config, "weight_csv"))
    return {"message": f"Logged {record.weight:g} {record.unit} for {record.date}."}


def log_workout(config, payload, foods):
    sets = number(payload, "sets", "Sets", minimum=1, maximum=100, whole=True)
    record = WorkoutRecord(
        date=day(payload),
        type=text(payload, "exercise", "Exercise"),
        weight=number(payload, "load", "Load"),
        unit=weight_unit(payload),
        reps=number(payload, "reps", "Reps", minimum=1, whole=True),
    )
    for _ in range(sets):
        record.to_csv(config_path(config, "workout_csv"))
    return {"message": f"Logged {sets} × {record.reps} {record.type} for {record.date}."}


def log_food(config, payload, foods):
    recorded = day(payload)
    # Build every record first so an invalid food leaves the log untouched.
    records = meal_records(payload.get("items"), foods, recorded)
    for record in records:
        record.to_csv(config_path(config, "food_intake_csv"))
    calories = sum(record.calories for record in records)
    what = records[0].item if len(records) == 1 else f"{len(records)} foods"
    return {"message": f"Logged {what} ({calories:.0f} kcal) for {recorded}."}


def run_batch(config, payload, foods):
    dry_run = payload.get("dry_run") is not False
    with redirect_stdout(io.StringIO()):
        counts = import_batch(config_path(config, "daily_batch_dir"), config, dry_run=dry_run)
    if not any(counts.values()):
        return {"message": "The batch sheets are empty."}
    summary = ", ".join(f"{count} {label}" for label, count in counts.items())
    return {"message": f"Ready to import: {summary}." if dry_run else f"Imported {summary}."}


# --- Reports ---

def get_day(config, query):
    recorded = day(query)
    rows = read_rows(config_path(config, "food_intake_csv"))
    history = {}
    for row in rows:
        history[row["date"]] = history.get(row["date"], 0) + float(row["calories"])
    records = [ConsumptionRecord.from_csv_row(row) for row in rows if row["date"] == str(recorded)]
    return {
        "date": str(recorded),
        "entries": [
            {"item": r.item, "amount": r.amount, "calories": r.calories, "price": r.price}
            for r in records
        ],
        "total": asdict(day_stats(recorded, config)) | {"date": str(recorded)} if records else None,
        "history": [{"date": key, "calories": history[key]} for key in sorted(history, reverse=True)[:14]],
    }


def get_ranking(config, query):
    nutrient = query.get("nutrient", "protein")
    foods = parse_foods(config_path(config, "products_json"))
    return [
        {
            "name": food.name,
            "score": nutrient_per_dollar(food, nutrient),
            "unit": resolve_nutrient(food, nutrient).unit,
        }
        for food in sort_foods_by_nutrient_price(foods, nutrient)[:25]
    ]


# --- Fridge ---

def fridge_path(config):
    return config_path(config, "food_intake_csv").with_name("fridge.json")


def load_fridge(config):
    path = fridge_path(config)
    return Fridge.load_state(path) if path.exists() else Fridge()


def fridge_item(fridge, payload):
    """Find the item the user saw, refusing if the fridge changed since."""
    index = payload.get("index")
    if type(index) is int and 0 <= index < len(fridge.items):
        item = fridge.items[index]
        if item.meal.item == payload.get("item") and item.meal.amount == payload.get("remaining"):
            return item
    raise ValueError("The fridge has changed. Check the list and try again.")


def get_fridge(config, query):
    return [
        asdict(item.meal) | {"date": item.meal.date.isoformat()}
        for item in load_fridge(config).items
    ]


def fridge_add(config, payload, foods):
    meal = reduce(operator.add, meal_records(payload.get("items"), foods, day(payload)))
    meal.item = text(payload, "name", "Meal name")
    fridge = load_fridge(config)
    fridge.items.append(FridgeItem(meal=meal))
    fridge.save_state(fridge_path(config))
    return {"message": f"Added {meal.item} to the fridge."}


def fridge_eat(config, payload, foods):
    fridge = load_fridge(config)
    item = fridge_item(fridge, payload)
    amount = number(payload, "amount", "Amount", exclusive=True)
    if amount > item.meal.amount:
        raise ValueError(f"Only {item.meal.amount:g} is left.")
    recorded = day(payload)
    eaten = item.eat(amount)
    eaten.date = recorded
    eaten.to_csv(config_path(config, "food_intake_csv"))
    if item.meal.amount < 1e-6:
        fridge.items.remove(item)
    fridge.save_state(fridge_path(config))
    return {"message": f"Logged {amount:g} of {eaten.item} ({eaten.calories:.0f} kcal) for {recorded}."}


def fridge_remove(config, payload, foods):
    fridge = load_fridge(config)
    item = fridge_item(fridge, payload)
    fridge.items = [other for other in fridge.items if other is not item]
    fridge.save_state(fridge_path(config))
    return {"message": f"Removed {item.meal.item}. Nothing was logged."}


# --- Diet planner ---

METRICS = ("weight_kg", "height_cm", "age", "activity_level", "gender")
TARGETS = ("protein_intake", "carb_pct", "fat_pct")


def get_planner(config, query):
    return {key: config["metrics"][key] for key in METRICS} | {
        key: config["optimization"]["targets"][key] for key in TARGETS
    }


def make_plan(config, payload, foods):
    # scipy is only needed here, so the rest of the interface works without it.
    from scripts import food_lp
    from scripts.bound_utils import get_consumed_records

    config = deepcopy(config)
    for keys, section in ((METRICS, config["metrics"]), (TARGETS, config["optimization"]["targets"])):
        section.update({key: payload[key] for key in keys if key in payload})
    _validate_config(config, CONFIG_PATH)

    consumed = get_consumed_records(config)
    bounds = food_lp.build_lp_bounds(config)
    items = food_lp.load_unique_foods(config_path(config, "products_json"))
    A, b, _ = food_lp.build_lp_inputs(items, bounds)
    calories, _, _, _, cost, _ = food_lp.build_scipy_vectors(items)
    # The printed report is for the command line.
    with redirect_stdout(io.StringIO()):
        servings = food_lp.solve_with_scipy(
            items, bounds, A, b, calories, cost, **config["optimization"]["solver"]
        )
    if servings is None:
        raise ValueError("The solver could not find a plan with these targets.")

    selected = []
    for item, kcal, units in zip(items, calories, servings):
        if units <= 1e-6:
            continue
        serving, unit = extract_measurement(item.nutrients.per)
        amount = units * serving if serving else None
        selected.append({
            "name": item.name,
            "amount": amount,
            "unit": unit,
            "servings": float(units),
            "calories": float(kcal * units),
            # The solver weighs package prices. Show what the portion itself costs.
            "price": consumption_price(item, amount) if amount else None,
        })
    return {
        "target_calories": food_lp.estimate_maintanence(config),
        "consumed": [{"item": r.item, "amount": r.amount, "calories": r.calories} for r in consumed],
        "foods": selected,
        "constraints": food_lp.report_constraint_match(bounds, A, servings, verbose=False),
    }


# --- Catalog ---

# (form key, path under "nutrients", default unit)
FIELDS = [
    ("calories", ("calories",), "kcal"),
    *[
        (f"{group}.{name}", ("macronutrients", group, name), "g")
        for group, names in (
            ("fat", ("total", "saturates", "+ trans", "monounsaturates",
                     "polyunsaturates", "omega-3 fatty acids")),
            ("carbohydrate", ("total", "sugars", "fiber", "other carbohydrate")),
        )
        for name in names
    ],
    ("protein", ("macronutrients", "protein"), "g"),
    *[(name, ("macronutrients", name), "mg") for name in ("potassium", "cholesterol", "sodium")],
    *[
        (name, ("micronutrients_percent", name), "%")
        for name in (
            "vitamin a", "vitamin c", "vitamin d", "vitamin e", "vitamin k", "thiamine",
            "riboflavin", "niacin", "vitamin b6", "folate", "vitamin b12", "pantothenate",
            "biotin", "calcium", "iron", "phosphorus", "magnesium", "zinc", "selenium", "chromium",
        )
    ],
]


def plain(value):
    """Format without an exponent, which the catalog parser cannot read."""
    return f"{value:.6f}".rstrip("0").rstrip(".")


def current_quantity(nutrients, path):
    node = nutrients
    for part in path:
        node = node.get(part) if isinstance(node, dict) else None
    return parse_quantity(node) if isinstance(node, (str, int, float)) else None


def serving_of(product):
    return extract_measurement((product.get("nutrients") or {}).get("per") or "")


def comparison_of(product):
    first = (product.get("comparison_prices") or [{}])[0]
    return first.get("value"), re.sub(r"^(?:/|per\s+)\s*", "", first.get("unit") or "")


def find_products(config, name):
    with config_path(config, "products_json").open(encoding="utf-8") as file:
        root = json.load(file)["home"]

    def walk(node):
        yield from node.get("products", [])
        for child in node.get("subcategories", {}).values():
            yield from walk(child)

    return [product for product in walk(root) if product.get("name") == name]


def get_fields(config, query):
    return [{"key": key, "path": path, "unit": unit} for key, path, unit in FIELDS]


def get_food(config, query):
    products = find_products(config, query.get("name"))
    if not products:
        raise ValueError("This food is no longer in the catalog.")
    # The calculator uses the last entry when names repeat.
    product = products[-1]
    nutrients = product.get("nutrients") or {}
    values = {}
    for key, path, _ in FIELDS:
        quantity = current_quantity(nutrients, path)
        values[key] = quantity.value if quantity else None
    serving, unit = serving_of(product)
    comparison_value, comparison_unit = comparison_of(product)
    return {
        "matches": len(products),
        "name": product["name"],
        "price": product.get("price"),
        "serving": serving,
        "serving_unit": unit,
        "comparison_value": comparison_value,
        "comparison_unit": comparison_unit,
        "nutrients": values,
        "product_number": product.get("product_number"),
        "ingredients": (product.get("ingredients") or {}).get("raw"),
        "breadcrumb": product.get("breadcrumb") or [],
    }


def apply_form(product, payload):
    """Write changed form values into a raw product, keeping everything else as it was."""
    price = number(payload, "price", "Price", optional=True)
    if price != product.get("price"):
        product["price"] = price
        product["price_display"] = None if price is None else f"${price:.2f}"

    value = number(payload, "comparison_value", "Unit price", optional=True)
    unit = (payload.get("comparison_unit") or "").strip()
    if (value, unit) != comparison_of(product) and (value is not None or unit):
        if value is None or not re.fullmatch(r"(\d+(\.\d+)?)?\s*(kg|g|lb|oz|ml|l|ea)", unit, re.I):
            raise ValueError("Unit price needs an amount and a unit such as 100g, 1kg, 100ml or 1ea.")
        product["comparison_prices"] = [
            {"value": value, "unit": f"/ {unit}"}, *(product.get("comparison_prices") or [])[1:]
        ]

    serving = number(payload, "serving", "Serving size", exclusive=True)
    serving_unit = text(payload, "serving_unit", "Serving unit")
    if not re.fullmatch(r"[a-zA-Z]+", serving_unit):
        raise ValueError("Serving unit must be letters only, such as g or ml.")
    nutrients = product["nutrients"] = product.get("nutrients") or {}
    if (serving, serving_unit) != serving_of(product):
        nutrients["per"] = f"{plain(serving)} {serving_unit}"

    values = payload.get("nutrients")
    if not isinstance(values, dict) or values.get("calories") is None:
        raise ValueError("Calories are required.")
    for section in ("macronutrients", "micronutrients_percent"):
        nutrients[section] = nutrients.get(section) or {}
    for key, path, default_unit in FIELDS:
        new = number(values, key, key.replace(".", " ").capitalize(), optional=True)
        old = current_quantity(nutrients, path)
        if new == (old.value if old else None):
            continue
        node = nutrients
        for part in path[:-1]:
            if not isinstance(node.get(part), dict):
                node[part] = {}
            node = node[part]
        unit = (old.unit if old else None) or default_unit
        node[path[-1]] = None if new is None else f"{plain(new)} {unit}"


def writable_catalog(config):
    """Return the live catalog path, creating it from the backup on a fresh clone."""
    if SCRAPER.running:
        raise ValueError("The scraper is updating the catalog. Try again when it finishes.")
    path = config_path(config, "products_json")
    if path.suffix == ".bak":
        live = path.with_suffix("")
        shutil.copyfile(path, live)
        return live
    return path


def catalog_add(config, payload, foods):
    product = {"name": text(payload, "name", "Name")}
    apply_form(product, payload)
    add_food(product, writable_catalog(config))
    return {"message": f"Added {product['name']}."}


def catalog_update(config, payload, foods):
    name = text(payload, "name", "Name")
    if len(find_products(config, name)) > 1:
        raise ValueError(f"Several entries are named {name!r}, so they can't be edited here.")
    result = update_foods(
        name, lambda product: apply_form(product, payload),
        dry_run=False, expected_matches=1, path=writable_catalog(config),
    )
    return {"message": f"Saved {name}." if result["changed"] else "Nothing changed."}


def catalog_units(config, payload, foods):
    dry_run = payload.get("dry_run") is not False
    result = update_comparison_units(
        text(payload, "name", "Food"), text(payload, "new_unit", "New unit"),
        old_unit=(payload.get("old_unit") or "").strip() or None, dry_run=dry_run,
        path=config_path(config, "products_json") if dry_run else writable_catalog(config),
    )
    verb = "would change" if dry_run else "changed"
    message = f"{result['matched']} matching, {result['changed']} {verb}."
    for example in result["examples"]:
        before, after = (
            ", ".join(f"{p.get('value')} {p.get('unit')}" for p in example[side]["comparison_prices"])
            for side in ("before", "after")
        )
        message += f"\n{before} → {after}"
    return {"message": message, "changed": result["changed"]}


# --- Scraper ---

class Scraper:
    """Run auto_scrape.py in the background and keep its latest output."""

    def __init__(self):
        self.process = None
        self.output = deque(maxlen=40)

    @property
    def running(self):
        return self.process is not None and self.process.poll() is None

    def start(self):
        self.output.clear()
        options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {}
        self.process = subprocess.Popen(
            [sys.executable, "-u", "-c", RUN_SCRAPER, str(SCRAPER_SCRIPT)],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace",
            env=os.environ | {"PYTHONIOENCODING": "utf-8"}, **options,
        )
        threading.Thread(target=self.read, args=(self.process,), daemon=True).start()

    def read(self, process):
        for line in process.stdout:
            self.output.append(line.rstrip())

    def stop(self):
        if self.running:
            # An interrupt lets the script close its browser.
            self.process.send_signal(signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGINT)


SCRAPER = Scraper()


def read_queue(config):
    path = config_path(config, "nofrills_urls_txt")
    if not path.exists():
        return []
    return [line.strip() for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]


def write_queue(config, urls):
    if SCRAPER.running:
        raise ValueError("Wait for the scraper to finish before changing the queue.")
    config_path(config, "nofrills_urls_txt").write_text(
        "".join(f"{url}\n" for url in urls), encoding="utf-8"
    )


def is_product_url(config, url):
    parts = urlsplit(url)
    return (
        parts.scheme == "https"
        and parts.netloc == urlsplit(config["scraper"]["base_url"]).netloc
        and "/p/" in parts.path
    )


def get_scraper(config, query):
    return {
        "running": SCRAPER.running,
        "exit_code": SCRAPER.process.poll() if SCRAPER.process else None,
        "output": list(SCRAPER.output),
        "queue": [{"url": url, "valid": is_product_url(config, url)} for url in read_queue(config)],
    }


def scraper_queue(config, payload, foods):
    urls = text(payload, "urls", "Product links").split()
    for url in urls:
        if not is_product_url(config, url):
            raise ValueError(f"Not a No Frills product link: {url}")
    queue = read_queue(config)
    new = [url for url in dict.fromkeys(urls) if url not in queue]
    write_queue(config, queue + new)
    return {"message": f"Added {len(new)} to the queue."}


def scraper_remove(config, payload, foods):
    write_queue(config, [url for url in read_queue(config) if url != payload.get("url")])
    return {"message": "Removed from the queue."}


def scraper_start(config, payload, foods):
    queue = read_queue(config)
    if not queue:
        raise ValueError("Add a product link first.")
    if not all(is_product_url(config, url) for url in queue):
        raise ValueError("Remove the invalid entries from the queue first.")
    # Otherwise the scraper would start an empty catalog that hides the backup.
    writable_catalog(config)
    SCRAPER.start()
    return {"message": "Scraper started. A Chrome window may open."}


def scraper_stop(config, payload, foods):
    SCRAPER.stop()
    return {"message": "Stopping the scraper…"}


GET = {
    "/api/log": get_log,
    "/api/day": get_day,
    "/api/ranking": get_ranking,
    "/api/fridge": get_fridge,
    "/api/planner": get_planner,
    "/api/fields": get_fields,
    "/api/food": get_food,
    "/api/scraper": get_scraper,
}
POST = {
    "/api/log/weight": log_weight,
    "/api/log/workout": log_workout,
    "/api/log/food": log_food,
    "/api/log/batch": run_batch,
    "/api/fridge/add": fridge_add,
    "/api/fridge/eat": fridge_eat,
    "/api/fridge/remove": fridge_remove,
    "/api/plan": make_plan,
    "/api/catalog/add": catalog_add,
    "/api/catalog/update": catalog_update,
    "/api/catalog/units": catalog_units,
    "/api/scraper/queue": scraper_queue,
    "/api/scraper/remove": scraper_remove,
    "/api/scraper/start": scraper_start,
    "/api/scraper/stop": scraper_stop,
}
