"""WasteWatch command line."""

from __future__ import annotations

import json
import os
import shutil
from datetime import date
from pathlib import Path

import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.table import Table

from . import __version__
from .analyze import Analysis, analyze
from .config import Config
from .detectors import DETECTORS
from .focus import FocusError, load
from .proposals import ProposalStore
from .report import money, write

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="WasteWatch: find cloud waste across OCI, AWS, Azure and GCP from FOCUS billing data.",
)
proposals_app = typer.Typer(no_args_is_help=True, help="Review, approve and reject change proposals.")
app.add_typer(proposals_app, name="proposals")
console = Console()
err = Console(stderr=True)

DATA = typer.Argument(..., help="FOCUS export files (CSV or Parquet) or folders containing them.")
UTIL = typer.Option(None, "--utilization", "-u", help="CSV with ResourceId, avg_cpu, max_cpu, days, attached.")
CONFIG = typer.Option(None, "--config", "-c", help="TOML file overriding thresholds and assumptions.")
MODEL = typer.Option(os.environ.get("WASTEWATCH_MODEL", "claude-opus-5-5"), "--model", "-m")


def _fail(msg: str) -> typer.Exit:
    err.print(f"[red]Error:[/red] {msg}")
    return typer.Exit(1)


def _analyze(data: list[Path], utilization: Path | None, config: Path | None, only: str | None = None) -> Analysis:
    try:
        cfg = Config.load(config)
        detectors = [d.strip() for d in only.split(",")] if only else None
        if detectors and (bad := [d for d in detectors if d not in DETECTORS]):
            raise _fail(f"Unknown detector(s): {', '.join(bad)}. Options: {', '.join(DETECTORS)}")
        with console.status("Loading billing data..."):
            ds = load([str(p) for p in data], utilization)
        with console.status(f"Analyzing {ds.rows:,} rows..."):
            return analyze(ds, cfg, detectors)
    except (FocusError, ValueError) as exc:
        raise _fail(str(exc)) from exc


def _require_key() -> None:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise _fail("Set ANTHROPIC_API_KEY to use the agent. Everything else works without it.")


def _print_summary(a: Analysis, folder: Path | None = None) -> None:
    s = a.summary
    low, base, high = s["savings_monthly"]
    console.print(
        f"\n[bold]{money(s['monthly_spend'])}/month[/bold] across {', '.join(s['providers'])} ({s['period']})"
    )
    console.print(
        f"[green]Savings found: {money(base)}/month[/green] ({s['savings_share']:.0%}), range {money(low)}-{money(high)}"
    )
    if s["anomalies_monthly_at_risk"]:
        console.print(f"[yellow]Anomalies to explain: {money(s['anomalies_monthly_at_risk'])}/month[/yellow]")
    t = Table(show_header=True, header_style="bold")
    for col in ("ID", "Finding", "Provider", "Savings/mo", "Confidence"):
        t.add_column(col, justify="right" if col == "Savings/mo" else "left")
    for f in [f for f in a.findings if f.savings[1] > 0][:10]:
        t.add_row(f.id, f.title[:64], f.provider, money(f.savings[1]), f.confidence)
    console.print(t)
    if s["skipped_detectors"]:
        console.print(f"[dim]Skipped without --utilization: {', '.join(s['skipped_detectors'])}[/dim]")
    if folder:
        console.print(f"[dim]Report: {folder / 'report.md'} · proposals: wastewatch proposals list {folder}[/dim]")


@app.command("analyze")
def analyze_cmd(
    data: list[Path] = DATA,
    utilization: Path | None = UTIL,
    config: Path | None = CONFIG,
    out: Path | None = typer.Option(None, "--out", "-o", help="Report folder (default reports/<date>)."),
    only: str | None = typer.Option(None, "--only", help="Comma-separated detectors to run."),
    brief: bool = typer.Option(False, "--brief", help="Add an executive brief written by the agent (needs API key)."),
    model: str = MODEL,
):
    """Find waste and write a report, findings and change proposals."""
    if brief:
        _require_key()
    a = _analyze(data, utilization, config, only)
    folder = out or Path("reports") / date.today().isoformat()
    store = ProposalStore(folder / "proposals.json")
    text = None
    if brief:
        from .agent import brief as write_brief

        with console.status("Writing the executive brief..."):
            store.sync(a)
            text = write_brief(a, proposals=store, model=model).text
    write(a, folder, text)
    added = store.sync(a)
    store.save()
    _print_summary(a, folder)
    console.print(f"[dim]{added} new proposal(s) awaiting approval.[/dim]")


@app.command()
def demo(
    out: Path = typer.Option(Path("wastewatch-demo"), "--out", "-o"),
    seed: int = typer.Option(7, "--seed"),
):
    """Generate a fictional multi-cloud bill with planted waste, and analyze it."""
    from .sample import write as write_sample

    data = write_sample(out / "data", seed)
    console.print(f"Generated fictional FOCUS data for AWS, Azure, GCP and OCI in {data}")
    a = _analyze([data / "focus.csv"], data / "utilization.csv", None)
    folder = out / "report"
    write(a, folder)
    store = ProposalStore(folder / "proposals.json")
    store.sync(a)
    store.save()
    _print_summary(a, folder)
    console.print(
        f"\nNext: [bold]wastewatch ask {data / 'focus.csv'} -u {data / 'utilization.csv'} "
        '-q "Where should we start?"[/bold] (needs ANTHROPIC_API_KEY)'
    )


