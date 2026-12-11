"""Deterministic waste and risk detectors over the normalized ``charges`` table.

Each detector returns findings with a monthly cost, a low/base/high monthly savings range and the
evidence behind it. No model is involved: numbers here are computed, so they can be tested and trusted.
Savings use EffectiveCost (amortized), so commitment purchases aren't double counted.
"""

from __future__ import annotations

import hashlib
import json
import re
import statistics
from collections import defaultdict
from dataclasses import asdict, dataclass, field

from .config import Config
from .focus import Dataset

PREFIX = {
    "idle_resources": "IDL",
    "rightsizing": "RSZ",
    "unattached_storage": "UNA",
    "previous_generation": "GEN",
    "unused_commitments": "UCM",
    "commitment_opportunity": "COM",
    "untagged_spend": "TAG",
    "cost_anomalies": "ANM",
    "high_egress": "EGR",
}


@dataclass
class Finding:
    detector: str
    title: str
    category: str  # waste · rate · governance · anomaly
    provider: str
    scope: str
    resources: list[str]
    monthly_cost: float
    savings: tuple[float, float, float]  # low, base, high, per month
    confidence: str  # high · medium · low
    effort: str  # low · medium · high
    risk: str
    action: str
    evidence: dict = field(default_factory=dict)
    id: str = ""

    def __post_init__(self) -> None:
        if not self.id:
            key = f"{self.detector}|{self.provider}|{self.scope}|{','.join(sorted(self.resources))}"
            self.id = f"{PREFIX.get(self.detector, 'FND')}-{hashlib.sha1(key.encode()).hexdigest()[:6]}"
        self.monthly_cost = round(self.monthly_cost, 2)
        self.savings = tuple(round(s, 2) for s in self.savings)

    def to_dict(self) -> dict:
        return asdict(self)


def _monthly(ds: Dataset, cfg: Config, total: float) -> float:
    return total / ds.days * cfg.days_per_month


def _range(base_cost: float, r: tuple[float, float, float]) -> tuple[float, float, float]:
    return (base_cost * r[0], base_cost * r[1], base_cost * r[2])


def _resource_costs(ds: Dataset, where: str = "TRUE") -> dict[str, dict]:
    rows = ds.dicts(
        f"""SELECT resource_id, any_value(provider) provider, any_value(resource_name) name,
               any_value(resource_type) rtype, any_value(service) service, any_value(sub_account) sub_account,
               any_value(charge_description) description, any_value(region) region,
               sum(effective_cost) cost, count(DISTINCT charge_start) n_days
        FROM charges WHERE resource_id IS NOT NULL AND charge_category = 'Usage'
              AND coalesce(commitment_status, '') <> 'Unused' AND {where}
        GROUP BY resource_id"""
    )
    return {r["resource_id"]: r for r in rows}


# ------------------------------------------------------------------ utilization-based


def idle_resources(ds: Dataset, cfg: Config) -> list[Finding]:
    if not ds.has_utilization:
        return []
    costs = _resource_costs(ds)
    out = []
    for u in ds.dicts(
        "SELECT * FROM utilization WHERE avg_cpu < ? AND max_cpu < ? AND coalesce(days, 0) >= ?",
        [cfg.idle_avg_cpu, cfg.idle_max_cpu, cfg.min_util_days],
    ):
        r = costs.get(u["resource_id"])
        if not r:
            continue
        monthly = _monthly(ds, cfg, r["cost"])
        out.append(
            Finding(
                "idle_resources",
                f"Idle VM {r['name']} ({r['description']})",
                "waste",
                r["provider"],
                r["resource_id"],
                [r["resource_id"]],
                monthly,
                _range(monthly, cfg.idle_savings),
                "high",
                "low",
                "Low: confirm with the owner that nothing depends on it; stop before terminating.",
                "Stop the instance, keep a snapshot for 14 days, then terminate if no one objects.",
                {
                    "avg_cpu": u["avg_cpu"],
                    "max_cpu": u["max_cpu"],
                    "days_measured": u["days"],
                    "sub_account": r["sub_account"],
                    "region": r["region"],
                },
            )
        )
    return out


