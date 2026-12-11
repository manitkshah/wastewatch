"""Thresholds and assumptions. Every number a detector uses lives here, so it can be reviewed and overridden.

Override with a TOML file (``wastewatch analyze --config wastewatch.toml``); see ``wastewatch.example.toml``.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path


@dataclass
class Config:
    # Governance
    required_tags: list[str] = field(default_factory=lambda: ["owner", "cost_center", "environment"])
    # Idle: below both thresholds over the measured window.
    idle_avg_cpu: float = 5.0
    idle_max_cpu: float = 15.0
    # Rightsizing: low average AND low peak, but not idle.
    rightsize_avg_cpu: float = 20.0
    rightsize_max_cpu: float = 50.0
    min_util_days: int = 7
    # Commitment opportunity: commit to the steady floor of on-demand compute.
    commitment_floor_percentile: float = 0.10
    commitment_min_daily: float = 100.0
    commitment_min_days: int = 14
    commitment_savings: tuple[float, float, float] = (0.20, 0.30, 0.40)  # low, base, high discount
    # Previous generation: savings from moving to the current generation at similar size.
    previous_gen_savings: tuple[float, float, float] = (0.05, 0.10, 0.20)
    previous_gen_patterns: list[str] = field(
        default_factory=lambda: [
            r"\b(m3|m4|c3|c4|r3|r4|t2|i2|d2|x1)\.",  # AWS
            r"Standard_[A-Z]+\d+s?_v[23]\b",  # Azure v2/v3
            r"\bn1-",  # GCP N1
            r"VM\.Standard[12]\.",  # OCI X5/X7 shapes
        ]
    )
    # Rightsizing and unattached storage savings ranges.
    rightsize_savings: tuple[float, float, float] = (0.30, 0.45, 0.50)
    idle_savings: tuple[float, float, float] = (0.50, 1.0, 1.0)
    unattached_savings: tuple[float, float, float] = (0.80, 1.0, 1.0)
    unused_commitment_savings: tuple[float, float, float] = (0.0, 0.50, 1.0)
    # Anomalies: daily cost vs. the trailing window.
    anomaly_window: int = 14
    anomaly_z: float = 4.0
    anomaly_min_excess: float = 50.0
    # Egress
    egress_share_threshold: float = 0.10
    egress_savings: tuple[float, float, float] = (0.10, 0.20, 0.35)
    # Report
    days_per_month: float = 30.4

    @classmethod
    def load(cls, path: str | Path | None) -> Config:
        cfg = cls()
        if not path:
            return cfg
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
        known = {f.name for f in fields(cls)}
        unknown = set(data) - known
        if unknown:
            raise ValueError(f"Unknown settings in {path}: {', '.join(sorted(unknown))}")
        for k, v in data.items():
            current = getattr(cfg, k)
            setattr(cfg, k, tuple(v) if isinstance(current, tuple) else v)
        return cfg
