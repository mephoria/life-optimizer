"""Check the interface's write actions on temporary data files."""

from datetime import date
import http.client
import json
from pathlib import Path
import shutil
import sys
import threading
import time

import pytest

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))

from scripts import meal_ui, ui_api

TODAY = date.today().isoformat()


@pytest.fixture
def server(tmp_path, monkeypatch):
    config = meal_ui.load_config()
    for field in ("products_json", "nofrills_urls_txt", "weight_csv", "workout_csv", "food_intake_csv"):
        config["paths"][field] = str(tmp_path / Path(config["paths"][field]).name)
    config["paths"]["daily_batch_dir"] = str(tmp_path / "batch")
    monkeypatch.setattr(meal_ui, "load_config", lambda: config)
    shutil.copy(SOURCE / "data" / "products.json.bak", tmp_path / "products.json.bak")
    # No trailing newline, like the real file.
    (tmp_path / "workouts.csv").write_text("date,type,weight,unit,reps\n2026-10-04,Squat,40.0,lb,8")

    with meal_ui.ThreadingHTTPServer(("127.0.0.1", 0), meal_ui.MealHandler) as server:
        server.catalog = meal_ui.Catalog()
        threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()

        def call(path, payload=None, headers=None):
            connection = http.client.HTTPConnection("127.0.0.1", server.server_port)
            body = None if payload is None else json.dumps(payload)
            connection.request(
                "GET" if payload is None else "POST", path, body,
                {"Content-Type": "application/json"} | (headers or {}),
            )
            response = connection.getresponse()
            data = response.read()
            return response.status, json.loads(data) if response.status in (200, 400) else None

        yield call
        server.shutdown()


def test_logs_weight_and_workout(server):
    assert server("/api/log/weight", {"weight": 200.5, "unit": "lb", "date": TODAY})[0] == 200
    workout = {"exercise": "Squat", "load": 50, "unit": "lb", "reps": 5, "sets": 2, "date": TODAY}
    assert server("/api/log/workout", workout)[0] == 200
    log = server("/api/log")[1]
    assert log["weights"] == [{"date": TODAY, "weight": 200.5, "unit": "lb"}]
    assert [(row["date"], row["reps"]) for row in log["workouts"]] == [
        ("2026-10-04", "8"), (TODAY, "5"), (TODAY, "5"),
    ]


@pytest.mark.parametrize("change", [{"weight": 0}, {"weight": "9"}, {"unit": "st"}, {"date": "soon"}])
def test_rejects_invalid_weight(server, tmp_path, change):
    assert server("/api/log/weight", {"weight": 200, "unit": "lb"} | change)[0] == 400
    assert not (tmp_path / "weight.csv").exists()


def test_logs_all_foods_or_none(server, tmp_path):
    bad = [{"name": "2% Milk", "amount": 250}, {"name": "Nope", "amount": 1}]
    assert server("/api/log/food", {"items": bad})[0] == 400
    assert not (tmp_path / "food_intake.csv").exists()
    assert server("/api/log/food", {"items": bad[:1], "date": TODAY})[0] == 200
    day = server(f"/api/day?date={TODAY}")[1]
    assert day["total"]["calories"] == day["entries"][0]["calories"] == 130


def test_fridge_portions(server):
    items = [{"name": "2% Milk", "amount": 500}]
    assert server("/api/fridge/add", {"name": "Milk jug", "items": items})[0] == 200
    seen = {"index": 0, "item": "Milk jug", "remaining": 500}
    assert server("/api/fridge/eat", seen | {"amount": 501})[0] == 400
    assert server("/api/fridge/eat", seen | {"amount": 200})[0] == 200
    # Repeating the request from a stale page must not log the portion twice.
    assert server("/api/fridge/eat", seen | {"amount": 200})[0] == 400
    assert server("/api/fridge")[1][0]["amount"] == 300
    assert len(server("/api/day")[1]["entries"]) == 1


