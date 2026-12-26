"""Check the local UI adapter against the same records used in the notebook."""

from dataclasses import asdict
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from models.records import ConsumptionRecord
from scripts import meal_ui


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    path = tmp_path / "products.json"
    config = meal_ui.load_config()
    config["paths"]["products_json"] = str(path)
    monkeypatch.setattr(meal_ui, "load_config", lambda: config)

    def product(name, serving, calories):
        return {
            "name": name,
            "nutrients": {
                "per": serving,
                "calories": calories,
                "macronutrients": {"protein": "5 g", "fat": {"total": "1 g"}},
                "micronutrients_percent": {"iron": "7%"},
            },
        }

    products = [
        product("Milk powder", "30 g", "105 kcal"),
        product("Milk", "1 cup (250 ml)", "125 kcal"),
        product("Missing serving", "0 g", "0 kcal"),
    ]
    path.with_suffix(".json.bak").write_text(
        json.dumps({"home": {"products": products}}), encoding="utf-8"
    )
    return meal_ui.load_catalog()


def test_ui_reads_backup_without_writing(tmp_path, catalog):
    _, options = catalog
    assert [(item["name"], item["unit"]) for item in options] == [
        ("Milk powder", "g"), ("Milk", "ml"),
    ]
    assert [p.name for p in tmp_path.iterdir()] == ["products.json.bak"]


def test_ui_uses_exact_food_and_notebook_totals(catalog):
    foods, _ = catalog
    items = [{"name": "Milk", "amount": 127.5}, {"name": "Milk powder", "amount": 30}]
    result = meal_ui.calculate_meal(items, foods)
    milk = ConsumptionRecord.construct_consumption("Milk", 127.5, [foods["Milk"]], 1)
    powder = ConsumptionRecord.construct_consumption("Milk powder", 30, [foods["Milk powder"]], 1)
    total = milk + powder
    assert result["calories"] == [milk.calories, powder.calories]
    assert result["total"]["calories"] == total.calories
    assert result["total"]["macronutrients"] == asdict(total.macronutrients)
    assert result["total"]["micronutrients_percent"] == asdict(total.micronutrients_percent)
    assert json.loads(meal_ui.encode(result)) == result


@pytest.mark.parametrize("amount", [None, True, "12", -1, 0, float("inf"), float("nan")])
def test_ui_rejects_invalid_amounts(catalog, amount):
    foods, _ = catalog
    with pytest.raises(ValueError, match="amount"):
        meal_ui.calculate_meal([{"name": "Milk", "amount": amount}], foods)


def test_ui_rejects_unknown_food(catalog):
    foods, _ = catalog
    with pytest.raises(ValueError, match="no longer available"):
        meal_ui.calculate_meal([{"name": "Mil", "amount": 50}], foods)
