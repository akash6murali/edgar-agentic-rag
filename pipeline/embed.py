#!/usr/bin/env python3
"""
SEC EDGAR 10-K Docs — Extraction, Chunking, Embedding Pipeline

Usage:
    export DATABASE_URL="postgresql://..."
    export OPENAI_API_KEY="sk-..."
    python3 embed.py

Fetches 10-K filings for S&P 500 companies, extracts MD&A / Risk Factors /
Business sections, chunks them, embeds with OpenAI, stores in filing_sections.
"""

import os
import sys
import time
import psycopg2
from psycopg2.extras import execute_values
import tiktoken
from sentence_transformers import SentenceTransformer
from edgar import set_identity, Company

# ── Config ────────────────────────────────────────────────────────────────────

DATABASE_URL   = os.environ["DATABASE_URL"]
MIN_FISCAL_YEAR = 2025

EMBED_MODEL    = "BAAI/bge-base-en-v1.5"    # 768 dims, free, runs locally
CHUNK_TOKENS   = 400
OVERLAP_TOKENS = 50
BATCH_SIZE     = 64                          # chunks per encode() call

set_identity(os.environ.get("EDGAR_IDENTITY", "Financial Research Agent contact@example.com"))

print(f"Loading embedding model {EMBED_MODEL}...")
model = SentenceTransformer(EMBED_MODEL)
print("Model ready.")

# ── S&P 500 — ticker → CIK mapping ───────────────────────────────────────────
# CIKs sourced from SEC EDGAR. Add/remove companies to adjust scope.

SP500 = {
    "AAPL":  "0000320193",
    "MSFT":  "0000789019",
    "NVDA":  "0001045810",
    "GOOGL": "0001652044",
    "AMZN":  "0001018724",
    "META":  "0001326801",
    "TSLA":  "0001318605",
    "BRK-B": "0001067983",
    "JPM":   "0000019617",
    "V":     "0001403161",
    "UNH":   "0000731766",
    "XOM":   "0000034088",
    "MA":    "0001141391",
    "JNJ":   "0000200406",
    "PG":    "0000080424",
    "HD":    "0000354950",
    "COST":  "0000909832",
    "ABBV":  "0001551152",
    "BAC":   "0000070858",
    "KO":    "0000021344",
    "CVX":   "0000093410",
    "MRK":   "0000310158",
    "WMT":   "0000104169",
    "NFLX":  "0001065280",
    "CRM":   "0001108524",
    "PEP":   "0000077476",
    "AMD":   "0000002488",
    "TMO":   "0000097476",
    "ORCL":  "0001341439",
    "ADBE":  "0000796343",
    "CSCO":  "0000858877",
    "ACN":   "0001467373",
    "MCD":   "0000063908",
    "ABT":   "0000001800",
    "QCOM":  "0000804328",
    "DHR":   "0000313616",
    "WFC":   "0000072971",
    "NKE":   "0000320187",
    "TXN":   "0000097476",
    "PM":    "0001413329",
    "CAT":   "0000018230",
    "AMGN":  "0000820081",
    "GE":    "0000040554",
    "INTU":  "0000896878",
    "IBM":   "0000051143",
    "RTX":   "0000101829",
    "GS":    "0000886982",
    "SPGI":  "0000064040",
    "LOW":   "0000060667",
    "AMAT":  "0000006951",
    "DE":    "0000315189",
}

SECTIONS = ["management_discussion", "risk_factors", "business"]

SECTION_LABELS = {
    "management_discussion": "MD&A",
    "risk_factors":          "Risk Factors",
    "business":              "Business Overview",
}

# ── Chunking ──────────────────────────────────────────────────────────────────

enc = tiktoken.get_encoding("cl100k_base")

def chunk_text(text, chunk_tokens=CHUNK_TOKENS, overlap=OVERLAP_TOKENS):
    """Split text into overlapping token-based chunks."""
    tokens = enc.encode(text)
    chunks = []
    step   = chunk_tokens - overlap
    for i in range(0, len(tokens), step):
        chunk = tokens[i : i + chunk_tokens]
        chunks.append(enc.decode(chunk))
        if i + chunk_tokens >= len(tokens):
            break
    return chunks

# ── Embedding ─────────────────────────────────────────────────────────────────

def embed_batch(texts):
    """Embed a list of strings locally, returns list of float vectors."""
    # bge models need a query prefix for retrieval — for docs use no prefix
    embeddings = model.encode(
        texts,
        batch_size=BATCH_SIZE,
        normalize_embeddings=True,   # cosine similarity works correctly
        show_progress_bar=False,
    )
    return embeddings.tolist()

# ── DB helpers ────────────────────────────────────────────────────────────────

