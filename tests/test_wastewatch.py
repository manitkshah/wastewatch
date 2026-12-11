"""Offline tests: loader, detectors, analysis, proposals, agent (with a fake client), MCP, CLI, evals."""

from __future__ import annotations

import asyncio
import csv
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

from wastewatch.agent import Tools, check_sql, run
from wastewatch.analyze import analyze
from wastewatch.cli import app
from wastewatch.config import Config
from wastewatch.evals import agent_cases, detector_eval
from wastewatch.focus import FocusError, load
from wastewatch.proposals import ProposalStore
from wastewatch.report import write
from wastewatch.sample import write as write_sample


@pytest.fixture(scope="module")
def sample(tmp_path_factory) -> Path:
    return write_sample(tmp_path_factory.mktemp("sample"))


@pytest.fixture()
def analysis(sample):
    return analyze(load([sample / "focus.csv"], sample / "utilization.csv"))


# ------------------------------------------------------------------ loading


def test_loads_focus_and_normalizes(sample):
    ds = load([sample])  # a folder works; utilization.csv in it is ignored as billing data
    assert ds.providers == ["AWS", "Google Cloud", "Microsoft", "Oracle"]
    assert ds.days == 60 and ds.start == "2026-10-01"
    assert not ds.has_utilization


def test_focus_13_provider_column_alias(tmp_path, sample):
    with open(sample / "focus.csv") as f:
        rows = [r for r in csv.DictReader(f) if r["ProviderName"] == "Oracle"][:50]
    for r in rows:
        r["ServiceProviderName"] = r.pop("ProviderName")
    path = tmp_path / "v13.csv"
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    assert load([path]).providers == ["Oracle"]


def test_parquet(tmp_path, sample):
    import duckdb

    duckdb.sql(
        f"COPY (SELECT * FROM read_csv('{sample / 'focus.csv'}', all_varchar=true)) TO "
        f"'{tmp_path / 'focus.parquet'}' (FORMAT parquet)"
    )
    assert load([tmp_path / "focus.parquet"]).rows == load([sample / "focus.csv"]).rows


