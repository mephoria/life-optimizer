import argparse
import csv
from datetime import date, datetime
import math
from pathlib import Path
import shutil
import sys

SOURCE_ROOT = Path(__file__).resolve().parents[1]
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from inputs.load_configs import load_config, resolve_config_path
from models.food import (
    FoodItem,
    extract_measurement,
    parse_foods,
)
from models.records import ConsumptionRecord, WeightRecord, WorkoutRecord

BATCH_COLUMNS = {
    "weight.csv": ("date", "weight", "unit"),
    "workouts.csv": ("date", "exercise", "load", "unit", "reps", "sets"),
    "food.csv": ("date", "item", "amount", "unit"),
}


class BatchInputError(ValueError):
    """Raised when one or more batch CSV rows are invalid."""


def _configured_path(config, field):
    return resolve_config_path(
        config["paths"][field],
        field_name=f"[paths].{field}",
    )


def _ensure_batch_templates(batch_dir):
    batch_dir.mkdir(parents=True, exist_ok=True)
    for filename, columns in BATCH_COLUMNS.items():
        path = batch_dir / filename
        if not path.exists():
            with path.open("w", newline="", encoding="utf-8") as file:
                csv.writer(file).writerow(columns)


def _read_batch_rows(path, expected_columns, errors):
    with path.open("r", newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames != list(expected_columns):
            errors.append(
                f"{path.name}: expected columns "
                f"{', '.join(expected_columns)}; found "
                f"{', '.join(reader.fieldnames or []) or '(none)'}."
            )
            return []

        rows = []
        for line_number, row in enumerate(reader, start=2):
            if row is None or not any(
                value and value.strip() for value in row.values()
            ):
                continue
            rows.append((line_number, row))
        return rows


def _parse_date(value, line_number, filename):
    if not value or not value.strip():
        return date.today()
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise ValueError(
            f"{filename} row {line_number}: date must use YYYY-MM-DD."
        ) from exc


def _parse_number(value, label, line_number, filename, *, minimum, exclusive=False):
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"{filename} row {line_number}: {label} must be a number."
        ) from exc

    if not math.isfinite(number):
        raise ValueError(
            f"{filename} row {line_number}: {label} must be finite."
        )
    if number <= minimum if exclusive else number < minimum:
        comparison = "greater than" if exclusive else "at least"
        raise ValueError(
            f"{filename} row {line_number}: {label} must be {comparison} "
            f"{minimum}."
        )
    return number


def _parse_unit(value, default, line_number, filename):
    unit = (value or "").strip().lower() or default
    if unit not in {"lb", "kg"}:
        raise ValueError(
            f"{filename} row {line_number}: unit must be 'lb' or 'kg'."
        )
    return unit


def _load_loggable_foods(config):
    catalog_path = _configured_path(config, "products_json")
    foods = parse_foods(path=catalog_path)
    return {
        food.name.strip().casefold(): food
        for food in foods
        if food.name
        and food.nutrients
        and food.nutrients.per
        and food.nutrients.calories
        and food.nutrients.calories.value is not None
        and food.nutrients.macronutrients
        and food.nutrients.micronutrients_percent
        and extract_measurement(food.nutrients.per)[0] is not None
    }


