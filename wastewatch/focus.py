"""Load FOCUS cost and usage exports (CSV or Parquet, any of OCI, AWS, Azure, GCP) into DuckDB.

Everything downstream queries one normalized view, ``charges``. Column names differ slightly across
FOCUS versions and providers (``ProviderName`` became ``ServiceProviderName`` in FOCUS 1.3), so the
loader maps known aliases and fills optional columns with NULL.
"""

from __future__ import annotations

import glob
from dataclasses import dataclass, field
from pathlib import Path

import duckdb

# Normalized column → FOCUS names to look for, in order of preference.
COLUMNS: dict[str, tuple[str, ...]] = {
    "charge_start": ("ChargePeriodStart",),
    "effective_cost": ("EffectiveCost", "BilledCost"),
    "billed_cost": ("BilledCost",),
    "list_cost": ("ListCost",),
    "provider": ("ServiceProviderName", "ProviderName", "x_Provider"),
    "billing_account": ("BillingAccountId",),
    "sub_account": ("SubAccountName", "SubAccountId"),
    "service": ("ServiceName",),
    "service_category": ("ServiceCategory",),
    "region": ("RegionId", "RegionName"),
    "resource_id": ("ResourceId",),
    "resource_name": ("ResourceName",),
    "resource_type": ("ResourceType",),
    "charge_category": ("ChargeCategory",),
    "charge_description": ("ChargeDescription",),
    "pricing_category": ("PricingCategory",),
    "commitment_id": ("CommitmentDiscountId",),
    "commitment_type": ("CommitmentDiscountType",),
    "commitment_status": ("CommitmentDiscountStatus",),
    "sku": ("SkuId", "SkuMeter"),
    "sku_details": ("SkuPriceDetails",),
    "consumed_quantity": ("ConsumedQuantity",),
    "consumed_unit": ("ConsumedUnit",),
    "tags": ("Tags",),
    "currency": ("BillingCurrency",),
}
REQUIRED = ("charge_start", "effective_cost", "service")
NUMERIC = {"effective_cost", "billed_cost", "list_cost", "consumed_quantity"}


class FocusError(ValueError):
    """The input isn't usable FOCUS data; the message says what to fix."""


@dataclass
class Dataset:
    con: duckdb.DuckDBPyConnection
    files: list[str]
    rows: int
    start: str
    end: str
    days: int
    currencies: list[str]
    providers: list[str]
    missing_optional: list[str] = field(default_factory=list)
    has_utilization: bool = False

    def sql(self, query: str, params: list | None = None) -> list[tuple]:
        return self.con.execute(query, params or []).fetchall()

    def dicts(self, query: str, params: list | None = None) -> list[dict]:
        cur = self.con.execute(query, params or [])
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row, strict=True)) for row in cur.fetchall()]


def _expand(paths: list[str | Path]) -> list[str]:
    files: list[str] = []
    for p in paths:
        p = Path(p)
        if p.is_dir():
            files += sorted(
                str(f)
                for ext in ("csv", "csv.gz", "parquet")
                for f in p.rglob(f"*.{ext}")
                if f.name not in ("utilization.csv",)
            )
        else:
            files += sorted(glob.glob(str(p))) or [str(p)]
    missing = [f for f in files if not Path(f).exists()]
    if missing:
        raise FocusError(f"File not found: {missing[0]}")
    if not files:
        raise FocusError("No FOCUS files found. Pass CSV or Parquet exports, or a folder that contains them.")
    return files


def _reader(files: list[str]) -> str:
    quoted = ", ".join(f"'{f}'" for f in files)
    if all(f.endswith(".parquet") for f in files):
        return f"read_parquet([{quoted}], union_by_name=true)"
    if any(f.endswith(".parquet") for f in files):
        raise FocusError("Mix of CSV and Parquet files; load one format at a time.")
    return f"read_csv([{quoted}], union_by_name=true, header=true, all_varchar=true)"


def load(paths: list[str | Path], utilization: str | Path | None = None) -> Dataset:
    """Load FOCUS files into an in-memory DuckDB database with a normalized ``charges`` view."""
    files = _expand(paths)
    con = duckdb.connect(":memory:")
    con.execute("SET TimeZone = 'UTC'")
    try:
        con.execute(f"CREATE TABLE raw AS SELECT * FROM {_reader(files)}")
    except duckdb.Error as exc:
        raise FocusError(f"Couldn't read the input: {exc}") from exc
    present = {c[0] for c in con.execute("DESCRIBE raw").fetchall()}

    select, missing = [], []
    for col, names in COLUMNS.items():
        src = next((n for n in names if n in present), None)
        if src is None:
            if col in REQUIRED:
                raise FocusError(
                    f"Missing required FOCUS column {names[0]}. Is this a FOCUS export? Found: "
                    + ", ".join(sorted(present)[:12])
                )
            missing.append(names[0])
            select.append(f"NULL AS {col}")
        elif col in NUMERIC:
            select.append(f'TRY_CAST("{src}" AS DOUBLE) AS {col}')
        elif col == "charge_start":
            select.append(f'CAST(TRY_CAST("{src}" AS TIMESTAMPTZ) AS DATE) AS {col}')
        else:
            select.append(f"NULLIF(CAST(\"{src}\" AS VARCHAR), '') AS {col}")
    con.execute(f"CREATE TABLE charges AS SELECT {', '.join(select)} FROM raw")
    con.execute("DROP TABLE raw")
    con.execute(
        "UPDATE charges SET provider = COALESCE(provider, 'Unknown'), effective_cost = COALESCE(effective_cost, 0)"
    )

    bad = con.execute("SELECT count(*) FROM charges WHERE charge_start IS NULL").fetchone()[0]
    if bad:
        raise FocusError(f"{bad} rows have an unreadable ChargePeriodStart. Expected ISO 8601 timestamps.")
    rows, start, end = con.execute("SELECT count(*), min(charge_start), max(charge_start) FROM charges").fetchone()
    if not rows:
        raise FocusError("The input has no rows.")
    currencies = [
        r[0] for r in con.execute("SELECT DISTINCT currency FROM charges WHERE currency IS NOT NULL").fetchall()
    ]
    if len(currencies) > 1:
        raise FocusError(f"Multiple billing currencies ({', '.join(currencies)}). Analyze one currency at a time.")
    providers = [r[0] for r in con.execute("SELECT DISTINCT provider FROM charges ORDER BY 1").fetchall()]

    has_util = False
    if utilization:
        util = Path(utilization)
        if not util.exists():
            raise FocusError(f"Utilization file not found: {util}")
        con.execute(
            "CREATE TABLE utilization AS SELECT ResourceId AS resource_id, TRY_CAST(avg_cpu AS DOUBLE) AS avg_cpu, "
            "TRY_CAST(max_cpu AS DOUBLE) AS max_cpu, TRY_CAST(days AS INTEGER) AS days, "
            "lower(CAST(attached AS VARCHAR)) AS attached FROM read_csv(?, header=true, all_varchar=true)",
            [str(util)],
        )
        has_util = True
    else:
        con.execute(
            "CREATE TABLE utilization (resource_id VARCHAR, avg_cpu DOUBLE, max_cpu DOUBLE, days INTEGER, "
            "attached VARCHAR)"
        )
    return Dataset(
        con=con,
        files=files,
        rows=rows,
        start=str(start),
        end=str(end),
        days=(end - start).days + 1,
        currencies=currencies or ["USD"],
        providers=providers,
        missing_optional=missing,
        has_utilization=has_util,
    )
