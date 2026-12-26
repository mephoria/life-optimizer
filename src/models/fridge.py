from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
import sys

SOURCE_ROOT = Path(__file__).resolve().parents[1]
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from inputs.load_configs import load_config, resolve_config_path
from models.records import ConsumptionRecord


def json_default(value):
    if isinstance(value, date):
        return value.isoformat()

    raise TypeError(
        f"Object of type {type(value).__name__} "
        "is not JSON serializable"
    )


@dataclass
class Fridge:
    items: list[FridgeItem] = field(default_factory=list)

    def save_state(self, path: str | Path) -> None:
        config = load_config()
        root = resolve_config_path(
            config["paths"]["project_root"],
            field_name="[paths].project_root",
            is_directory=True,
        )
        json_path = root / path

        # Serialize before opening the destination so serialization
        # errors don't truncate an existing file.
        content = json.dumps(
            asdict(self),
            indent=2,
            ensure_ascii=False,
            default=json_default,
        )

        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(content, encoding="utf-8")

    @classmethod
    def load_state(cls, path: str | Path) -> Fridge:
        config = load_config()
        root = resolve_config_path(
            config["paths"]["project_root"],
            field_name="[paths].project_root",
            is_directory=True,
        )
        json_path = root / path

        with json_path.open("r", encoding="utf-8") as file:
            data = json.load(file)

        return cls(
            items=[
                FridgeItem(
                    meal=ConsumptionRecord.from_dict(item["meal"])
                )
                for item in data["items"]
            ]
        )

    
@dataclass
class FridgeItem:
    meal: ConsumptionRecord

    def eat(self, amount):
        multiplier = amount / self.meal.amount
        remaining_ratio = 1 - multiplier

        eaten = self.meal.multiply(multiplier)
        self.meal = self.meal.multiply(remaining_ratio)
        self.meal.item = self.meal.item

        return eaten