from models.records import WeightRecord
from datetime import date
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

