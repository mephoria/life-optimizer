import math
import sys
from pathlib import Path
from urllib.parse import urlparse

import toml


CONFIG_PATH = Path(__file__).resolve().with_name("config.toml")


class ConfigError(ValueError):
    """Raised when the application configuration cannot be loaded or validated."""


def _table(config, path, errors):
    value = config
    for part in path:
        if not isinstance(value, dict):
            errors.append(f"[{'.'.join(path)}] must be a TOML table.")
            return {}
        if part not in value:
            errors.append(f"Missing required table [{'.'.join(path)}].")
            return {}
        value = value[part]
    if not isinstance(value, dict):
        errors.append(f"[{'.'.join(path)}] must be a TOML table.")
        return {}
    return value


def _check(
    table,
    table_name,
    field,
    expected,
    errors,
    *,
    required=True,
    minimum=None,
    minimum_exclusive=False,
    maximum=None,
    choices=None,
    allow_none=False,
):
    if field not in table:
        if required:
            errors.append(f"[{table_name}].{field}: required field is missing.")
        return None

    value = table[field]
    field_name = f"[{table_name}].{field}"
    if value is None and allow_none:
        return value

    if expected == "number":
        valid_type = (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
        )
    elif expected == "string":
        valid_type = isinstance(value, str) and bool(value.strip())
    else:
        valid_type = type(value) is expected

    if not valid_type:
        expected_name = expected if isinstance(expected, str) else expected.__name__
        errors.append(
            f"{field_name}: expected {expected_name}, received {value!r}."
        )
        return None

    if minimum is not None and (
        value <= minimum if minimum_exclusive else value < minimum
    ):
        comparison = "greater than" if minimum_exclusive else "at least"
        errors.append(
            f"{field_name}: must be {comparison} {minimum}; received {value!r}."
        )
    if maximum is not None and value > maximum:
        errors.append(f"{field_name}: must be at most {maximum}; received {value!r}.")
    if choices is not None and value not in choices:
        errors.append(
            f"{field_name}: expected one of {', '.join(map(repr, choices))}; "
            f"received {value!r}."
        )
    return value


