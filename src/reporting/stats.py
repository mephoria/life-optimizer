import csv

import sys
from pathlib import Path

SOURCE_ROOT = Path(__file__).resolve().parents[1]
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from inputs.load_configs import load_config, resolve_config_path
from models.records import zero_consumption_record, ConsumptionRecord

def day_stats(date, config=None):
    total = zero_consumption_record(date)
    config = load_config() if config is None else config
    intake_path = resolve_config_path(
        config["paths"]["food_intake_csv"],
        field_name="[paths].food_intake_csv",
        must_exist=True,
    )
    with intake_path.open("r", newline="", encoding="utf-8") as f:
        dict_reader = csv.DictReader(f)

        for row in dict_reader:
            if row['date'] == str(date):
                # do addition with consumption records
                total += ConsumptionRecord.from_csv_row(row)

    return total