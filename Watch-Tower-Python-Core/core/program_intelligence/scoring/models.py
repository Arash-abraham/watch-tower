"""Typed result shapes for the priority scorer."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict


@dataclass
class FactorResult:
    factor: str
    weight: float
    raw: float            # 0..1 normalized strength of the signal
    points: float         # earned points (0..weight)
    confidence: float     # 0..1 — how much to trust this factor's data
    missing: bool = False
    stale: bool = False
    detail: str = ""
    increased: list[str] = field(default_factory=list)
    decreased: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ScoreResult:
    total: float
    category: str
    confidence: float
    gate: dict
    factors: list[FactorResult]
    missing_info: list[str]
    increased: list[str]
    decreased: list[str]
    weights: dict

    def to_dict(self) -> dict:
        return {
            "total": self.total,
            "category": self.category,
            "confidence": self.confidence,
            "gate": self.gate,
            "factors": [f.to_dict() for f in self.factors],
            "missing_info": self.missing_info,
            "increased": self.increased,
            "decreased": self.decreased,
            "weights": self.weights,
        }