def rightsizing(ds: Dataset, cfg: Config) -> list[Finding]:
    if not ds.has_utilization:
        return []
    costs = _resource_costs(ds)
    out = []
    for u in ds.dicts(
        """SELECT * FROM utilization WHERE avg_cpu < ? AND max_cpu < ? AND coalesce(days, 0) >= ?
           AND NOT (avg_cpu < ? AND max_cpu < ?)""",
        [cfg.rightsize_avg_cpu, cfg.rightsize_max_cpu, cfg.min_util_days, cfg.idle_avg_cpu, cfg.idle_max_cpu],
    ):
        r = costs.get(u["resource_id"])
        if not r:
            continue
        monthly = _monthly(ds, cfg, r["cost"])
        out.append(
            Finding(
                "rightsizing",
                f"Oversized VM {r['name']} ({r['description']})",
                "waste",
                r["provider"],
                r["resource_id"],
                [r["resource_id"]],
                monthly,
                _range(monthly, cfg.rightsize_savings),
                "medium",
                "medium",
                "Medium: memory or network may be the real constraint; check them before downsizing.",
                "Move to the next size down in the same family; watch p95 CPU and latency for a week.",
                {
                    "avg_cpu": u["avg_cpu"],
                    "max_cpu": u["max_cpu"],
                    "days_measured": u["days"],
                    "sub_account": r["sub_account"],
                },
            )
        )
    return out


def unattached_storage(ds: Dataset, cfg: Config) -> list[Finding]:
    if not ds.has_utilization:
        return []
    costs = _resource_costs(ds)
    out = []
    for u in ds.dicts("SELECT * FROM utilization WHERE attached = 'false'"):
        r = costs.get(u["resource_id"])
        if not r:
            continue
        monthly = _monthly(ds, cfg, r["cost"])
        out.append(
            Finding(
                "unattached_storage",
                f"Unattached volume {r['name']} ({r['description']})",
                "waste",
                r["provider"],
                r["resource_id"],
                [r["resource_id"]],
                monthly,
                _range(monthly, cfg.unattached_savings),
                "high",
                "low",
                "Low: data loss if still needed; snapshot first (snapshots cost far less than volumes).",
                "Snapshot the volume, delete it, and delete the snapshot after the retention period.",
                {"sub_account": r["sub_account"], "region": r["region"]},
            )
        )
    return out


# ------------------------------------------------------------------ billing-only


def previous_generation(ds: Dataset, cfg: Config) -> list[Finding]:
    patterns = [re.compile(p, re.I) for p in cfg.previous_gen_patterns]
    costs = _resource_costs(ds, "service_category = 'Compute' OR resource_type ILIKE '%machine%'")
    out = []
    for r in costs.values():
        text = " ".join(str(r.get(k) or "") for k in ("description", "rtype"))
        hit = next((p.pattern for p in patterns if p.search(text)), None)
        if not hit:
            continue
        monthly = _monthly(ds, cfg, r["cost"])
        out.append(
            Finding(
                "previous_generation",
                f"Previous-generation instance {r['name']} ({r['description']})",
                "rate",
                r["provider"],
                r["resource_id"],
                [r["resource_id"]],
                monthly,
                _range(monthly, cfg.previous_gen_savings),
                "medium",
                "medium",
                "Medium: needs a reboot and a compatibility check (drivers, AMI/image, licensing).",
                "Move to the current generation of the same family and size during a maintenance window.",
                {"matched": hit, "sub_account": r["sub_account"]},
            )
        )
    return out


