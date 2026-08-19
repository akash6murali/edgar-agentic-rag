#!/usr/bin/env python3
"""
SEC EDGAR Financial Statement Data Sets — Ingestion Script

Usage:
    export DATABASE_URL="postgresql://user:pass@host:port/dbname"
    python3 ingest.py /path/to/zip/files

Loads sub.txt, tag.txt, num.txt from each quarterly ZIP into PostgreSQL.
Skips quarters already loaded. Safe to re-run.
"""

import os
import sys
import zipfile
import io
import pandas as pd
import psycopg2
from psycopg2.extras import execute_values
from pathlib import Path

CHUNK_SIZE = 10_000  # rows per INSERT batch

# Only ingest these metrics — covers all common financial statement line items.
# Filtering here keeps num table ~5% of its raw size, fitting Railway free tier.
KEY_METRICS = {
    # Revenue
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "SalesRevenueNet",
    "SalesRevenueGoodsNet",
    # Profitability
    "GrossProfit",
    "OperatingIncomeLoss",
    "NetIncomeLoss",
    "NetIncomeLossAvailableToCommonStockholdersBasic",
    "ComprehensiveIncomeNetOfTax",
    # EPS
    "EarningsPerShareBasic",
    "EarningsPerShareDiluted",
    # Costs
    "CostOfRevenue",
    "CostOfGoodsAndServicesSold",
    "CostOfGoodsSold",
    "OperatingExpenses",
    "ResearchAndDevelopmentExpense",
    "SellingGeneralAndAdministrativeExpense",
    # Balance sheet — assets
    "Assets",
    "AssetsCurrent",
    "CashAndCashEquivalentsAtCarryingValue",
    "CashCashEquivalentsAndShortTermInvestments",
    "Goodwill",
    "IntangibleAssetsNetExcludingGoodwill",
    # Balance sheet — liabilities
    "Liabilities",
    "LiabilitiesCurrent",
    "LongTermDebt",
    "LongTermDebtNoncurrent",
    "DebtCurrent",
    # Equity
    "StockholdersEquity",
    "RetainedEarningsAccumulatedDeficit",
    "CommonStockSharesOutstanding",
    # Cash flow
    "NetCashProvidedByUsedInOperatingActivities",
    "NetCashProvidedByUsedInInvestingActivities",
    "NetCashProvidedByUsedInFinancingActivities",
    "CapitalExpendituresIncurringObligation",
    "PaymentsToAcquirePropertyPlantAndEquipment",
    # Other useful
    "InterestExpense",
    "IncomeTaxExpenseBenefit",
    "DepreciationDepletionAndAmortization",
    "WeightedAverageNumberOfSharesOutstandingBasic",
    "WeightedAverageNumberOfDilutedSharesOutstanding",
}

