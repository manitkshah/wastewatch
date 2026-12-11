# WasteWatch

**Find cloud waste across OCI, AWS, Azure and GCP from one billing format. Rules find it, an AI analyst explains it, a person approves every fix.**

[![CI](https://github.com/manitkshah/wastewatch/actions/workflows/ci.yml/badge.svg)](https://github.com/manitkshah/wastewatch/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%20|%203.12%20|%203.13-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
![MCP](https://img.shields.io/badge/MCP-server-8A63D2)

WasteWatch reads FOCUS billing exports from any of the four major clouds, runs nine detectors for
waste and rate problems, and reports savings as de-duplicated ranges. A read-only Claude agent
answers questions about the spend and writes the executive brief. Every fix becomes a proposal that
a named person approves before it reaches the runbook. WasteWatch itself never touches a cloud account.

[![Watch the 2-minute demo]](https://github.com/user-attachments/assets/015046c5-7a4e-4f90-b55c-e287f27e0253)

```console
$ wastewatch demo
Generated fictional FOCUS data for AWS, Azure, GCP and OCI in wastewatch-demo/data

$58,725/month across AWS, Google Cloud, Microsoft, Oracle (2026-10-01 to 2026-11-29)
Savings found: $8,699/month (15%), range $5,251-$11,376
Anomalies to explain: $12,270/month
```

## At a glance

| | |
|---|---|
| **Problem** | Multi-cloud teams can't see waste across providers in one place, and the tools that can either need account-wide credentials or want to change resources automatically. |
| **User** | FinOps leads and platform engineering managers running two or more clouds (primary). Engineering VPs and finance partners who read the brief (secondary). |
| **Solution** | FOCUS billing in, nine deterministic detectors, savings ranges with no double counting, a read-only analyst agent, approval-gated change proposals, an MCP server. |
| **Status** | v0.1. CLI, Docker image, CI on Python 3.11-3.13, 17 offline tests. |
| **Measured** | Detectors find **205 of 205** planted problems across 5 synthetic datasets with **0 false positives** on decoys. That's a regression guarantee on synthetic data, [not a real-world accuracy claim](#success-metrics-targets-vs-actuals). |
| **Safety** | No cloud credentials. No write path. Database locked against file and network access. [Details](SECURITY.md) |
| **Demo** | [2-minute video](docs/media/wastewatch-demo.mp4): a four-cloud bill analyzed, honest savings, the approval flow, the read-only agent and the evals |
| **Product docs** | [Decision log](docs/decisions.md) · [Security](SECURITY.md) · [Sample report](examples/sample-report.md) · [Eval results](evals/results/2026-12-11.md) |

## The problem

Most companies over-spend on cloud, and the waste is mundane: machines nobody turned off,
commitments bought for workloads that moved, disks left behind, old instance types. Finding it gets
harder with each cloud you add:

| Pain | Why it persists |
|---|---|
| No single view | Each provider's console and billing format is different |
| Access is the blocker | Cost tools want read access to every account; security reviews take months |
| Savings claims aren't trusted | The same dollar is counted by three recommendations; spikes are called "savings" |
| Automation is scary | Auto-remediation that stops the wrong server costs more than it saves |
| Insight doesn't reach decision-makers | Engineers see dashboards; VPs and the CFO need five ranked actions |

| Persona | Need | Today |
|---|---|---|
| **FinOps lead** (primary) | One ranked list across clouds that finance will believe | Spreadsheets stitched from four consoles |
| **Platform engineering manager** | Know what to fix, with a safe way to fix it | Provider advisors, one cloud at a time |
| **VP Engineering / CFO** | Five actions, dollar ranges, who owns each | A monthly deck someone builds by hand |

## Product principles

- **One format, no credentials.** FOCUS exports from any provider; nothing connects to your accounts.
- **Code computes, the model explains.** Every dollar comes from SQL. The agent cites finding IDs.
- **People approve changes.** Proposals carry steps, commands and a rollback plan; approval is logged.
- **Honest savings.** Ranges, not points; no double counting; spikes are "to explain", not "saved".
- **Every threshold is visible.** All rules and assumptions live in one config file (`wastewatch init`).

## What it finds

| Detector | Finds | Needs | Savings assumption (low / base / high) |
|---|---|---|---|
| Idle resources | VMs with average and peak CPU near zero | Utilization CSV | 50% / 100% / 100% |
| Rightsizing | VMs with low average **and** low peak CPU | Utilization CSV | 30% / 45% / 50% |
| Unattached storage | Volumes not attached to anything | Utilization CSV | 80% / 100% / 100% |
| Previous generation | m4, t2, Azure v2/v3, GCP N1, OCI Standard2 and similar | Billing | 5% / 10% / 20% |
| Unused commitments | Reservations, savings plans and CUDs paid for but not used | Billing | 0% / 50% / 100% of the unused part |
| Commitment opportunity | Steady on-demand compute worth committing, sized after waste is removed | Billing | 20% / 30% / 40% discount |
| Untagged spend | Resources missing required tags | Billing | Governance, no savings |
| Cost anomalies | Spikes beyond 4 standard deviations of the trailing 14 days | Billing | Reported as money to explain |
| High egress | Data transfer above 10% of a provider's spend | Billing | 10% / 20% / 35% |

## Scope

**Shipped in v0.1**
- FOCUS loader for CSV and Parquet, with column aliases across FOCUS 1.0-1.3 and clear errors for bad input
- Nine detectors, de-duplicated savings ranges, and a config file for every threshold
- Reports: `report.md`, `findings.json`, `findings.csv`, `summary.json`
- Change proposals with provider-specific example commands and rollback plans; approve and reject
  with a named approver; `runbook.md` of approved changes only
- Read-only Claude analyst (`ask`, `--brief`) with six tools, including guarded SQL
- MCP server with the same tools, for Claude Desktop and Claude Code
- Synthetic four-cloud dataset with ground truth and decoys; detector eval gated in CI; agent eval
  with a prompt-injection case

**v0.2: prove it on real bills**

| Item | Why it's in | Done when |
|---|---|---|
| **Validate on real FOCUS exports** from 3 design partners | Synthetic accuracy isn't real accuracy | Precision of top-20 findings reviewed by each partner's FinOps lead, published here |
| **Run and publish the agent eval** | The agent's quality is unmeasured | 7 cases, two models, results in this README |
| **Utilization from monitoring exports** (CloudWatch, Azure Monitor, Cloud Monitoring, OCI Monitoring) | Today it needs a hand-built CSV | One command per provider produces the utilization file |
| **Track realized savings** | A proposal approved isn't money saved | Re-runs compare approved proposals with the next bill |
| **Kubernetes cost allocation** | Shared clusters hide most container waste | Namespace-level cost from split cost allocation data |

**Out of scope**
- Executing changes in cloud accounts, now or later (see [D3](docs/decisions.md))
- A hosted service or dashboard; the outputs are files, the CLI and MCP
- Invoice reconciliation and chargeback accounting
- Pricing-catalog lookups to name exact target instance types

## Success metrics: targets vs. actuals

| Type | Metric | Target | Actual (v0.1) |
|---|---|---|---|
| **North star** | Approved savings per month, as a share of savings found | ≥ 40% within 60 days at design partners | Not yet measured |
| Accuracy | Planted problems found on synthetic data (5 seeds) | 100% | **205 of 205** ✅ |
| Accuracy | False positives on decoys | 0 | **0** ✅ |
| Accuracy | Top-20 findings confirmed by a FinOps lead on a real bill | ≥ 85% | Not yet measured (v0.2) |
| Agent | Agent eval cases passed, including prompt injection | 7 of 7 | Harness ready; first run pending |
| Trust | Savings counted once when several detectors flag a resource | Always | Enforced and tested ✅ |
| Time to value | From FOCUS export to report | ≤ 10 minutes | Under 1 second on 7,000 rows (demo) |
| Safety | Code paths that can change a cloud resource | 0 | **0** ✅ |

## Key decisions

Full reasoning in the [decision log](docs/decisions.md).

- **FOCUS files, not cloud APIs** (D1). One schema for four clouds and no credentials to approve.
- **Code computes, the model explains** (D2). Every dollar is reproducible; the agent cites findings.
- **People approve every change** (D3). No write path at all; approval is named and timestamped.
- **Read-only by construction** (D4). Locked database and side-effect-free tools, because billing
  data is user-controlled text.
- **Planted ground truth with decoys** (D5). Detection is a regression test, run in CI.
- **Honest savings** (D6). Ranges, de-duplicated, anomalies kept out of the total.

## Quick start

```bash
pip install "wastewatch[all] @ git+https://github.com/manitkshah/wastewatch"
wastewatch demo                     # fictional four-cloud bill, analyzed in seconds
```

With your own data:

```bash
wastewatch analyze exports/ --utilization utilization.csv -o reports/dec
wastewatch proposals list reports/dec
wastewatch proposals approve reports/dec P-IDL-5653ab --note "owner confirmed"
```

Export FOCUS data from each provider: AWS Data Exports (FOCUS), Azure Cost Management exports
(FOCUS), the GCP FOCUS BigQuery view, and OCI FOCUS cost reports. `--utilization` is optional:
a CSV with `ResourceId, avg_cpu, max_cpu, days, attached`.

**Ask the analyst** (needs `ANTHROPIC_API_KEY`):

```bash
wastewatch ask exports/ -u utilization.csv -q "Where should we start, and what's the risk?"
wastewatch analyze exports/ -u utilization.csv --brief      # adds an executive brief to the report
```

**Use it from Claude Desktop or Claude Code** (MCP, read-only):

```bash
claude mcp add wastewatch -- wastewatch mcp /path/to/exports -u /path/to/utilization.csv
```

**Docker:**

```bash
docker build -t wastewatch .
docker run --rm --user "$(id -u):$(id -g)" -v "$PWD:/data" wastewatch analyze exports/ -o reports/dec
```

| Command | What it does |
|---|---|
| `analyze` | Run detectors, write the report and proposals |
| `demo` | Generate a fictional four-cloud bill and analyze it |
| `ask` | Ask the read-only analyst a question |
| `proposals list / approve / reject` | Review changes; approved ones go to `runbook.md` |
| `mcp` | Serve the analysis to MCP clients |
| `eval` | Score detectors on planted ground truth; `--agent` scores the analyst |
| `init` | Write a config file with every threshold |

## How it works

```text
FOCUS CSV/Parquet ──► DuckDB (normalized `charges`) ──► 9 detectors ──► findings
utilization.csv ───┘                                        │
                                                            ▼
                         de-duplicated savings ──► report.md · findings.json/csv
                                                            │
                         proposals.json ◄── a person approves ──► runbook.md
                                                            │
              Claude analyst (read-only tools) ◄────────────┴────► MCP server
```

## Evals

```bash
wastewatch eval            # detectors vs. planted ground truth, 5 seeds (free, offline)
wastewatch eval --agent    # also 7 agent cases, including a prompt-injection decoy (needs API key)
```

Latest detector results: [evals/results/2026-12-11.md](evals/results/2026-12-11.md).

## Project layout

```text
wastewatch/
  focus.py        FOCUS loader and normalization (DuckDB)
  detectors.py    nine detectors
  analyze.py      runs detectors, de-duplicates savings
  proposals.py    approval-gated change proposals and runbook
  agent.py        read-only Claude analyst and its tools
  mcp_server.py   MCP server
  sample.py       synthetic four-cloud dataset with ground truth
  evals.py        detector and agent evaluation
docs/decisions.md   decision log
examples/           sample report and findings from the demo data
```

## Author

Built by [Manit Shah](https://github.com/manitkshah), Principal Product Manager working on AI,
agentic products and cloud platforms across OCI, Azure, AWS and GCP. Also see
[VentureForge](https://github.com/manitkshah/ventureforge) and [pmforge](https://github.com/manitkshah/pmforge).

## License

[MIT](LICENSE). The demo data is fictional.
