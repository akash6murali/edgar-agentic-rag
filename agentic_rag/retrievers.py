"""The three retrieval backends. Each returns a list[Evidence]."""

import re
from functools import lru_cache

from .config import DATABASE_URL, TOP_K, embed_model, fast_llm
from .state import Evidence

# --- 1. Internal docs (PGVector cosine search on filing_sections) ------------

# Known tickers — used to detect company mentions in the query for pre-filtering
_KNOWN_TICKERS = {
    "AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "META", "TSLA", "BRK-B",
    "JPM", "V", "UNH", "XOM", "MA", "JNJ", "PG", "HD", "COST", "ABBV",
    "BAC", "KO", "CVX", "MRK", "WMT", "NFLX", "CRM", "PEP", "AMD", "TMO",
    "ORCL", "ADBE", "CSCO", "ACN", "MCD", "ABT", "QCOM", "DHR", "WFC",
    "NKE", "TXN", "PM", "CAT", "AMGN", "GE", "INTU", "IBM", "RTX", "GS",
    "SPGI", "LOW", "AMAT", "DE",
}

_SECTION_KEYWORDS = {
    "risk":       "Risk Factors",
    "risks":      "Risk Factors",
    "mda":        "MD&A",
    "md&a":       "MD&A",
    "management": "MD&A",
    "discussion": "MD&A",
    "business":   "Business Overview",
    "overview":   "Business Overview",
    "operations": "Business Overview",
}


def _extract_filters(query: str) -> dict:
    """Pull ticker, fiscal_year, and section hints from the query text."""
    import re
    tokens = re.findall(r"[A-Za-z0-9&-]+", query)
    upper  = [t.upper() for t in tokens]
    lower  = [t.lower() for t in tokens]

    ticker = next((t for t in upper if t in _KNOWN_TICKERS), None)

    years = re.findall(r"\b(202[5-9]|203\d)\b", query)
    year  = int(years[0]) if years else None

    section = next((_SECTION_KEYWORDS[t] for t in lower if t in _SECTION_KEYWORDS), None)

    return {"ticker": ticker, "fiscal_year": year, "section_name": section}


def search_docs(query: str, k: int = TOP_K) -> list[Evidence]:
    import psycopg2

    vec     = embed_model().encode(query, normalize_embeddings=True).tolist()
    vec_str = "[" + ",".join(str(v) for v in vec) + "]"
    filters = _extract_filters(query)

    # Build optional WHERE clauses from detected metadata
    # Params must match SQL placeholder order: SELECT score, WHERE..., ORDER BY, LIMIT
    conditions = []
    where_params: list = []
    if filters["ticker"]:
        conditions.append("ticker = %s")
        where_params.append(filters["ticker"])
    if filters["fiscal_year"]:
        conditions.append("fiscal_year = %s")
        where_params.append(filters["fiscal_year"])
    if filters["section_name"]:
        conditions.append("section_name = %s")
        where_params.append(filters["section_name"])

    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    params = [vec_str] + where_params + [vec_str, k]

    sql = f"""
        SELECT ticker, company_name, fiscal_year, section_name, content,
               1 - (embedding <=> %s::vector) AS score
        FROM   filing_sections
        {where}
        ORDER  BY embedding <=> %s::vector
        LIMIT  %s
    """

    conn = psycopg2.connect(DATABASE_URL, connect_timeout=15)
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
    finally:
        conn.close()

    filter_desc = ", ".join(f"{k}={v}" for k, v in filters.items() if v)
    out: list[Evidence] = []
    for ticker, company, fy, section, content, score in rows:
        citation = f"{ticker}:{fy}:{section}"
        out.append({"source": "docs", "content": content, "citation": citation})
    return out


# --- 2. SQL (text-to-SQL with a hard read-only guard) ------------------------


@lru_cache
def database():
    from langchain_community.utilities import SQLDatabase

    # Only expose the three EDGAR financial tables — filing_sections is doc-only
    return SQLDatabase.from_uri(
        DATABASE_URL,
        include_tables=["sub", "num", "tag"],
    )


