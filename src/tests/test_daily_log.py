import csv
import json
import sys
from pathlib import Path

import pytest


SRC_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC_ROOT))

from inputs.load_configs import load_config
from scripts.daily_log import BatchInputError, import_batch


def _write_csv(path, headers, rows):
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(headers)
        writer.writerows(rows)


def _test_config(tmp_path, batch_dir):
    catalog_path = tmp_path / "products.json"
    catalog_path.write_text(
        json.dumps({
            "home": {
                "label": "Home",
                "subcategories": {},
                "products": [{
                    "name": "Test food",
                    "price": 2,
                    "comparison_prices": [{"value": 2, "unit": "/ 100g"}],
                    "nutrients": {
                        "per": "100 g",
                        "calories": "120 kcal",
                        "macronutrients": {
                            "fat": {"total": "2 g"},
                            "carbohydrate": {
                                "total": "10 g",
                                "fiber": "1 g",
                            },
                            "protein": "5 g",
                        },
                        "micronutrients_percent": {"calcium": "10%"},
                    },
                }],
            },
        }),
        encoding="utf-8",
    )
    config = load_config()
    config["paths"] = {
        **config["paths"],
        "daily_batch_dir": str(batch_dir),
        "products_json": str(catalog_path),
        "weight_csv": str(tmp_path / "weight.csv"),
        "workout_csv": str(tmp_path / "workouts.csv"),
        "food_intake_csv": str(tmp_path / "food_intake.csv"),
    }
    return config


def test_import_batch_writes_and_archives_all_record_types(tmp_path):
    batch_dir = tmp_path / "inbox"
    batch_dir.mkdir()
    _write_csv(
        batch_dir / "weight.csv",
        ("date", "weight", "unit"),
        (("2026-12-25", "72.5", "kg"),),
    )
    _write_csv(
        batch_dir / "workouts.csv",
        ("date", "exercise", "load", "unit", "reps", "sets"),
        (("2026-12-25", "Squat", "80", "kg", "5", "3"),),
    )
    _write_csv(
        batch_dir / "food.csv",
        ("date", "item", "amount", "unit"),
        (("2026-12-25", "Test food", "50", "g"),),
    )
    config = _test_config(tmp_path, batch_dir)

    counts = import_batch(batch_dir, config)

    assert counts == {"weight": 1, "workout sets": 3, "food": 1}
    with (tmp_path / "weight.csv").open(encoding="utf-8") as file:
        assert len(list(csv.DictReader(file))) == 1
    with (tmp_path / "workouts.csv").open(encoding="utf-8") as file:
        assert len(list(csv.DictReader(file))) == 3
    with (tmp_path / "food_intake.csv").open(encoding="utf-8") as file:
        food_rows = list(csv.DictReader(file))
    assert food_rows[0]["item"] == "Test food"
    assert float(food_rows[0]["calories"]) == 60

    processed_batches = list((batch_dir / "processed").iterdir())
    assert len(processed_batches) == 1
    assert {path.name for path in processed_batches[0].iterdir()} == {
        "weight.csv",
        "workouts.csv",
        "food.csv",
    }
    assert (batch_dir / "weight.csv").read_text(encoding="utf-8").strip() == (
        "date,weight,unit"
    )


def test_dry_run_validates_without_writing_or_archiving(tmp_path):
    batch_dir = tmp_path / "inbox"
    batch_dir.mkdir()
    _write_csv(
        batch_dir / "weight.csv",
        ("date", "weight", "unit"),
        (("", "72.5", ""),),
    )
    config = _test_config(tmp_path, batch_dir)

    counts = import_batch(batch_dir, config, dry_run=True)

    assert counts["weight"] == 1
    assert not (tmp_path / "weight.csv").exists()
    assert not (batch_dir / "processed").exists()
    with (batch_dir / "weight.csv").open(encoding="utf-8") as file:
        assert len(list(csv.DictReader(file))) == 1


def test_invalid_batch_does_not_write_or_archive(tmp_path):
    batch_dir = tmp_path / "inbox"
    batch_dir.mkdir()
    _write_csv(
        batch_dir / "weight.csv",
        ("date", "weight", "unit"),
        (("not-a-date", "72.5", "kg"),),
    )
    config = _test_config(tmp_path, batch_dir)

    with pytest.raises(BatchInputError, match="weight.csv row 2"):
        import_batch(batch_dir, config)

    assert not (tmp_path / "weight.csv").exists()
    assert not (batch_dir / "processed").exists()
