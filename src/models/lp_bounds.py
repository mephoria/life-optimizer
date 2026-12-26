from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class LPProfile:
    weight_kg: float
    height_cm: float
    age: int
    activity_level: str
    gender: str


@dataclass(frozen=True)
class NutrientBounds:
    lower_bound: float | None = None
    upper_bound: float | None = None


@dataclass(frozen=True)
class LPConstraint:
    nutrient: str
    direction: Literal["ub", "lb"]
    limit: float


@dataclass(frozen=True)
class LPBounds:
    metrics: LPProfile
    life_stage: str
    dri_nutrients: dict[str, NutrientBounds]
    nutrients: dict[str, NutrientBounds]

    def constraints(self) -> tuple[LPConstraint, ...]:
        constraints = []
        for nutrient, bounds in self.nutrients.items():
            if bounds.upper_bound is not None:
                constraints.append(
                    LPConstraint(nutrient, "ub", bounds.upper_bound)
                )
        for nutrient, bounds in self.nutrients.items():
            if bounds.lower_bound is not None:
                constraints.append(
                    LPConstraint(nutrient, "lb", bounds.lower_bound)
                )
        return tuple(constraints)