def _validate_config(config, config_path):
    errors = []
    metrics = _table(config, ("metrics",), errors)
    weight = _table(config, ("weight",), errors)
    paths = _table(config, ("paths",), errors)
    scraper = _table(config, ("scraper",), errors)
    targets = _table(config, ("optimization", "targets"), errors)
    constraints = _table(config, ("optimization", "constraints"), errors)
    solver = _table(config, ("optimization", "solver"), errors)

    for field, minimum in (
        ("weight_kg", 0),
        ("height_cm", 0),
    ):
        _check(
            metrics, "metrics", field, "number", errors,
            minimum=minimum, minimum_exclusive=True,
        )
    _check(metrics, "metrics", "age", int, errors, minimum=9)
    _check(
        metrics, "metrics", "activity_level", "string", errors,
        choices=("inactive", "low_active", "active", "very_active"),
    )
    _check(
        metrics, "metrics", "gender", "string", errors,
        choices=("male", "female"),
    )

    _check(
        weight, "weight", "value", "number", errors,
        minimum=0, minimum_exclusive=True,
    )
    _check(
        weight, "weight", "unit", "string", errors,
        choices=("lb", "kg"),
    )

    for field in (
        "project_root",
        "products_json",
        "weight_csv",
        "food_intake_csv",
        "element_dri_json",
        "macronutrient_dri_json",
        "vitamin_dri_json",
        "failed_urls_csv",
        "scraper_log",
    ):
        _check(paths, "paths", field, "string", errors)
    project_root = paths.get("project_root")
    if isinstance(project_root, str) and project_root.strip():
        try:
            resolve_config_path(
                project_root,
                config_path,
                field_name="[paths].project_root",
                is_directory=True,
            )
        except ConfigError as exc:
            errors.append(str(exc))

    base_url = _check(scraper, "scraper", "base_url", "string", errors)
    search_url = _check(scraper, "scraper", "search_url", "string", errors)
    for field, value in (("base_url", base_url), ("search_url", search_url)):
        if value is not None:
            parsed_url = urlparse(value)
            if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
                errors.append(
                    f"[scraper].{field}: expected an absolute HTTP(S) URL; "
                    f"received {value!r}."
                )
    _check(scraper, "scraper", "page_start", int, errors, minimum=0)
    _check(scraper, "scraper", "page_end", int, errors, minimum=1)
    _check(scraper, "scraper", "headless", bool, errors)
    _check(scraper, "scraper", "use_subprocess", bool, errors)
    _check(scraper, "scraper", "browser_version_main", int, errors, minimum=1)
    _check(scraper, "scraper", "browser_restart_interval", int, errors, minimum=1)
    _check(scraper, "scraper", "retry_attempts", int, errors, minimum=1)
    _check(
        scraper, "scraper", "retry_base_timeout_seconds",
        "number", errors, minimum=0, minimum_exclusive=True,
    )
    _check(
        scraper, "scraper", "retry_timeout_jitter_min_seconds",
        int, errors, minimum=0,
    )
    _check(
        scraper, "scraper", "retry_timeout_jitter_max_seconds",
        int, errors, minimum=0,
    )
    _check(scraper, "scraper", "retry_delay_seconds", "number", errors, minimum=0)
    _check(
        scraper, "scraper", "product_wait_min_seconds",
        int, errors, minimum=0,
    )
    _check(
        scraper, "scraper", "product_wait_max_seconds",
        int, errors, minimum=0,
    )
    _check(scraper, "scraper", "product_detail_selector", "string", errors)
    _check(scraper, "scraper", "product_list_selector", "string", errors)
    _check(
        scraper, "scraper", "product_list_timeout_seconds",
        "number", errors, minimum=0, minimum_exclusive=True,
    )
    _check(scraper, "scraper", "stable_checks", int, errors, minimum=1)
    _check(
        scraper, "scraper", "poll_interval_seconds", "number", errors,
        minimum=0, minimum_exclusive=True,
    )

    page_start = scraper.get("page_start")
    page_end = scraper.get("page_end")
    if (
        isinstance(page_start, int)
        and not isinstance(page_start, bool)
        and isinstance(page_end, int)
        and not isinstance(page_end, bool)
        and page_end <= page_start
    ):
        errors.append("[scraper].page_end: must be greater than page_start.")

    for minimum_field, maximum_field in (
        ("retry_timeout_jitter_min_seconds", "retry_timeout_jitter_max_seconds"),
        ("product_wait_min_seconds", "product_wait_max_seconds"),
    ):
        minimum_value = scraper.get(minimum_field)
        maximum_value = scraper.get(maximum_field)
        if (
            isinstance(minimum_value, int)
            and not isinstance(minimum_value, bool)
            and isinstance(maximum_value, int)
            and not isinstance(maximum_value, bool)
            and maximum_value < minimum_value
        ):
            errors.append(
                f"[scraper].{maximum_field}: must be at least "
                f"{minimum_field}."
            )

    target_fields = {
        "protein_intake": ("number", 0, None),
        "protein_pct": ("number", 0, 100),
        "carb_pct": ("number", 0, 100),
        "fat_pct": ("number", 0, 100),
        "alpha_linolenic_acid_n3": ("number", 0, None),
        "total_fibre": ("number", 0, None),
        "potassium_lb": ("number", 0, None),
        "potassium_ub": ("number", 0, None),
        "sodium_lb": ("number", 0, None),
        "sodium_ub": ("number", 0, None),
    }
    for field, (expected, minimum, maximum) in target_fields.items():
        is_optional = field in {"potassium_ub"}
        _check(
            targets,
            "optimization.targets",
            field,
            expected,
            errors,
            required=not is_optional,
            minimum=minimum,
            minimum_exclusive=field in {"protein_intake", "protein_pct"},
            maximum=maximum,
            allow_none=is_optional,
        )
        if is_optional:
            targets.setdefault(field, None)

    macro_percentages = (
        targets.get("protein_pct"),
        targets.get("carb_pct"),
        targets.get("fat_pct"),
    )
    if all(isinstance(value, (int, float)) for value in macro_percentages):
        if not math.isclose(sum(macro_percentages), 100.0):
            errors.append(
                "[optimization.targets]: protein_pct, carb_pct, and fat_pct "
                "must sum to 100."
            )

    _check(
        constraints, "optimization.constraints", "macro_tolerance",
        "number", errors, minimum=0,
    )
    macro_tolerance = constraints.get("macro_tolerance")
    if (
        isinstance(macro_tolerance, (int, float))
        and not isinstance(macro_tolerance, bool)
        and macro_tolerance >= 1
    ):
        errors.append(
            "[optimization.constraints].macro_tolerance: must be less than 1."
        )
    for field in (
        "micronutrient_lower_pct_dv",
        "saturates_trans_upper_calorie_pct",
        "polyunsaturates_upper_calorie_pct",
        "polyunsaturates_lower_calorie_pct",
        "sugars_upper_calorie_pct",
    ):
        _check(
            constraints, "optimization.constraints", field,
            "number", errors, minimum=0, maximum=100,
        )
    _check(
        constraints, "optimization.constraints", "micronutrient_upper_pct_dv",
        "number", errors, minimum=0,
    )
    lower_pct = constraints.get("micronutrient_lower_pct_dv")
    upper_pct = constraints.get("micronutrient_upper_pct_dv")
    if (
        isinstance(lower_pct, (int, float))
        and isinstance(upper_pct, (int, float))
        and upper_pct < lower_pct
    ):
        errors.append(
            "[optimization.constraints].micronutrient_upper_pct_dv: must be "
            "at least micronutrient_lower_pct_dv."
        )
    for nutrient in ("potassium", "sodium"):
        lower = targets.get(f"{nutrient}_lb")
        upper = targets.get(f"{nutrient}_ub")
        if (
            isinstance(lower, (int, float))
            and isinstance(upper, (int, float))
            and upper < lower
        ):
            errors.append(
                f"[optimization.targets].{nutrient}_ub: must be at least "
                f"{nutrient}_lb."
            )

    _check(
        solver, "optimization.solver", "max_units_per_food",
        "number", errors, minimum=0, minimum_exclusive=True,
    )
    _check(solver, "optimization.solver", "w_cal", "number", errors, minimum=0)
    _check(solver, "optimization.solver", "w_cost", "number", errors, minimum=0)
    _check(solver, "optimization.solver", "fallback_to_soft", bool, errors)
    _check(
        solver, "optimization.solver", "violation_weight",
        "number", errors, minimum=0, minimum_exclusive=True,
    )
    weights = (solver.get("w_cal"), solver.get("w_cost"))
    if all(isinstance(value, (int, float)) for value in weights) and sum(weights) == 0:
        errors.append(
            "[optimization.solver]: w_cal and w_cost cannot both be zero."
        )

    if errors:
        raise ConfigError("Invalid configuration:\n- " + "\n- ".join(errors))


