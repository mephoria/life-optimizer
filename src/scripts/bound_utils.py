import csv
import json
import sys
from dataclasses import fields
from datetime import date
from pathlib import Path

SOURCE_ROOT = Path(__file__).resolve().parents[1]
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from inputs.load_configs import load_config, resolve_config_path
from models.lp_bounds import NutrientBounds
from models.records import ConsumptionRecord


_DRI_SOURCES = (
    (
        "macronutrient_dri_json",
        "macronutrients",
        (
            ("carbohydrate_digestible", "carbohydrate_digestible", "g/day"),
            ("total_protein", "protein", "g/kg/day"),
            ("alpha_linolenic_acid_n3", "omega_3_fatty_acids", "g/day"),
            ("total_fibre", "fiber", "g/day"),
        ),
    ),
    (
        "element_dri_json",
        "elements",
        (
            ("potassium", "potassium", "mg/day"),
            ("sodium", "sodium", "mg/day"),
        ),
    ),
)

def _quantity_value(quantity) -> float:
    if quantity is None or quantity.value is None:
        return 0.0
    return float(quantity.value)


def _field_value(parent, field: str) -> float:
    return _quantity_value(getattr(parent, field, None))


def _record_nutrients(record: ConsumptionRecord) -> dict[str, float]:
    macros = record.macronutrients
    fat = getattr(macros, "fat", None)
    carbohydrate = getattr(macros, "carbohydrate", None)

    saturates = _field_value(fat, "saturates")
    trans = _field_value(fat, "trans")
    total_carbohydrate = _field_value(carbohydrate, "total")
    fiber = _field_value(carbohydrate, "fiber")
    values = {
        "calories": float(record.calories),
        "fat_total": _field_value(fat, "total"),
        "saturates": saturates,
        "trans": trans,
        "saturates_trans": saturates + trans,
        "monounsaturates": _field_value(fat, "monounsaturates"),
        "polyunsaturates": _field_value(fat, "polyunsaturates"),
        "omega_3_fatty_acids": _field_value(fat, "omega_3_fatty_acids"),
        "total_carbohydrate": total_carbohydrate,
        "sugars": _field_value(carbohydrate, "sugars"),
        "fiber": fiber,
        "other_carbohydrate": _field_value(
            carbohydrate, "other_carbohydrate"
        ),
        "carbohydrate_digestible": max(0.0, total_carbohydrate - fiber),
        "protein": _field_value(macros, "protein"),
        "potassium": _field_value(macros, "potassium"),
        "cholesterol": _field_value(macros, "cholesterol"),
        "sodium": _field_value(macros, "sodium"),
    }
    micros = record.micronutrients_percent
    if micros is not None:
        values.update({
            field.name: _field_value(micros, field.name)
            for field in fields(micros)
        })
    return values


def get_consumed_records(config=None) -> list[ConsumptionRecord]:
    """Return today's food intake records."""
    config = load_config() if config is None else config
    intake_path = resolve_config_path(
        config["paths"]["food_intake_csv"],
        field_name="[paths].food_intake_csv",
    )
    if not intake_path.exists():
        return []

    required_columns = {
        "date",
        "item",
        "amount",
        "calories",
        "macronutrients",
        "micronutrients_percent",
    }
    records = []
    today = date.today()
    with intake_path.open("r", newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames is None:
            raise ValueError(f"{intake_path}: food intake CSV is empty.")
        missing_columns = required_columns.difference(reader.fieldnames)
        if missing_columns:
            missing = ", ".join(sorted(missing_columns))
            raise ValueError(
                f"{intake_path}: food intake CSV is missing columns: {missing}."
            )

        for line_number, row in enumerate(reader, start=2):
            if row is None or not any(
                value and value.strip() for value in row.values()
            ):
                continue
            try:
                recorded_date = date.fromisoformat(row["date"])
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    f"{intake_path} row {line_number}: date must use YYYY-MM-DD."
                ) from exc
            if recorded_date != today:
                continue

            try:
                record = ConsumptionRecord.from_csv_row(row)
            except (AttributeError, KeyError, TypeError, ValueError) as exc:
                raise ValueError(
                    f"{intake_path} row {line_number}: invalid food intake "
                    f"record: {exc}"
                ) from exc
            records.append(record)

    return records


def get_consumed_nutrients(config=None) -> dict[str, float]:
    """Return today's logged intake, summed in the LP's nutrient units."""
    consumed: dict[str, float] = {}
    for record in get_consumed_records(config):
        nutrients = _record_nutrients(record)
        for nutrient, amount in nutrients.items():
            consumed[nutrient] = consumed.get(nutrient, 0.0) + amount

    return consumed


