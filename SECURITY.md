# Security

WasteWatch is built to be safe to point at real billing data.

- **No cloud credentials.** It reads exported billing files (FOCUS CSV or Parquet) and an optional
  utilization CSV. It never connects to a cloud account and can't change anything in one.
- **Changes need a person.** Findings become proposals. Only a person can approve one
  (`wastewatch proposals approve`), and approval only adds it to `runbook.md`. Nothing is executed.
- **The agent is read-only.** Its tools query the analysis. After loading, the database is locked
  (`enable_external_access = false`, `lock_configuration = true`), so queries can't read files or reach
  the network, and SQL is limited to single `SELECT` statements.
- **Billing data is untrusted text.** Resource names and tags are user-controlled; the agent is told
  to treat them as data, and the agent evaluation includes a prompt-injection case hidden in a
  resource name.
- **What leaves your machine.** Only with `ask`, `--brief` or `eval --agent`: tool results (aggregates,
  findings, query rows) are sent to the Anthropic API. The detectors, reports and MCP server run locally.

Report vulnerabilities privately through GitHub's "Report a vulnerability" on this repository.