def test_catalog_add_and_edit(server, tmp_path):
    food = {
        "name": "Test bar", "serving": 50, "serving_unit": "g", "price": 2,
        "comparison_value": 4, "comparison_unit": "100g",
        "nutrients": {"calories": 200, "protein": 10, "fat.+ trans": 0.5, "iron": 6},
    }
    assert server("/api/catalog/add", food)[0] == 200
    assert (tmp_path / "products.json").exists()
    assert server("/api/catalog/add", food)[0] == 400
    assert "Test bar" in [option["name"] for option in server("/api/foods")[1]]
    food["nutrients"]["protein"] = 12
    assert server("/api/catalog/update", food)[0] == 200
    saved = server("/api/food?name=Test%20bar")[1]
    assert saved["nutrients"]["protein"] == 12 and saved["nutrients"]["fat.+ trans"] == 0.5


def test_edit_keeps_untouched_fields(server, tmp_path):
    name = "Whole Wheat Large Tortillas"
    before = ui_api.find_products({"paths": {"products_json": str(tmp_path / "products.json.bak")}}, name)[0]
    form = server("/api/food?name=Whole%20Wheat%20Large%20Tortillas")[1]
    form["nutrients"]["protein"] = 7
    assert server("/api/catalog/update", form)[0] == 200
    after = ui_api.find_products({"paths": {"products_json": str(tmp_path / "products.json")}}, name)[0]
    before["nutrients"]["macronutrients"]["protein"] = "7 g"
    assert after["nutrients"]["macronutrients"].pop("protein").replace(" ", "") == "7g"
    del before["nutrients"]["macronutrients"]["protein"]
    assert after == before


def test_plan_and_ranking(server):
    pytest.importorskip("scipy")
    status, plan = server("/api/plan", server("/api/planner")[1])
    assert status == 200 and plan["foods"] and plan["constraints"]
    assert server("/api/plan", {"carb_pct": 90, "fat_pct": 90})[0] == 400
    scores = [row["score"] for row in server("/api/ranking?nutrient=protein")[1]]
    assert scores and scores == sorted(scores, reverse=True)


def test_batch_and_queue(server, tmp_path):
    assert "empty" in server("/api/log/batch", {"dry_run": True})[1]["message"]
    (tmp_path / "batch" / "weight.csv").write_text("date,weight,unit\n,190,lb\n")
    server("/api/log/batch", {"dry_run": True})
    assert server("/api/log")[1]["weights"] == []
    server("/api/log/batch", {"dry_run": False})
    assert server("/api/log")[1]["weights"][0]["weight"] == 190

    assert server("/api/scraper/queue", {"urls": "https://example.com/p/1"})[0] == 400
    url = "https://www.nofrills.ca/en/apples/p/1_EA"
    assert server("/api/scraper/queue", {"urls": f"{url}\n{url}"})[0] == 200
    assert [row["url"] for row in server("/api/scraper")[1]["queue"]] == [url]


def test_scraper_runs_and_stops(server, tmp_path, monkeypatch):
    script = tmp_path / "scrape.py"
    script.write_text(
        "import time\nprint('started')\ntry:\n    time.sleep(30)\nfinally:\n    print('closed browser')\n"
    )
    monkeypatch.setattr(ui_api, "SCRAPER_SCRIPT", script)
    monkeypatch.setattr(ui_api, "SCRAPER", ui_api.Scraper())

    def wait_for(ready):
        deadline = time.monotonic() + 10
        while not ready(state := server("/api/scraper")[1]):
            assert time.monotonic() < deadline, state
            time.sleep(0.05)

    url = "https://www.nofrills.ca/en/apples/p/1_EA"
    server("/api/scraper/queue", {"urls": url})
    assert server("/api/scraper/start", {})[0] == 200
    wait_for(lambda state: "started" in state["output"])
    # The scraper must extend the existing catalog, and nothing else may write meanwhile.
    assert (tmp_path / "products.json").exists()
    assert server("/api/scraper/start", {})[0] == 400
    assert server("/api/scraper/remove", {"url": url})[0] == 400
    server("/api/scraper/stop", {})
    wait_for(lambda state: not state["running"] and "closed browser" in state["output"])


@pytest.mark.parametrize("headers", [{"Host": "evil.example"}, {"Origin": "http://evil.example"}])
def test_refuses_other_websites(server, headers):
    assert server("/api/log/weight", {"weight": 1, "unit": "lb"}, headers)[0] == 403
    assert server("/api/log", None, headers)[0] == 403


def test_requires_json(server):
    assert server("/api/log/weight", {"weight": 1, "unit": "lb"}, {"Content-Type": "text/plain"})[0] == 400
