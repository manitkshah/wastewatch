"""Change proposals: what to do about each finding, gated on human approval.

WasteWatch never changes a cloud account. It writes proposals with steps, example commands and a
rollback plan. A person approves or rejects each one, and only approved proposals go into the runbook
that someone then executes through their normal change process.
"""

from __future__ import annotations

import getpass
import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from .analyze import Analysis
from .detectors import Finding

STATUSES = ("proposed", "approved", "rejected")

COMMANDS: dict[str, dict[str, list[str]]] = {
    "idle_resources": {
        "AWS": ["aws ec2 create-snapshot ... (each attached volume)", "aws ec2 stop-instances --instance-ids {rid}"],
        "Microsoft": ["az snapshot create ... (OS and data disks)", "az vm deallocate --ids {rid}"],
        "Google Cloud": ["gcloud compute disks snapshot ... (each disk)", "gcloud compute instances stop {rid}"],
        "Oracle": [
            "oci bv backup create --volume-id ...",
            "oci compute instance action --action STOP --instance-id {rid}",
        ],
    },
    "unattached_storage": {
        "AWS": ["aws ec2 create-snapshot --volume-id {rid}", "aws ec2 delete-volume --volume-id {rid}"],
        "Microsoft": ["az snapshot create --source {rid} --name {rid}-final", "az disk delete --ids {rid}"],
        "Google Cloud": ["gcloud compute disks snapshot {rid}", "gcloud compute disks delete {rid}"],
        "Oracle": ["oci bv backup create --volume-id {rid}", "oci bv volume delete --volume-id {rid}"],
    },
    "rightsizing": {
        "AWS": [
            "aws ec2 stop-instances --instance-ids {rid}",
            "aws ec2 modify-instance-attribute --instance-id {rid} --instance-type <TARGET>",
            "aws ec2 start-instances --instance-ids {rid}",
        ],
        "Microsoft": ["az vm resize --ids {rid} --size <TARGET>"],
        "Google Cloud": [
            "gcloud compute instances stop {rid}",
            "gcloud compute instances set-machine-type {rid} --machine-type <TARGET>",
            "gcloud compute instances start {rid}",
        ],
        "Oracle": ["oci compute instance update --instance-id {rid} --shape <TARGET>"],
    },
}
COMMANDS["previous_generation"] = COMMANDS["rightsizing"]

ROLLBACK = {
    "idle_resources": "Start the instance again; if terminated, restore from the snapshot.",
    "unattached_storage": "Restore a volume from the final snapshot during the retention period.",
    "rightsizing": "Resize back to the original type (same commands with the old type).",
    "previous_generation": "Resize back to the original type.",
    "unused_commitments": "Exchanges and changes at renewal can't always be undone; agree terms first.",
    "commitment_opportunity": "Commitments can't be cancelled; start smaller and add more later.",
    "untagged_spend": "Remove or correct the tags.",
    "cost_anomalies": "Revert the change that caused the spike, if it was unintended.",
    "high_egress": "Route traffic back to the original path.",
}


@dataclass
class Proposal:
    id: str
    finding_id: str
    detector: str
    title: str
    provider: str
    savings_monthly: tuple[float, float, float]
    risk: str
    steps: list[str]
    commands: list[str]
    rollback: str
    status: str = "proposed"
    decided_by: str | None = None
    decided_at: str | None = None
    note: str | None = None
    history: list[dict] = field(default_factory=list)


def from_finding(f: Finding) -> Proposal:
    rid = f.resources[0] if f.resources else ""
    commands = [c.format(rid=rid) for c in COMMANDS.get(f.detector, {}).get(f.provider, [])]
    steps = [
        f"Confirm with the owner ({f.evidence.get('sub_account') or f.provider}).",
        f.action,
        "Record the change in your change-management system.",
        "Re-run WasteWatch after the next billing export to confirm the savings.",
    ]
    return Proposal(
        id=f"P-{f.id}",
        finding_id=f.id,
        detector=f.detector,
        title=f.title,
        provider=f.provider,
        savings_monthly=f.savings,
        risk=f.risk,
        steps=steps,
        commands=commands,
        rollback=ROLLBACK.get(f.detector, "Undo the change."),
    )


class ProposalStore:
    """Proposals saved as JSON next to the report, so decisions survive between runs."""

    def __init__(self, path: Path):
        self.path = path
        self.items: dict[str, Proposal] = {}
        if path.exists():
            for d in json.loads(path.read_text(encoding="utf-8")):
                d["savings_monthly"] = tuple(d["savings_monthly"])
                self.items[d["id"]] = Proposal(**d)

    def sync(self, analysis: Analysis) -> int:
        """Add proposals for new findings that save money; keep existing decisions. Returns how many were added."""
        added = 0
        for f in analysis.findings:
            if f.savings[1] <= 0 and f.detector != "cost_anomalies":
                continue
            p = from_finding(f)
            if p.id not in self.items:
                self.items[p.id] = p
                added += 1
        return added

    def decide(self, pid: str, status: str, by: str | None = None, note: str | None = None) -> Proposal:
        if status not in ("approved", "rejected"):
            raise ValueError("status must be approved or rejected")
        if pid not in self.items:
            raise KeyError(f"No proposal {pid}. List them with: wastewatch proposals list REPORT")
        p = self.items[pid]
        p.status = status
        p.decided_by = by or getpass.getuser()
        p.decided_at = datetime.now(UTC).isoformat(timespec="seconds")
        p.note = note
        p.history.append({"status": status, "by": p.decided_by, "at": p.decided_at, "note": note})
        return p

    def save(self) -> None:
        self.path.write_text(json.dumps([asdict(p) for p in self.items.values()], indent=2), encoding="utf-8")

    def runbook(self) -> str:
        approved = [p for p in self.items.values() if p.status == "approved"]
        lines = [
            "# WasteWatch runbook: approved changes",
            "",
            "WasteWatch doesn't run anything. Review each command, replace placeholders like <TARGET>, and run",
            "them through your normal change process.",
            "",
        ]
        if not approved:
            lines.append("No approved proposals yet.")
        for p in sorted(approved, key=lambda p: -p.savings_monthly[1]):
            lines += [
                f"## {p.id}: {p.title}",
                f"Approved by {p.decided_by} at {p.decided_at}. Expected savings ${p.savings_monthly[1]:,.0f}/month.",
                f"**Risk:** {p.risk}",
                "",
                *[f"{i}. {s}" for i, s in enumerate(p.steps, 1)],
                "",
            ]
            if p.commands:
                lines += ["```bash", *p.commands, "```", ""]
            lines += [f"**Rollback:** {p.rollback}", ""]
        return "\n".join(lines)
