"""Run the detectors and roll findings up into an analysis with de-duplicated savings."""

from __future__ import annotations

from dataclasses import dataclass, field

from .config import Config
from .detectors import DETECTORS, NEEDS_UTILIZATION, Finding
from .focus import Dataset

RESOURCE_DETECTORS = {"idle_resources", "rightsizing", "unattached_storage", "previous_generation"}


@dataclass
class Analysis:
    dataset: Dataset
    config: Config
    findings: list[Finding]
    summary: dict = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)

    def by_id(self, fid: str) -> Finding | None:
        return next((f for f in self.findings if f.id == fid), None)


def _dedupe_savings(findings: list[Finding]) -> tuple[tuple[float, float, float], list[str]]:
    """Total savings without counting the same dollars twice.

    A resource flagged by several detectors (say, idle and previous-generation) counts once, at its
    largest saving. Commitment opportunities are reduced by the waste found on the same provider's
    compute, since you'd remove waste before committing. Anomalies and governance aren't savings.
    """
    notes: list[str] = []
    best: dict[str, Finding] = {}
    for f in findings:
        if f.detector in RESOURCE_DETECTORS:
            rid = f.resources[0]
            if rid not in best or f.savings[1] > best[rid].savings[1]:
                if rid in best:
                    notes.append(f"{rid}: counted once ({f.detector} over {best[rid].detector})")
                best[rid] = f
            else:
                notes.append(f"{rid}: counted once ({best[rid].detector} over {f.detector})")
    total = [0.0, 0.0, 0.0]
    for f in best.values():
        for i in range(3):
            total[i] += f.savings[i]
    compute_waste: dict[str, float] = {}
    for f in best.values():
        if f.detector in ("idle_resources", "rightsizing", "previous_generation"):
            compute_waste[f.provider] = compute_waste.get(f.provider, 0) + f.savings[1]
    for f in findings:
        if f.detector == "commitment_opportunity":
            waste = compute_waste.get(f.provider, 0.0)
            if waste and f.monthly_cost:
                # Remove waste before committing: size the commitment to what's left.
                scale = max(0.0, 1 - waste / f.monthly_cost)
                f.evidence["waste_removed_monthly"] = round(waste, 2)
                f.evidence["unadjusted_commitment_monthly"] = f.monthly_cost
                f.monthly_cost = round(f.monthly_cost * scale, 2)
                f.savings = tuple(round(s * scale, 2) for s in f.savings)
                notes.append(f"{f.provider} commitment sized after removing ${waste:,.0f}/mo of compute waste")
            for i in range(3):
                total[i] += f.savings[i]
        elif f.detector in ("unused_commitments", "high_egress"):
            for i in range(3):
                total[i] += f.savings[i]
    return (round(total[0], 2), round(total[1], 2), round(total[2], 2)), notes


def analyze(ds: Dataset, cfg: Config | None = None, only: list[str] | None = None) -> Analysis:
    cfg = cfg or Config()
    findings: list[Finding] = []
    skipped = []
    for name, fn in DETECTORS.items():
        if only and name not in only:
            continue
        if name in NEEDS_UTILIZATION and not ds.has_utilization:
            skipped.append(name)
            continue
        findings.extend(fn(ds, cfg))

    total_cost = ds.sql("SELECT coalesce(sum(effective_cost), 0) FROM charges")[0][0]
    monthly_spend = total_cost / ds.days * cfg.days_per_month
    savings, notes = _dedupe_savings(findings)
    findings.sort(key=lambda f: (-f.savings[1], -f.monthly_cost))
    by_provider = {
        p: round(c / ds.days * cfg.days_per_month, 2)
        for p, c in ds.sql("SELECT provider, sum(effective_cost) FROM charges GROUP BY 1 ORDER BY 2 DESC")
    }
    anomalies = [f for f in findings if f.detector == "cost_anomalies"]
    untagged = [f for f in findings if f.detector == "untagged_spend"]
    summary = {
        "period": f"{ds.start} to {ds.end}",
        "days": ds.days,
        "currency": ds.currencies[0],
        "providers": ds.providers,
        "monthly_spend": round(monthly_spend, 2),
        "monthly_spend_by_provider": by_provider,
        "savings_monthly": savings,
        "savings_share": round(savings[1] / monthly_spend, 4) if monthly_spend else 0,
        "anomalies_monthly_at_risk": round(sum(f.monthly_cost for f in anomalies), 2),
        "untagged_monthly": round(sum(f.monthly_cost for f in untagged), 2),
        "findings": len(findings),
        "findings_by_detector": {d: sum(f.detector == d for f in findings) for d in DETECTORS},
        "dedupe_notes": notes,
        "skipped_detectors": skipped,
        "missing_optional_columns": ds.missing_optional,
    }
    return Analysis(ds, cfg, findings, summary, skipped)