# ── Schema ────────────────────────────────────────────────────────────────────

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS loaded_quarters (
    quarter    VARCHAR(10) PRIMARY KEY,
    loaded_at  TIMESTAMP   DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS sub (
    adsh        VARCHAR(20) PRIMARY KEY,
    cik         BIGINT,
    name        VARCHAR(150),
    sic         SMALLINT,
    countryba   VARCHAR(2),
    stprba      VARCHAR(2),
    cityba      VARCHAR(30),
    zipba       VARCHAR(10),
    bas1        VARCHAR(40),
    bas2        VARCHAR(40),
    baph        VARCHAR(20),
    countryma   VARCHAR(2),
    stprma      VARCHAR(2),
    cityma      VARCHAR(30),
    zipma       VARCHAR(10),
    mas1        VARCHAR(40),
    mas2        VARCHAR(40),
    countryinc  VARCHAR(3),
    stprinc     VARCHAR(2),
    ein         VARCHAR(10),
    former      VARCHAR(150),
    changed     VARCHAR(8),
    afs         VARCHAR(5),
    wksi        SMALLINT,
    fye         VARCHAR(4),
    form        VARCHAR(10),
    period      VARCHAR(8),
    fy          SMALLINT,
    fp          VARCHAR(2),
    filed       VARCHAR(8),
    accepted    VARCHAR(30),
    prevrpt     SMALLINT,
    detail      SMALLINT,
    instance    VARCHAR(40),
    nciks       SMALLINT,
    aciks       TEXT
);

CREATE TABLE IF NOT EXISTS tag (
    tag         VARCHAR(256),
    version     VARCHAR(20),
    custom      SMALLINT,
    abstract    SMALLINT,
    datatype    VARCHAR(20),
    iord        VARCHAR(1),
    crdr        VARCHAR(1),
    tlabel      VARCHAR(512),
    doc         TEXT,
    PRIMARY KEY (tag, version)
);

CREATE TABLE IF NOT EXISTS num (
    adsh        VARCHAR(20),
    tag         VARCHAR(256),
    version     VARCHAR(20),
    ddate       VARCHAR(8),
    qtrs        SMALLINT,
    uom         VARCHAR(20),
    segments    TEXT,
    coreg       VARCHAR(256),
    value       NUMERIC(28,4),
    footnote    VARCHAR(512)
);

CREATE INDEX IF NOT EXISTS idx_sub_cik    ON sub(cik);
CREATE INDEX IF NOT EXISTS idx_sub_form   ON sub(form);
CREATE INDEX IF NOT EXISTS idx_sub_period ON sub(period);
CREATE INDEX IF NOT EXISTS idx_num_adsh   ON num(adsh);
CREATE INDEX IF NOT EXISTS idx_num_tag    ON num(tag);
CREATE INDEX IF NOT EXISTS idx_num_ddate  ON num(ddate);
CREATE INDEX IF NOT EXISTS idx_num_qtrs   ON num(qtrs);
"""

# ── Helpers ───────────────────────────────────────────────────────────────────

def get_conn():
    url = os.environ.get("DATABASE_URL")
    if not url:
        sys.exit("ERROR: set DATABASE_URL environment variable first.")
    return psycopg2.connect(url, connect_timeout=30)


def setup_schema(conn):
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL)
        # Fix column widths if table was already created with wrong sizes
        cur.execute("ALTER TABLE sub ALTER COLUMN accepted TYPE VARCHAR(30)")
    conn.commit()
    print("Schema ready.\n")


def is_loaded(conn, quarter):
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM loaded_quarters WHERE quarter = %s", (quarter,))
        return cur.fetchone() is not None


def mark_loaded(conn, quarter):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO loaded_quarters (quarter) VALUES (%s) ON CONFLICT DO NOTHING",
            (quarter,)
        )
    conn.commit()


def read_tsv(zf, filename):
    """Read a tab-delimited file from inside a ZIP into a DataFrame."""
    with zf.open(filename) as f:
        return pd.read_csv(
            f,
            sep="\t",
            dtype=str,
            keep_default_na=False,
            encoding="utf-8",
            on_bad_lines="skip",
        )


def df_to_tuples(df):
    """Replace empty strings with None and convert to list of tuples."""
    return [
        tuple(None if v == "" else v for v in row)
        for row in df.itertuples(index=False)
    ]


def insert_df(conn, table, df, conflict_target):
    """Bulk insert a DataFrame with ON CONFLICT DO NOTHING."""
    if df.empty:
        return 0
    cols = ", ".join(f'"{c}"' for c in df.columns)
    query = f'INSERT INTO {table} ({cols}) VALUES %s ON CONFLICT ({conflict_target}) DO NOTHING'
    rows = df_to_tuples(df)
    with conn.cursor() as cur:
        execute_values(cur, query, rows, page_size=CHUNK_SIZE)
    conn.commit()
    return len(rows)


# ── Per-table loaders ─────────────────────────────────────────────────────────

def load_sub(conn, zf):
    print("  sub  ... ", end="", flush=True)
    df = read_tsv(zf, "sub.txt")
    n = insert_df(conn, "sub", df, "adsh")
    print(f"{n:>8,} rows")


def load_tag(conn, zf):
    print("  tag  ... ", end="", flush=True)
    df = read_tsv(zf, "tag.txt")
    n = insert_df(conn, "tag", df, "tag, version")
    print(f"{n:>8,} rows")


def load_num(conn, zf):
    """Stream num.txt in chunks, keeping only KEY_METRICS to save disk space."""
    print("  num  ... ", end="", flush=True)
    total = 0

    with zf.open("num.txt") as f:
        reader = pd.read_csv(
            f,
            sep="\t",
            dtype=str,
            keep_default_na=False,
            encoding="utf-8",
            on_bad_lines="skip",
            chunksize=CHUNK_SIZE,
        )
        cols = None
        for chunk in reader:
            chunk = chunk[chunk["tag"].isin(KEY_METRICS)]
            chunk = chunk[chunk["qtrs"].isin(["0", "4"])]   # annual + instant only
            chunk = chunk[chunk["segments"] == ""]           # consolidated entity only
            if chunk.empty:
                continue
            if cols is None:
                cols = ", ".join(f'"{c}"' for c in chunk.columns)
                query = f"INSERT INTO num ({cols}) VALUES %s"
            rows = df_to_tuples(chunk)
            with conn.cursor() as cur:
                execute_values(cur, query, rows, page_size=CHUNK_SIZE)
            conn.commit()
            total += len(rows)

    print(f"{total:>8,} rows")


# ── Main loop ─────────────────────────────────────────────────────────────────

def process_zip(conn, zip_path):
    quarter = zip_path.stem  # e.g. "2021q1"

    if is_loaded(conn, quarter):
        print(f"  {quarter}  already loaded — skipping")
        return

    print(f"[{quarter}]")
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        if "sub.txt" in names:
            load_sub(conn, zf)
        if "tag.txt" in names:
            load_tag(conn, zf)
        if "num.txt" in names:
            load_num(conn, zf)

    mark_loaded(conn, quarter)


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 ingest.py /path/to/zip/files")
        sys.exit(1)

    zip_dir = Path(sys.argv[1])
    # Only pick EDGAR quarterly ZIPs (e.g. 2021q1.zip), not other ZIPs
    zip_files = sorted(p for p in zip_dir.glob("202[5-6]q[1-4].zip"))

    if not zip_files:
        sys.exit(f"No EDGAR ZIP files found in {zip_dir}")

    print(f"Found {len(zip_files)} quarterly ZIP files:")
    for z in zip_files:
        print(f"  {z.name}")
    print()

    conn = get_conn()
    setup_schema(conn)

    for zip_path in zip_files:
        process_zip(conn, zip_path)

    # Final row counts
    print("\n── Row counts ──────────────────────")
    with conn.cursor() as cur:
        for table in ("sub", "tag", "num", "loaded_quarters"):
            cur.execute(f"SELECT COUNT(*) FROM {table}")
            print(f"  {table:<20} {cur.fetchone()[0]:>12,}")

    conn.close()
    print("\nDone.")


if __name__ == "__main__":
    main()