def unused_commitments(ds: Dataset, cfg: Config) -> list[Finding]:
    out = []
    for r in ds.dicts(
        """SELECT provider, commitment_id, any_value(commitment_type) ctype, sum(effective_cost) unused
           FROM charges WHERE commitment_status = 'Unused' AND commitment_id IS NOT NULL
           GROUP BY provider, commitment_id HAVING sum(effective_cost) > 0"""
    ):
        used = ds.sql(
            "SELECT coalesce(sum(effective_cost), 0) FROM charges WHERE commitment_id = ? AND commitment_status = 'Used'",
            [r["commitment_id"]],
        )[0][0]
        utilization = used / (used + r["unused"]) if used + r["unused"] else 0
        monthly = _monthly(ds, cfg, r["unused"])
        out.append(
            Finding(
                "unused_commitments",
                f"{r['ctype'] or 'Commitment'} only {utilization:.0%} utilized",
                "rate",
                r["provider"],
                r["commitment_id"],
                [r["commitment_id"]],
                monthly,
                _range(monthly, cfg.unused_commitment_savings),
                "high",
                "medium",
                "Low: exchanging or resizing doesn't affect workloads; check the provider's exchange terms.",
                "Move matching workloads onto it, exchange it for a better-fitting one, or reduce it at renewal.",
                {
                    "utilization": round(utilization, 3),
                    "unused_per_month": round(monthly, 2),
                    "commitment_type": r["ctype"],
                },
            )
        )
    return out


def commitment_opportunity(ds: Dataset, cfg: Config) -> list[Finding]:
    out = []
    for prov in ds.providers:
        daily = [
            row[1]
            for row in ds.sql(
                """SELECT d.day, coalesce(sum(c.effective_cost), 0) FROM
                     (SELECT DISTINCT charge_start AS day FROM charges) d
                   LEFT JOIN charges c ON c.charge_start = d.day AND c.provider = ?
                     AND c.service_category = 'Compute' AND c.charge_category = 'Usage'
                     AND coalesce(c.pricing_category, 'Standard') IN ('Standard', 'On-Demand')
                     AND c.commitment_id IS NULL
                   GROUP BY d.day ORDER BY d.day""",
                [prov],
            )
        ]
        if len(daily) < cfg.commitment_min_days:
            continue
        floor = sorted(daily)[int(len(daily) * cfg.commitment_floor_percentile)]
        if floor < cfg.commitment_min_daily:
            continue
        commit_monthly = floor * cfg.days_per_month
        out.append(
            Finding(
                "commitment_opportunity",
                f"Steady on-demand compute on {prov}: commit ~${floor:,.0f}/day",
                "rate",
                prov,
                f"{prov} compute",
                [],
                commit_monthly,
                _range(commit_monthly, cfg.commitment_savings),
                "medium",
                "low",
                "Medium: a 1- or 3-year lock-in; size to the floor, not the average, and prefer flexible plans.",
                "Buy a flexible commitment (savings plan / CUD / reservation) covering the steady floor.",
                {
                    "daily_floor": round(floor, 2),
                    "daily_average": round(statistics.mean(daily), 2),
                    "percentile": cfg.commitment_floor_percentile,
                    "days": len(daily),
                },
            )
        )
    return out


def untagged_spend(ds: Dataset, cfg: Config) -> list[Finding]:
    costs = _resource_costs(ds)
    tags = {
        r[0]: r[1]
        for r in ds.sql("SELECT resource_id, any_value(tags) FROM charges WHERE resource_id IS NOT NULL GROUP BY 1")
    }
    by_provider: dict[str, list[tuple[str, float, list[str]]]] = defaultdict(list)
    for rid, r in costs.items():
        try:
            t = json.loads(tags.get(rid) or "{}")
        except json.JSONDecodeError:
            t = {}
        missing = [k for k in cfg.required_tags if not str(t.get(k, "")).strip()]
        if missing:
            by_provider[r["provider"]].append((rid, r["cost"], missing))
    total = ds.sql("SELECT sum(effective_cost) FROM charges")[0][0] or 1
    out = []
    for prov, items in by_provider.items():
        cost = sum(c for _, c, _ in items)
        monthly = _monthly(ds, cfg, cost)
        out.append(
            Finding(
                "untagged_spend",
                f"{len(items)} resources on {prov} missing required tags",
                "governance",
                prov,
                f"{prov} tagging",
                [rid for rid, _, _ in sorted(items, key=lambda x: -x[1])],
                monthly,
                (0, 0, 0),
                "high",
                "low",
                "None: tagging is metadata only.",
                f"Tag with {', '.join(cfg.required_tags)}; enforce with a tag policy so new resources can't skip it.",
                {
                    "share_of_total_spend": round(cost / total, 4),
                    "missing_by_resource": {rid: m for rid, _, m in items},
                },
            )
        )
    return out


