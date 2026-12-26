import sys
from pathlib import Path

SOURCE_ROOT = Path(__file__).resolve().parent
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from datetime import date

from models.records import WeightRecord
from inputs.load_configs import load_config, resolve_config_path


config = load_config()

weight_today = WeightRecord(
    date=date.today(),
    weight=config["weight"]["value"],
    unit=config["weight"]["unit"],
)

weight_today.to_csv(resolve_config_path(
    config["paths"]["weight_csv"],
    field_name="[paths].weight_csv",
))

