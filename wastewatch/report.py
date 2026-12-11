"""Write an analysis to a report folder: report.md, findings.json, findings.csv, summary.json."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from .analyze import Analysis

LABELS = {
    "idle_resources": "Idle resources",
    "rightsizing": "Oversized resources",
    "unattached_storage": "Unattached storage",
    "previous_generation": "Previous-generation instances",
    "unused_commitments": "Unused commitments",
    "commitment_opportunity": "Commitment opportunities",
    "untagged_spend": "Untagged spend",
    "cost_anomalies": "Cost anomalies",
    "high_egress": "High data transfer",
}


def money(x: float) -> str:
    return f"${x:,.0f}"


def markdown(a: Analysis, brief: str | None = None) -> str:
    s = a.summary
    low, base, high = s["savings_monthly"]
    lines = [
        "# WasteWatch report",
        "",
        f"{s['period']} ({s['days']} days) · {', '.join(s['providers'])} · {s['currency']}",
        "",
        "## Bottom line",
        "",
        f"- **Monthly spend:** {money(s['monthly_spend'])}",
        f"- **Savings found:** {money(base)}/month ({s['savings_share']:.0%} of spend), range {money(low)}-{money(high)}, "
        "after removing double counting",
        f"- **Anomalies to explain:** {money(s['anomalies_monthly_at_risk'])}/month at the current rate",
        f"- **Untagged spend:** {money(s['untagged_monthly'])}/month can't be assigned to an owner",
        "",
    ]
    if brief:
        lines += ["## Analyst brief", "", brief.strip(), ""]
    lines += [
        "## Spend by provider",
        "",
        "| Provider | Monthly spend |",
        "|---|---|",
        *[f"| {p} | {money(c)} |" for p, c in s["monthly_spend_by_provider"].items()],
        "",
        "## Top findings",
        "",
        "| ID | Finding | Provider | Savings / month (base) | Range | Confidence | Effort |",
        "|---|---|---|---|---|---|---|",
    ]
    for f in [f for f in a.findings if f.savings[1] > 0][:15]:
        lines.append(
            f"| {f.id} | {f.title} | {f.provider} | {money(f.savings[1])} | {money(f.savings[0])}-{money(f.savings[2])} | "
            f"{f.confidence} | {f.effort} |"
        )
    anomalies = [f for f in a.findings if f.detector == "cost_anomalies"]
    if anomalies:
        lines += [
            "",
            "## Anomalies to explain",
            "",
            "Not counted as savings until someone confirms the spike is unintended.",
            "",
        ]
        for f in anomalies:
            lines.append(
                f"- **{f.id}** {f.title}: {money(f.evidence['excess_so_far'])} above baseline so far, "
                f"{money(f.monthly_cost)}/month if it continues. {f.action}"
            )
    lines += ["", "## By category", ""]
    for det, label in LABELS.items():
        group = [f for f in a.findings if f.detector == det]
        if not group:
            continue
        total = sum(f.savings[1] for f in group)
        lines.append(f"### {label} ({len(group)}{', ' + money(total) + '/month' if total else ''})")
        lines.append("")
        for f in group[:10]:
            ev = ", ".join(f"{k}: {v}" for k, v in f.evidence.items() if not isinstance(v, dict | list))
            lines.append(f"- **{f.id}** {f.title}. {f.action} *Evidence: {ev}.*")
        if len(group) > 10:
            lines.append(f"- ...and {len(group) - 10} more in findings.csv")
        lines.append("")
    lines += ["## How these numbers were made", ""]
    lines.append(
        "Findings come from deterministic rules over FOCUS billing data (amortized EffectiveCost), not from a "
        "model. Monthly figures scale the analyzed period to 30.4 days. Savings ranges use the assumptions in "
        "the configuration; a resource flagged by several rules is counted once."
    )
    if s["dedupe_notes"]:
        lines += ["", *[f"- {n}" for n in s["dedupe_notes"]]]
    if s["skipped_detectors"]:
        lines += ["", f"Skipped (needs a utilization file): {', '.join(s['skipped_detectors'])}."]
    if s["missing_optional_columns"]:
        lines += ["", f"Optional FOCUS columns not in the input: {', '.join(s['missing_optional_columns'])}."]
    lines += ["", "Every change needs approval: `wastewatch proposals list` on this folder."]
    return "\n".join(lines) + "\n"


def write(a: Analysis, folder: Path, brief: str | None = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "report.md").write_text(markdown(a, brief), encoding="utf-8")
    (folder / "summary.json").write_text(json.dumps(a.summary, indent=2), encoding="utf-8")
    (folder / "findings.json").write_text(
        json.dumps([f.to_dict() for f in a.findings], indent=2, default=str), encoding="utf-8"
    )
    with open(folder / "findings.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                "id",
                "detector",
                "provider",
                "title",
                "monthly_cost",
                "savings_low",
                "savings_base",
                "savings_high",
                "confidence",
                "effort",
                "resources",
                "action",
            ]
        )
        for f in a.findings:
            w.writerow(
                [
                    f.id,
                    f.detector,
                    f.provider,
                    f.title,
                    f.monthly_cost,
                    *f.savings,
                    f.confidence,
                    f.effort,
                    " ".join(f.resources),
                    f.action,
                ]
            )
    return folder