def import_batch(batch_dir, config, *, dry_run=False):
    batch_dir = Path(batch_dir)
    _ensure_batch_templates(batch_dir)
    errors = []
    rows_by_file = {
        filename: _read_batch_rows(
            batch_dir / filename,
            columns,
            errors,
        )
        for filename, columns in BATCH_COLUMNS.items()
    }

    weight_records = []
    for line, row in rows_by_file["weight.csv"]:
        try:
            recorded_date = _parse_date(row["date"], line, "weight.csv")
            weight = _parse_number(
                row["weight"],
                "weight",
                line,
                "weight.csv",
                minimum=0,
                exclusive=True,
            )
            unit = _parse_unit(
                row["unit"],
                config["weight"]["unit"],
                line,
                "weight.csv",
            )
            weight_records.append(
                WeightRecord(
                    date=datetime.combine(recorded_date, datetime.min.time()),
                    weight=weight,
                    unit=unit,
                )
            )
        except ValueError as exc:
            errors.append(str(exc))

    workout_records = []
    for line, row in rows_by_file["workouts.csv"]:
        try:
            exercise = (row["exercise"] or "").strip()
            if not exercise:
                raise ValueError(
                    f"workouts.csv row {line}: exercise cannot be blank."
                )
            recorded_date = _parse_date(row["date"], line, "workouts.csv")
            load = _parse_number(
                row["load"],
                "load",
                line,
                "workouts.csv",
                minimum=0,
            )
            unit = _parse_unit(
                row["unit"],
                config["weight"]["unit"],
                line,
                "workouts.csv",
            )
            reps_value = _parse_number(
                row["reps"],
                "reps",
                line,
                "workouts.csv",
                minimum=1,
            )
            sets_value = _parse_number(
                row["sets"] or "1",
                "sets",
                line,
                "workouts.csv",
                minimum=1,
            )
            if not reps_value.is_integer() or not sets_value.is_integer():
                raise ValueError(
                    f"workouts.csv row {line}: reps and sets must be whole numbers."
                )
            workout_records.extend(
                WorkoutRecord(
                    date=datetime.combine(recorded_date, datetime.min.time()),
                    type=exercise,
                    weight=load,
                    unit=unit,
                    reps=int(reps_value),
                )
                for _ in range(int(sets_value))
            )
        except ValueError as exc:
            errors.append(str(exc))

    food_records = []
    if rows_by_file["food.csv"]:
        foods_by_name = _load_loggable_foods(config)
        for line, row in rows_by_file["food.csv"]:
            try:
                item_name = (row["item"] or "").strip()
                food = foods_by_name.get(item_name.casefold())
                if not item_name or food is None:
                    raise ValueError(
                        f"food.csv row {line}: {item_name!r} is not an exact "
                        "food name in the catalog."
                    )

                amount = _parse_number(
                    row["amount"],
                    "amount",
                    line,
                    "food.csv",
                    minimum=0,
                    exclusive=True,
                )
                _, serving_unit = extract_measurement(food.nutrients.per)
                entered_unit = (row["unit"] or "").strip()
                if (
                    not serving_unit
                    or entered_unit.casefold() != serving_unit.casefold()
                ):
                    raise ValueError(
                        f"food.csv row {line}: unit must match the catalog "
                        f"serving unit {serving_unit!r}."
                    )

                recorded_date = _parse_date(row["date"], line, "food.csv")
                record = ConsumptionRecord.construct_consumption(
                    food.name,
                    amount,
                    [food],
                    cutoff=1.0,
                )
                record.date = recorded_date
                food_records.append(record)
            except ValueError as exc:
                errors.append(str(exc))

    if errors:
        raise BatchInputError(
            "Batch was not imported. Fix these rows and try again:\n- "
            + "\n- ".join(errors)
        )

    counts = {
        "weight": len(weight_records),
        "workout sets": len(workout_records),
        "food": len(food_records),
    }
    if not any(counts.values()):
        print(f"No entries found. Batch templates are in {batch_dir}")
        return counts

    print(
        "Validated batch: "
        + ", ".join(f"{count} {label}" for label, count in counts.items())
    )
    if dry_run:
        print("Dry run: no records were written.")
        return counts

    records_by_type = (
        ("weight", weight_records, "weight_csv"),
        ("workout", workout_records, "workout_csv"),
        ("food", food_records, "food_intake_csv"),
    )
    for _label, records, path_field in records_by_type:
        path = _configured_path(config, path_field)
        path.parent.mkdir(parents=True, exist_ok=True)
        for record in records:
            record.to_csv(path)

    archive_dir = (
        batch_dir
        / "processed"
        / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    )
    archive_dir.mkdir(parents=True, exist_ok=True)
    for filename, rows in rows_by_file.items():
        if rows:
            shutil.move(str(batch_dir / filename), str(archive_dir / filename))
            _ensure_batch_templates(batch_dir)

    print(f"Batch imported and archived to {archive_dir}")
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Import weight, workout, and food entries from batch CSVs."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="validate and show counts without writing or archiving entries",
    )
    args = parser.parse_args(argv)

    config = load_config()
    batch_dir = _configured_path(config, "daily_batch_dir")
    try:
        import_batch(batch_dir, config, dry_run=args.dry_run)
    except BatchInputError as exc:
        print(exc, file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