def cost_anomalies(ds: Dataset, cfg: Config) -> list[Finding]:
    series: dict[tuple, dict] = defaultdict(dict)
    for prov, svc, sub, day, cost in ds.sql(
        "SELECT provider, service, sub_account, charge_start, sum(effective_cost) FROM charges "
        "WHERE charge_category = 'Usage' GROUP BY ALL"
    ):
        series[(prov, svc, sub)][day] = cost
    out = []
    for (prov, svc, sub), by_day in series.items():
        days = sorted(by_day)
        flagged = []
        for i in range(cfg.anomaly_window, len(days)):
            window = [by_day[d] for d in days[i - cfg.anomaly_window : i]]
            mean, sd = statistics.mean(window), statistics.pstdev(window)
            value = by_day[days[i]]
            z = (value - mean) / sd if sd else (float("inf") if value > mean * 1.5 else 0)
            if z >= cfg.anomaly_z and value - mean >= cfg.anomaly_min_excess:
                flagged.append((days[i], value, mean, z))
        if not flagged:
            continue
        # Once a spike starts, later spike days inflate the window; count the run from the first flagged day.
        first_day, _, baseline, z = flagged[0]
        run = [d for d in days if d >= first_day]
        excess = sum(max(0.0, by_day[d] - baseline) for d in run)
        ongoing = by_day[days[-1]] - baseline >= cfg.anomaly_min_excess
        # Not counted as savings: the spike may be intended. monthly_cost is what's at stake if it continues.
        monthly_excess = (by_day[days[-1]] - baseline) * cfg.days_per_month if ongoing else 0.0
        out.append(
            Finding(
                "cost_anomalies",
                f"{svc} on {prov} ({sub}) up {by_day[days[-1]] / baseline:.1f}x since {first_day}",
                "anomaly",
                prov,
                f"{prov}|{svc}|{sub}",
                [],
                monthly_excess,
                (0, 0, 0),
                "medium",
                "low",
                "Unknown until the cause is found: could be a runaway job, a config change or real growth.",
                "Find the change behind the spike (deploys, query patterns, new jobs) and confirm it's intended.",
                {
                    "first_day": str(first_day),
                    "baseline_daily": round(baseline, 2),
                    "z_score": round(z, 1),
                    "excess_so_far": round(excess, 2),
                    "ongoing": ongoing,
                    "days_elevated": len(run),
                },
            )
        )
    return out


def high_egress(ds: Dataset, cfg: Config) -> list[Finding]:
    out = []
    for prov, total, egress in ds.sql(
        """SELECT provider, sum(effective_cost),
                  sum(CASE WHEN service_category = 'Networking' OR charge_description ILIKE '%data transfer out%'
                           OR charge_description ILIKE '%egress%' THEN effective_cost ELSE 0 END)
           FROM charges GROUP BY provider"""
    ):
        share = egress / total if total else 0
        if share < cfg.egress_share_threshold:
            continue
        monthly = _monthly(ds, cfg, egress)
        out.append(
            Finding(
                "high_egress",
                f"Data transfer is {share:.0%} of {prov} spend",
                "waste",
                prov,
                f"{prov} egress",
                [],
                monthly,
                _range(monthly, cfg.egress_savings),
                "low",
                "high",
                "Medium: architecture changes (CDN, caching, region placement) need testing.",
                "Break egress down by source; add a CDN or cache for public traffic and keep chatty services in one region.",
                {"share": round(share, 3), "threshold": cfg.egress_share_threshold},
            )
        )
    return out


DETECTORS = {
    "idle_resources": idle_resources,
    "rightsizing": rightsizing,
    "unattached_storage": unattached_storage,
    "previous_generation": previous_generation,
    "unused_commitments": unused_commitments,
    "commitment_opportunity": commitment_opportunity,
    "untagged_spend": untagged_spend,
    "cost_anomalies": cost_anomalies,
    "high_egress": high_egress,
}
NEEDS_UTILIZATION = {"idle_resources", "rightsizing", "unattached_storage"}
