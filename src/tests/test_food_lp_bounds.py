import sys
from pathlib import Path


SRC_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC_ROOT))

from inputs.load_configs import load_config
from models.food import FoodItem
from scripts.bound_utils import _life_stage, get_ranges
from scripts.food_lp import (
    build_constraint_specs,
    build_lp_inputs,
    compute_targets,
)


def test_dri_age_groups_cover_lower_and_upper_boundaries():
    assert _life_stage(9) == "9–13 y"
    assert _life_stage(13) == "9–13 y"
    assert _life_stage(14) == "14–18 y"
    assert _life_stage(71) == ">70 y"


def test_dri_ranges_are_added_to_lp_constraints():
    config = load_config()
    optimization = config["optimization"]
    dri_ranges = get_ranges(config)
    targets = compute_targets(**optimization["targets"])
    specs = build_constraint_specs(
        targets,
        **optimization["constraints"],
        dri_ranges=dri_ranges,
    )
    spec_by_key = {
        (nutrient, direction): limit
        for nutrient, direction, limit in specs
    }

    assert dri_ranges["protein"]["lower_bound"] == (
        0.8 * config["metrics"]["weight_kg"]
    )
    assert spec_by_key[("carbohydrate_digestible", "lb")] == 130
    assert spec_by_key[("protein", "lb")] == max(
        targets.protein_g,
        dri_ranges["protein"]["lower_bound"],
    )
    assert spec_by_key[("sodium", "ub")] == min(
        optimization["targets"]["sodium_ub"],
        dri_ranges["sodium"]["upper_bound"],
    )
    assert len(specs) == len(spec_by_key)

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
    matrix, limits, _ = build_lp_inputs(
        [food],
        [("carbohydrate_digestible", "lb", 130)],
    )

    assert matrix.tolist() == [[-16.0]]
    assert limits.tolist() == [-130]