def load_config(config_path=CONFIG_PATH):
    """Load and validate the project TOML configuration."""
    config_path = Path(config_path)
    try:
        config = toml.load(config_path)
    except FileNotFoundError as exc:
        raise ConfigError(f"Configuration file not found: {config_path}") from exc
    except toml.TomlDecodeError as exc:
        raise ConfigError(f"Invalid TOML in {config_path}: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise ConfigError(
            f"Configuration file is not valid UTF-8: {config_path}"
        ) from exc
    except OSError as exc:
        raise ConfigError(f"Cannot read configuration file {config_path}: {exc}") from exc

    _validate_config(config, config_path)
    return config


def resolve_config_path(
    value,
    config_path=CONFIG_PATH,
    field_name="path",
    *,
    must_exist=False,
    is_directory=False,
):
    """Resolve a configured path relative to the configuration file."""
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{field_name}: expected a non-empty path string.")

    path = Path(value).expanduser()
    if not path.is_absolute():
        path = Path(config_path).resolve().parent / path
    path = path.resolve()

    if is_directory and not path.is_dir():
        raise ConfigError(f"{field_name}: directory does not exist: {path}")
    if must_exist and not path.is_file():
        raise ConfigError(f"{field_name}: file does not exist: {path}")

    return path


if __name__ == "__main__":
    try:
        load_config()
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    print(f"Configuration is valid: {CONFIG_PATH}")