_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|truncate|replace|attach|pragma|grant)\b",
    re.IGNORECASE,
)


def _is_safe(sql: str) -> bool:
    """Allow exactly one read-only statement. Never trust the LLM here."""
    stripped = sql.strip().rstrip(";")
    if ";" in stripped:
        return False
    if _FORBIDDEN.search(stripped):
        return False
    return bool(re.match(r"^\s*(select|with)\b", stripped, re.IGNORECASE))


SQL_PROMPT = """You write a single read-only PostgreSQL query against SEC EDGAR financial data.

Schema:
{schema}

Key relationships and conventions:
- sub.adsh = num.adsh  (submission ID links filings to numeric data)
- sub.cik  identifies the company; sub.name is the company name
- num.tag  is the XBRL metric name; num.value is the numeric amount (usually USD)
- num.ddate is the period end date as YYYYMMDD (VARCHAR); cast with TO_DATE(ddate,'YYYYMMDD') if needed
- num.qtrs = 4 means annual figure; qtrs = 0 means instant / balance-sheet value
- sub.period is also YYYYMMDD; sub.fy is the fiscal year (SMALLINT)
- To find a company: JOIN sub ON num.adsh = sub.adsh and filter sub.name ILIKE '%Apple%'
- EDGAR name aliases (use these, not the ticker or brand name):
    Google / Alphabet → ILIKE '%Alphabet%'
    Meta / Facebook   → ILIKE '%Meta Platforms%'
    Berkshire         → ILIKE '%Berkshire%'
    All others use the familiar company name (Apple, Microsoft, Nvidia, Amazon, etc.)

Common tag names (companies use different tags for the same concept — use OR to cover variants):
- Revenue:      'Revenues' OR 'RevenueFromContractWithCustomerExcludingAssessedTax' OR 'SalesRevenueNet'
- Net income:   'NetIncomeLoss'
- Gross profit: 'GrossProfit'
- Operating income: 'OperatingIncomeLoss'
- R&D expense:  'ResearchAndDevelopmentExpense'
- EPS basic:    'EarningsPerShareBasic'
- EPS diluted:  'EarningsPerShareDiluted'
- Total assets: 'Assets'
- Cash:         'CashAndCashEquivalentsAtCarryingValue'
- Long-term debt: 'LongTermDebt' OR 'LongTermDebtNoncurrent'
- Operating cash flow: 'NetCashProvidedByUsedInOperatingActivities'

Rules:
- SELECT or WITH only. No writes, no multiple statements, no semicolons mid-query.
- Add LIMIT 50 unless the query is already an aggregate.
- Use ILIKE for company name matching (case-insensitive).
- Return ONLY the SQL, no prose, no markdown fences.

Question: {question}
"""


def search_sql(query: str) -> list[Evidence]:
    db = database()
    prompt = SQL_PROMPT.format(schema=db.get_table_info(), question=query)
    sql = fast_llm().invoke(prompt).content.strip()
    sql = re.sub(r"^```(?:sql)?|```$", "", sql, flags=re.MULTILINE).strip()

    if not _is_safe(sql):
        return [{"source": "sql", "content": f"Rejected unsafe SQL: {sql}", "citation": "sql:rejected"}]

    try:
        result = db.run(sql)
    except Exception as exc:
        return [{"source": "sql", "content": f"Query failed: {exc}", "citation": "sql:error"}]

    if not result or result == "[]":
        return [{"source": "sql", "content": "Query returned no rows.", "citation": f"sql:{sql}"}]
    return [{"source": "sql", "content": str(result)[:4000], "citation": f"sql:{sql}"}]


# --- 3. Web ------------------------------------------------------------------


def search_web(query: str, k: int = 5) -> list[Evidence]:
    from langchain_tavily import TavilySearch

    tool = TavilySearch(max_results=k)
    payload = tool.invoke({"query": query})
    results = payload.get("results", []) if isinstance(payload, dict) else []
    return [
        {
            "source": "web",
            "content": r.get("content", ""),
            "citation": r.get("url", "web"),
        }
        for r in results
    ]


BACKENDS = {"docs": search_docs, "sql": search_sql, "web": search_web}