SCHEMA_SQL = """
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS filing_sections (
    id           BIGSERIAL PRIMARY KEY,
    cik          VARCHAR(12),
    company_name VARCHAR(200),
    ticker       VARCHAR(10),
    form_type    VARCHAR(10),
    filed_date   VARCHAR(8),
    fiscal_year  SMALLINT,
    section_name VARCHAR(50),
    chunk_index  INT,
    content      TEXT,
    token_count  INT,
    embedding    vector(768)
);

CREATE INDEX IF NOT EXISTS idx_fs_cik  ON filing_sections(cik);
CREATE INDEX IF NOT EXISTS idx_fs_fy   ON filing_sections(fiscal_year);
CREATE INDEX IF NOT EXISTS idx_fs_tick ON filing_sections(ticker);
CREATE INDEX IF NOT EXISTS idx_fs_emb  ON filing_sections
    USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);
"""

def get_conn():
    return psycopg2.connect(DATABASE_URL, connect_timeout=30)

def setup_schema(conn):
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL)
    conn.commit()
    print("Schema ready.\n")

def already_ingested(conn, cik, fiscal_year):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM filing_sections WHERE cik=%s AND fiscal_year=%s LIMIT 1",
            (cik, fiscal_year)
        )
        return cur.fetchone() is not None

def insert_chunks(conn, rows):
    """rows: list of (cik, company, ticker, form, filed, fy, section, idx, content, tokens, embedding)"""
    with conn.cursor() as cur:
        execute_values(cur, """
            INSERT INTO filing_sections
                (cik, company_name, ticker, form_type, filed_date, fiscal_year,
                 section_name, chunk_index, content, token_count, embedding)
            VALUES %s
        """, rows)
    conn.commit()

# ── Main extraction ───────────────────────────────────────────────────────────

def process_company(conn, ticker, cik):
    company = Company(cik)
    filings = company.get_filings(form="10-K")

    if not filings or len(filings) == 0:
        print(f"    no 10-K filings found")
        return

    for filing in filings[:10]:         # look back far enough to find 2025+ filings
        try:
            filed_date  = str(filing.filing_date)[:8].replace("-", "")
            fiscal_year = int(filed_date[:4])

            if fiscal_year < MIN_FISCAL_YEAR:
                print(f"    {fiscal_year} before {MIN_FISCAL_YEAR} — skipping")
                break                   # filings are newest-first; stop once past cutoff

            if already_ingested(conn, cik, fiscal_year):
                print(f"    {fiscal_year} already ingested — skipping")
                continue

            tenk = filing.obj()
            if tenk is None:
                print(f"    {fiscal_year} could not parse filing")
                continue

            all_chunks = []   # accumulate before embedding

            for section_key in SECTIONS:
                section_label = SECTION_LABELS[section_key]
                try:
                    text = getattr(tenk, section_key, None)
                    if not text or len(text.strip()) < 100:
                        continue
                    chunks = chunk_text(text)
                    for idx, chunk in enumerate(chunks):
                        all_chunks.append({
                            "section": section_label,
                            "idx":     idx,
                            "content": chunk,
                            "tokens":  len(enc.encode(chunk)),
                        })
                except Exception as e:
                    print(f"    {fiscal_year} {section_label} error: {e}")
                    continue

            if not all_chunks:
                print(f"    {fiscal_year} no text extracted")
                continue

            # Embed in batches
            texts      = [c["content"] for c in all_chunks]
            embeddings = []
            for i in range(0, len(texts), BATCH_SIZE):
                batch = texts[i : i + BATCH_SIZE]
                embeddings.extend(embed_batch(batch))

            # Build rows for DB insert
            rows = []
            for chunk, emb in zip(all_chunks, embeddings):
                rows.append((
                    cik, company.name, ticker, "10-K",
                    filed_date, fiscal_year,
                    chunk["section"], chunk["idx"],
                    chunk["content"], chunk["tokens"],
                    emb,
                ))

            insert_chunks(conn, rows)
            print(f"    {fiscal_year}  {len(rows):>4} chunks  "
                  f"({len(SECTIONS)} sections)")

        except Exception as e:
            print(f"    filing error: {e}")
            continue

def get_conn_with_retry(max_attempts=5, wait=30):
    """Retry DB connection — gives the Railway tunnel time to recover."""
    for attempt in range(1, max_attempts + 1):
        try:
            return get_conn()
        except Exception as e:
            if attempt == max_attempts:
                raise
            print(f"  DB connection failed (attempt {attempt}/{max_attempts}): {e}")
            print(f"  Waiting {wait}s for tunnel to recover...")
            time.sleep(wait)


def main():
    conn = get_conn_with_retry()
    setup_schema(conn)
    conn.close()

    total_companies = len(SP500)
    for i, (ticker, cik) in enumerate(SP500.items(), 1):
        print(f"[{i}/{total_companies}] {ticker} (CIK {cik})")
        try:
            conn = get_conn_with_retry()
            process_company(conn, ticker, cik)
            conn.close()
        except Exception as e:
            print(f"  ERROR: {e}")
            try:
                conn.close()
            except Exception:
                pass
        time.sleep(0.5)     # be polite to EDGAR

    # Final count
    conn = get_conn()
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*), COUNT(DISTINCT cik) FROM filing_sections")
        chunks, companies = cur.fetchone()
        print(f"\nDone — {chunks:,} chunks across {companies} companies")
    conn.close()

if __name__ == "__main__":
    main()
