import csv
import json
import math
import subprocess
import sys
from dataclasses import asdict
from datetime import date, timedelta
from pathlib import Path


SRC_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC_ROOT))

from inputs.load_configs import load_config
from models.food import FoodItem
from models.lp_bounds import LPBounds, LPProfile, NutrientBounds
from models.records import zero_consumption_record
from scripts.bound_utils import (
    estimate_maintanence,
    get_ranges,
    life_stage_for_age,
)
from scripts.food_lp import (
    build_lp_bounds,
    build_lp_inputs,
    report_consumed_foods,
)


MICRONUTRIENTS = (
    "vitamin_a",
    "vitamin_c",
    "vitamin_d",
    "vitamin_e",
    "vitamin_k",
    "thiamine",
    "riboflavin",
    "niacin",
    "vitamin_b6",
    "folate",
    "vitamin_b12",
    "pantothenate",
    "biotin",
    "calcium",
    "iron",
    "phosphorus",
    "magnesium",
    "zinc",
    "selenium",
    "chromium",
)


EXPECTED_LP_BOUNDS = LPBounds(
    metrics=LPProfile(
        weight_kg=100,
        height_cm=183,
        age=22,
        activity_level="inactive",
        gender="male",
    ),
    life_stage="19–30 y",
    dri_nutrients={
        "carbohydrate_digestible": NutrientBounds(130, None),
        "protein": NutrientBounds(80, None),
        "omega_3_fatty_acids": NutrientBounds(1.6, None),
        "fiber": NutrientBounds(38, None),
        "potassium": NutrientBounds(3400, None),
        "sodium": NutrientBounds(1500, 2300),
    },
    nutrients={
        "calories": NutrientBounds(3114.31, 3114.31),
        "fat_total": NutrientBounds(103.81033333333332, 103.81033333333332),
        "saturates": NutrientBounds(),
        "trans": NutrientBounds(),
        "saturates_trans": NutrientBounds(None, 34.60344444444444),
        "monounsaturates": NutrientBounds(),
        "polyunsaturates": NutrientBounds(
            19.37792888888889,
            38.75585777777778,
        ),
        "omega_3_fatty_acids": NutrientBounds(1.6, None),
        "total_carbohydrate": NutrientBounds(272.502125, 272.502125),
        "carbohydrate_digestible": NutrientBounds(130, None),
        "sugars": NutrientBounds(None, 77.85775),
        "fiber": NutrientBounds(38, None),
        "other_carbohydrate": NutrientBounds(),
        "protein": NutrientBounds(200, 200),
        "potassium": NutrientBounds(3400, None),
        "cholesterol": NutrientBounds(),
        "sodium": NutrientBounds(1500, 2300),
        **{
            nutrient: NutrientBounds(70, 100)
            for nutrient in MICRONUTRIENTS
        },
    },
)


def test_maintenance_calculator_uses_configured_activity_level():
    config = load_config()
    assert math.isclose(estimate_maintanence(config), 3114.31)

    active_config = {
        **config,
        "metrics": {**config["metrics"], "activity_level": "active"},
    }
    assert math.isclose(estimate_maintanence(active_config), 3550.72)


def test_dri_age_groups_cover_lower_and_upper_boundaries():
    assert life_stage_for_age(9) == "9–13 y"
    assert life_stage_for_age(13) == "9–13 y"
    assert life_stage_for_age(14) == "14–18 y"
    assert life_stage_for_age(71) == ">70 y"


def test_dri_ranges_are_added_to_lp_constraints():
    config = load_config()
    lp_bounds = build_lp_bounds(config)
    assert lp_bounds == EXPECTED_LP_BOUNDS

    constraints = lp_bounds.constraints()
    constraint_by_key = {
        (constraint.nutrient, constraint.direction): constraint.limit
        for constraint in constraints
    }

    assert constraint_by_key[("carbohydrate_digestible", "lb")] == 130
    assert constraint_by_key[("protein", "lb")] == 200
    assert constraint_by_key[("protein", "ub")] == 200
    assert constraint_by_key[("sodium", "ub")] == 2300
    assert len(constraints) == len(constraint_by_key)

    food = FoodItem.from_dict({
        "name": "Test food",
        "nutrients": {
            "per": "100 g",
            "calories": "100cal",
            "macronutrients": {
                "fat": {"total": "1g"},
                "carbohydrate": {"total": "19g", "fiber": "3g"},
                "protein": "5g",
            },
        },
    })
    digestible_index = next(
        index
        for index, constraint in enumerate(constraints)
        if constraint.nutrient == "carbohydrate_digestible"
    )
    matrix, limits, _ = build_lp_inputs([food], lp_bounds)

    assert matrix[digestible_index, 0] == -16
    assert limits[digestible_index] == -130


def test_food_consumed_today_reduces_remaining_lp_bounds(tmp_path):
    config = load_config()
    intake_path = tmp_path / "food_intake.csv"
    config["paths"] = {
        **config["paths"],
        "food_intake_csv": str(intake_path),
    }
    fieldnames = (
        "date",
        "item",
        "amount",
        "calories",
        "macronutrients",
        "micronutrients_percent",
        "price",
    )

    def intake_row(record_date, calories, protein, calcium):
        record = zero_consumption_record(record_date)
        record.calories = calories
        record.macronutrients.protein.value = protein
        record.micronutrients_percent.calcium.value = calcium
        return {
            "date": record.date.isoformat(),
            "item": record.item,
            "amount": record.amount,
            "calories": record.calories,
            "macronutrients": json.dumps(asdict(record.macronutrients)),
            "micronutrients_percent": json.dumps(
                asdict(record.micronutrients_percent)
            ),
            "price": record.price,
        }

    with intake_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerow(intake_row(date.today(), 500, 30, 20))
        writer.writerow(
            intake_row(date.today() - timedelta(days=1), 9000, 500, 100)
        )

    calorie_target = estimate_maintanence(config)
    remaining_dri_protein = get_ranges(config)["protein"].lower_bound
    lp_bounds = build_lp_bounds(config)

    assert lp_bounds.nutrients["calories"] == NutrientBounds(
        calorie_target - 500,
        calorie_target - 500,
    )
    assert remaining_dri_protein == max(
        0.0,
        config["metrics"]["weight_kg"] * 0.8 - 30,
    )
    assert lp_bounds.nutrients["calcium"] == NutrientBounds(65, 80)


def test_consumed_food_report_is_omitted_when_empty(capsys):
    record = zero_consumption_record(date.today())
    record.item = "Chicken shawarma wrap"
    record.amount = 375
    record.calories = 729

    report_consumed_foods([record])
    output = capsys.readouterr().out
    assert "Consumed today:" in output
    assert "Chicken shawarma wrap" in output
    assert "375 logged" in output
    assert "729 kcal" in output

    report_consumed_foods([])
    assert capsys.readouterr().out == ""


def test_food_lp_imports_when_run_by_file_path_outside_source_root(tmp_path):
    script_path = SRC_ROOT / "scripts" / "food_lp.py"
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import runpy, sys; "
                "runpy.run_path(sys.argv[1], run_name='food_lp_import_check')"
            ),
            str(script_path),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