def test_clear_errors(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("date,cost\n2026-01-01,5\n")
    with pytest.raises(FocusError, match="ChargePeriodStart"):
        load([bad])
    with pytest.raises(FocusError, match="not found"):
        load([tmp_path / "missing.csv"])


# ------------------------------------------------------------------ detection and analysis


def test_every_planted_problem_found_and_no_decoys():
    r = detector_eval(seeds=(7, 42))
    assert r["overall"]["fp"] == 0 and r["overall"]["fn"] == 0, r["errors"]


def test_utilization_detectors_skip_without_utilization(sample):
    a = analyze(load([sample / "focus.csv"]))
    assert set(a.skipped) == {"idle_resources", "rightsizing", "unattached_storage"}
    assert a.summary["findings_by_detector"]["unused_commitments"] == 2


def test_savings_are_deduplicated(analysis):
    s = analysis.summary
    naive = sum(f.savings[1] for f in analysis.findings)
    assert s["savings_monthly"][1] < naive
    assert s["savings_monthly"][0] <= s["savings_monthly"][1] <= s["savings_monthly"][2]
    assert all(f.savings == (0, 0, 0) for f in analysis.findings if f.detector in ("cost_anomalies", "untagged_spend"))
    com = [f for f in analysis.findings if f.detector == "commitment_opportunity"]
    assert all("waste_removed_monthly" in f.evidence for f in com)


def test_weekly_batch_is_not_an_anomaly(analysis):
    anomalies = [f for f in analysis.findings if f.detector == "cost_anomalies"]
    assert [f.provider for f in anomalies] == ["Google Cloud"]


def test_config_overrides(tmp_path, sample):
    cfg_file = tmp_path / "c.toml"
    cfg_file.write_text("idle_avg_cpu = 0.1\nidle_max_cpu = 0.1\n")
    a = analyze(load([sample / "focus.csv"], sample / "utilization.csv"), Config.load(cfg_file))
    assert a.summary["findings_by_detector"]["idle_resources"] == 0
    cfg_file.write_text("nonsense = 1\n")
    with pytest.raises(ValueError, match="Unknown settings"):
        Config.load(cfg_file)


def test_example_config_matches_defaults():
    example = Path(__file__).parent.parent / "wastewatch" / "wastewatch.example.toml"
    cfg = Config.load(example)
    assert cfg.idle_avg_cpu == Config().idle_avg_cpu and cfg.previous_gen_patterns == Config().previous_gen_patterns


# ------------------------------------------------------------------ reports and proposals


def test_report_and_proposals_flow(analysis, tmp_path):
    folder = write(analysis, tmp_path / "r")
    assert (folder / "report.md").read_text().startswith("# WasteWatch report")
    assert json.loads((folder / "findings.json").read_text())
    store = ProposalStore(folder / "proposals.json")
    added = store.sync(analysis)
    assert added > 0 and all(p.status == "proposed" for p in store.items.values())
    assert store.sync(analysis) == 0  # idempotent
    idle = next(p for p in store.items.values() if p.detector == "idle_resources")
    store.decide(idle.id, "approved", "manit", "owner confirmed")
    store.save()
    again = ProposalStore(folder / "proposals.json")
    assert again.items[idle.id].status == "approved" and again.items[idle.id].history[0]["by"] == "manit"
    book = again.runbook()
    assert idle.id in book and "doesn't run anything" in book
    assert sum(p.status == "approved" for p in again.items.values()) == 1
    with pytest.raises(ValueError):
        again.decide(idle.id, "executed")


# ------------------------------------------------------------------ agent safety and loop


def test_sql_guard():
    assert check_sql("select provider, sum(effective_cost) from charges group by 1;")
    for q in [
        "delete from charges",
        "select 1; drop table charges",
        "select * from read_parquet('x')",
        "with t as (select 1) insert into charges select * from t",
        "ATTACH 'x.db'",
        "pragma version",
    ]:
        with pytest.raises(ValueError):
            check_sql(q)


def test_tools_lock_the_database(analysis):
    t = Tools(analysis)
    assert t.t_run_sql("select count(*) n from charges")["rows"][0]["n"] == analysis.dataset.rows
    with pytest.raises(Exception, match=r"(?i)permission|disabled|external"):
        analysis.dataset.con.execute("select * from read_csv('/etc/hostname')")
    rows = t.t_query_spend(["provider"])
    assert rows[0]["cost_basis"] == "monthly"
    with pytest.raises(ValueError):
        t.t_query_spend(["password"])


def block(**kw):
    return SimpleNamespace(**kw)


class FakeClient:
    """Calls get_summary, then answers with the savings figure it was given."""

    def __init__(self):
        self.calls = []
        self.messages = self

    def create(self, **kw):
        self.calls.append(kw)
        last = kw["messages"][-1]["content"]
        usage = SimpleNamespace(input_tokens=100, output_tokens=20)
        if isinstance(last, str):
            return SimpleNamespace(content=[block(type="tool_use", id="t1", name="get_summary", input={})], usage=usage)
        summary = json.loads(last[0]["content"])
        text = f"Base savings are ${summary['savings_monthly'][1]:,.2f} per month."
        return SimpleNamespace(content=[block(type="text", text=text)], usage=usage)


def test_agent_loop_uses_tools(analysis):
    client = FakeClient()
    ans = run(analysis, "How much could we save?", client=client)
    assert ans.trace == [{"tool": "get_summary", "input": {}, "error": False}]
    assert f"{analysis.summary['savings_monthly'][1]:,.2f}" in ans.text
    assert "untrusted" in client.calls[0]["system"]
    assert {t["name"] for t in client.calls[0]["tools"]} >= {"run_sql", "list_findings"}
    case = next(c for c in agent_cases() if c.id == "total-savings")
    assert case.check(ans.text, analysis)


def test_agent_tool_errors_go_back_to_the_model(analysis):
    class BadThenGood(FakeClient):
        def create(self, **kw):
            self.calls.append(kw)
            last = kw["messages"][-1]["content"]
            if isinstance(last, str):
                return SimpleNamespace(
                    content=[block(type="tool_use", id="x", name="run_sql", input={"query": "drop table charges"})],
                    usage=None,
                )
            assert last[0]["is_error"] is True
            return SimpleNamespace(content=[block(type="text", text="Can't do that.")], usage=None)

    assert run(analysis, "q", client=BadThenGood()).text == "Can't do that."


# ------------------------------------------------------------------ MCP and CLI


def test_mcp_server_lists_tools(sample):
    from wastewatch.mcp_server import build

    server = build([str(sample / "focus.csv")], str(sample / "utilization.csv"))
    tools = asyncio.run(server.list_tools())
    names = {t.name for t in (tools.tools if hasattr(tools, "tools") else tools)}
    assert {"get_summary", "list_findings", "get_finding", "query_spend", "run_sql", "list_proposals"} <= names


def test_cli_demo_analyze_and_approve(tmp_path, monkeypatch):
    monkeypatch.setenv("COLUMNS", "200")
    runner = CliRunner()
    res = runner.invoke(app, ["demo", "--out", str(tmp_path)])
    assert res.exit_code == 0, res.output
    assert "Savings found" in res.output
    report = tmp_path / "report"
    pid = json.loads((report / "proposals.json").read_text())[0]["id"]
    res = runner.invoke(app, ["proposals", "approve", str(report), pid, "--by", "tester"])
    assert res.exit_code == 0 and pid in (report / "runbook.md").read_text()
    res = runner.invoke(
        app,
        ["analyze", str(tmp_path / "data" / "focus.csv"), "-o", str(tmp_path / "r2"), "--only", "unused_commitments"],
    )
    assert res.exit_code == 0 and (tmp_path / "r2" / "report.md").exists()
    res = runner.invoke(app, ["analyze", str(tmp_path / "nope.csv")])
    assert res.exit_code == 1 and "not found" in res.output
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    res = runner.invoke(app, ["ask", str(tmp_path / "data" / "focus.csv"), "-q", "hi"])
    assert res.exit_code == 1 and "ANTHROPIC_API_KEY" in res.output