def remaining_bound(bound: float | None, consumed: float) -> float | None:
    """Reduce a daily limit by consumed nutrients, with a floor of zero."""
    if bound is None:
        return None
    return max(0.0, bound - consumed)


def read_toml():
    config = load_config()
    metrics = config["metrics"]
    weight_kg = metrics["weight_kg"]
    height_cm = metrics["height_cm"]
    age = metrics["age"]
    activity_level = metrics["activity_level"]
    gender = metrics["gender"]

    return weight_kg, height_cm, age, activity_level, gender

def estimate_maintanence(config=None):
    """https://www.canada.ca/en/health-canada/services/food-nutrition/healthy-eating/dietary-reference-intakes/tables/equations-estimate-energy-requirement.html

    This website has been used to determine EER(estimate of energy requirement).
    """

    config = load_config() if config is None else config
    metrics = config["metrics"]
    weight_kg = metrics["weight_kg"]
    height_cm = metrics["height_cm"]
    age = metrics["age"]
    activity_level = metrics["activity_level"]

    if activity_level == "inactive":
        maintenance = (
            753.07 - (10.83 * age) + (6.50 * height_cm) + (14.10 * weight_kg)
        )
    elif activity_level == "low_active":
        maintenance = (
            581.47 - (10.83 * age) + (8.30 * height_cm) + (14.94 * weight_kg)
        )
    elif activity_level == "active":
        maintenance = (
            1004.82 - (10.83 * age) + (6.52 * height_cm) + (15.91 * weight_kg)
        )
    elif activity_level == "very_active":
        maintenance = (
            -517.88 - (10.83 * age) + (15.61 * height_cm) + (19.11 * weight_kg)
        )
    else:
        raise ValueError(f"Unsupported activity_level: {activity_level!r}.")

    if maintenance <= 0:
        raise ValueError(f"Estimated calorie requirement must be positive: {maintenance}.")
    return maintenance


def life_stage_for_age(age: int) -> str:
    if age <= 13:
        return "9–13 y"
    if age <= 18:
        return "14–18 y"
    if age <= 30:
        return "19–30 y"
    if age <= 50:
        return "31–50 y"
    if age <= 70:
        return "51–70 y"
    return ">70 y"


def _dri_amount(value, weight_kg: float) -> float | None:
    if isinstance(value, dict):
        per_kg = value.get("g_per_kg")
        if per_kg is not None:
            return per_kg * weight_kg
        value = value.get("g_per_day")

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def get_ranges(
    config=None,
    *,
    consumed_nutrients: dict[str, float] | None = None,
) -> dict[str, NutrientBounds]:
    """Return Health Canada DRI bounds for nutrients measured in LP units.

    Food micronutrients are stored as label %DV, so their absolute DRI amounts
    are intentionally excluded here; those limits remain configured in %DV.
    """
    config = load_config() if config is None else config
    if consumed_nutrients is None:
        consumed_nutrients = get_consumed_nutrients(config)
    metrics = config["metrics"]
    age = metrics["age"]
    gender = f"{metrics['gender']}s"
    stage = life_stage_for_age(age)
    bounds: dict[str, NutrientBounds] = {}

    for path_field, section, nutrients in _DRI_SOURCES:
        data_path = resolve_config_path(
            config["paths"][path_field],
            field_name=f"[paths].{path_field}",
            must_exist=True,
        )
        with data_path.open("r", encoding="utf-8") as f:
            data = json.load(f)

        for source_name, nutrient, expected_unit in nutrients:
            record = data[section][source_name]
            actual_unit = record.get("unit", record.get("unit_primary"))
            if actual_unit != expected_unit:
                raise ValueError(
                    f"[paths].{path_field}: unexpected unit for "
                    f"{source_name!r}: {actual_unit!r}; expected "
                    f"{expected_unit!r}."
                )

            values = record["values"][gender][stage]
            lower_bound = _dri_amount(values.get("RDA_AI"), metrics["weight_kg"])
            if lower_bound is None:
                lower_bound = _dri_amount(values.get("AI"), metrics["weight_kg"])
            upper_bound = _dri_amount(values.get("UL"), metrics["weight_kg"])
            if lower_bound is not None or upper_bound is not None:
                bounds[nutrient] = NutrientBounds(
                    lower_bound=remaining_bound(
                        lower_bound,
                        consumed_nutrients.get(nutrient, 0.0),
                    ),
                    upper_bound=remaining_bound(
                        upper_bound,
                        consumed_nutrients.get(nutrient, 0.0),
                    ),
                )

    return bounds



if __name__ == "__main__":
    print(get_ranges())