@app.command()
def ask(
    data: list[Path] = DATA,
    question: str = typer.Option(..., "--question", "-q", help="Your question, in plain language."),
    utilization: Path | None = UTIL,
    config: Path | None = CONFIG,
    report: Path | None = typer.Option(None, "--report", "-r", help="Report folder, to include proposal status."),
    model: str = MODEL,
):
    """Ask the FinOps agent a question about this data. Read-only."""
    from .agent import run

    _require_key()
    a = _analyze(data, utilization, config)
    store = ProposalStore(report / "proposals.json") if report else None
    with console.status("Thinking...") as status:
        ans = run(
            a,
            question,
            proposals=store,
            model=model,
            on_tool=lambda name, args: status.update(f"{name} {json.dumps(args)[:80]}"),
        )
    console.print(Markdown(ans.text))
    console.print(
        f"[dim]{len(ans.trace)} tool call(s) · {ans.usage['input_tokens']:,} in / "
        f"{ans.usage['output_tokens']:,} out tokens[/dim]"
    )


@proposals_app.command("list")
def proposals_list(
    report: Path = typer.Argument(..., exists=True, file_okay=False, help="Report folder."),
    status: str | None = typer.Option(None, "--status", "-s"),
):
    """List change proposals."""
    store = ProposalStore(report / "proposals.json")
    t = Table(show_header=True, header_style="bold")
    for col in ("ID", "Proposal", "Provider", "Savings/mo", "Status"):
        t.add_column(col)
    for p in sorted(store.items.values(), key=lambda p: -p.savings_monthly[1]):
        if status and p.status != status:
            continue
        color = {"approved": "green", "rejected": "red"}.get(p.status, "yellow")
        t.add_row(p.id, p.title[:60], p.provider, money(p.savings_monthly[1]), f"[{color}]{p.status}[/{color}]")
    console.print(t)


def _decide(report: Path, ids: list[str], status: str, by: str | None, note: str | None) -> None:
    store = ProposalStore(report / "proposals.json")
    try:
        for pid in ids:
            p = store.decide(pid, status, by, note)
            console.print(f"{p.id}: [bold]{status}[/bold] by {p.decided_by}")
    except KeyError as exc:
        raise _fail(str(exc.args[0])) from exc
    store.save()
    (report / "runbook.md").write_text(store.runbook(), encoding="utf-8")
    console.print(f"[dim]Runbook updated: {report / 'runbook.md'}[/dim]")


@proposals_app.command("approve")
def proposals_approve(
    report: Path = typer.Argument(..., exists=True, file_okay=False),
    ids: list[str] = typer.Argument(..., help="Proposal IDs."),
    by: str | None = typer.Option(None, "--by", help="Approver (default: your username)."),
    note: str | None = typer.Option(None, "--note"),
):
    """Approve proposals. Adds them to runbook.md; nothing is executed."""
    _decide(report, ids, "approved", by, note)


@proposals_app.command("reject")
def proposals_reject(
    report: Path = typer.Argument(..., exists=True, file_okay=False),
    ids: list[str] = typer.Argument(...),
    by: str | None = typer.Option(None, "--by"),
    note: str | None = typer.Option(None, "--note", help="Why, so the next run's reviewer knows."),
):
    """Reject proposals."""
    _decide(report, ids, "rejected", by, note)


@app.command()
def mcp(
    data: list[Path] = DATA,
    utilization: Path | None = UTIL,
    config: Path | None = CONFIG,
    report: Path | None = typer.Option(None, "--report", "-r", help="Report folder, to include proposals."),
):
    """Serve the analysis over MCP (stdio) for Claude Desktop, Claude Code and other clients."""
    from .mcp_server import serve

    serve(
        [str(p) for p in data],
        str(utilization) if utilization else None,
        str(config) if config else None,
        str(report / "proposals.json") if report else None,
    )


@app.command("eval")
def eval_cmd(
    agent: bool = typer.Option(False, "--agent", help="Also evaluate the agent's answers (needs API key)."),
    seeds: str = typer.Option("7,11,23,42,99", "--seeds"),
    out: Path = typer.Option(Path("evals/results"), "--out", "-o"),
    model: str = MODEL,
):
    """Score detectors against planted ground truth; optionally score the agent."""
    from .evals import agent_eval, detector_eval, detector_markdown

    if agent:
        _require_key()
    with console.status("Running detectors on synthetic data..."):
        r = detector_eval(tuple(int(s) for s in seeds.split(",")))
    out.mkdir(parents=True, exist_ok=True)
    md = detector_markdown(r)
    if agent:
        import tempfile

        from .agent import run
        from .sample import write as write_sample

        with tempfile.TemporaryDirectory() as tmp:
            folder = write_sample(Path(tmp))
            a = analyze(load([folder / "focus.csv"], folder / "utilization.csv"))
            with console.status("Asking the agent..."):
                ar = agent_eval(a, lambda q: run(a, q, model=model))
        md += f"\n# Agent ({model})\n\n{ar['passed']} of {ar['total']} checks passed.\n\n| Case | Check | Passed |\n|---|---|---|\n"
        md += "\n".join(f"| {c['id']} | {c['check']} | {'✅' if c['passed'] else '❌'} |" for c in ar["cases"]) + "\n"
        r["agent"] = ar
    (out / f"{date.today().isoformat()}.json").write_text(json.dumps(r, indent=2), encoding="utf-8")
    (out / f"{date.today().isoformat()}.md").write_text(md, encoding="utf-8")
    console.print(Markdown(md))


@app.command()
def init(path: Path = typer.Argument(Path("wastewatch.toml"))):
    """Write a config file with every threshold and assumption, ready to edit."""
    if path.exists():
        raise _fail(f"{path} already exists.")
    shutil.copy(Path(__file__).parent / "wastewatch.example.toml", path)
    console.print(f"Wrote {path}. Use it with --config {path}.")


@app.command()
def version():
    """Print the version."""
    console.print(f"wastewatch {__version__}")


def main() -> None:
    app()
