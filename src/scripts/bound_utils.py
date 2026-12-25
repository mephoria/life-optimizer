import json

from inputs.load_configs import load_config, resolve_config_path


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


def read_toml():
    config = load_config()
    metrics = config["metrics"]
    weight_kg = metrics["weight_kg"]
    height_cm = metrics["height_cm"]
    age = metrics["age"]
    activity_level = metrics["activity_level"]
    gender = metrics["gender"]

    return weight_kg, height_cm, age, activity_level, gender

def estimate_maintanence():
    """https://www.canada.ca/en/health-canada/services/food-nutrition/healthy-eating/dietary-reference-intakes/tables/equations-estimate-energy-requirement.html

    This website has been used to determine EER(estimate of energy requirement).
    """

    weight_kg, height_cm, age, activity_level, _ = read_toml()

    if activity_level:
        if activity_level == 'inactive':
            maintanence = 753.07 - (10.83 * age) + (6.50 * height_cm) + (14.10 * weight_kg)
        if activity_level == 'low_active':
            maintanence = 581.47 - (10.83 * age) + (8.30 * height_cm) + (14.94 * weight_kg)
        if activity_level == 'active':
            maintanence = 1,004.82 - (10.83 * age) + (6.52 * height_cm) + (15.91 * weight_kg)
        if activity_level == 'very_active':
            maintanence = -517.88 - (10.83 * age) + (15.61 * height_cm) + (19.11 * weight_kg)

        return maintanence
    else:
        raise ValueError('Missing activity_level.')


def _life_stage(age):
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


def _dri_amount(value, weight_kg):
    if isinstance(value, dict):
        per_kg = value.get("g_per_kg")
        if per_kg is not None:
            return per_kg * weight_kg
        value = value.get("g_per_day")

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def get_ranges(config=None):
    """Return Health Canada DRI bounds for nutrients measured in LP units.

    Food micronutrients are stored as label %DV, so their absolute DRI amounts
    are intentionally excluded here; those limits remain configured in %DV.
    """
    config = load_config() if config is None else config
    metrics = config["metrics"]
    age = metrics["age"]
    gender = f"{metrics['gender']}s"
    stage = _life_stage(age)
    bounds = {}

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
                bounds[nutrient] = {
                    "lower_bound": lower_bound,
                    "upper_bound": upper_bound,
                }

    return bounds



if __name__ == "__main__":
    print(get_ranges())