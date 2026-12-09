"""Execution plan passed from the interface to ``sequencer.compose``."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class PlanItem:
    path: Path
    count: int


@dataclass
class ExecutionPlan:
    mode: str
    repetitions: int
    items: list[PlanItem]
