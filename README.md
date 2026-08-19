# EDGAR Agentic RAG

A multi-source financial research agent built on SEC EDGAR data. Ask questions about S&P 500 company financials and get answers grounded in official filings.

## Architecture

```
User query
    │
    ▼
┌─────────────────────────────────────────────┐
│              LangGraph Agent                │
│                                             │
│  plan → route → retrieve → grade → ...     │
│                                             │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  │
│  │ SQL      │  │  Docs    │  │  Web     │  │
│  │ (EDGAR   │  │ (10-K    │  │ (Tavily) │  │
│  │  metrics)│  │  chunks) │  │          │  │
│  └──────────┘  └──────────┘  └──────────┘  │
└─────────────────────────────────────────────┘
         │               │
    PostgreSQL       pgvector
    (num/sub/tag)  (filing_sections)
         └───────────────┘
            Railway DB
```

**Three retrieval layers:**
- **SQL** — structured XBRL metrics from SEC EDGAR DERA bulk data (revenue, EPS, margins, cash flow)
- **Docs** — chunked 10-K sections (MD&A, Risk Factors, Business Overview) embedded with `BAAI/bge-base-en-v1.5`
- **Web** — real-time news and prices via Tavily

**Agent behaviours:**
- Multi-hop planning (decomposes complex questions into sub-steps)
- LLM-based routing (SQL vs docs vs web per sub-question)
- Relevance grading + query rewriting (up to 3 attempts per hop)
- Self-correction via groundedness verification

## Data Coverage

- **51 S&P 500 companies** with hardcoded CIK mappings
- **Fiscal years 2025–2026** from SEC EDGAR quarterly ZIPs
- ~993k structured financial rows (filtered to ~50 key XBRL tags)
- ~10,280 document chunks across 48 companies

## Stack

| Component | Technology |
|---|---|
| Agent framework | LangGraph 1.x |
| LLMs | Claude Sonnet 4.6 (planning/synthesis) + Haiku 4.5 (routing/grading) |
| Embeddings | `BAAI/bge-base-en-v1.5` — 768 dims, local, free |
| Vector store | PostgreSQL + pgvector |
| Structured data | PostgreSQL (SEC EDGAR DERA bulk data) |
| Web search | Tavily |
| Frontend | Streamlit |
| Hosting | Railway (PostgreSQL) |

## Setup

### 1. Database

Provision a PostgreSQL instance with the pgvector extension (Railway recommended).

### 2. Data Pipeline

```bash
cd pipeline
pip install -r requirements.txt

# Ingest EDGAR quarterly ZIPs (download from https://www.sec.gov/dera/data)
DATABASE_URL=your_url python ingest.py /path/to/edgar/zips

# Embed 10-K filings for S&P 500
DATABASE_URL=your_url EDGAR_IDENTITY="Your Name your@email.com" python embed.py
```

### 3. Agent

```bash
pip install -r agentic_rag/requirements.txt

cp .env.example .env
# Fill in ANTHROPIC_API_KEY, TAVILY_API_KEY, DATABASE_URL, EDGAR_IDENTITY
```

### 4. Run

```bash
# CLI
python -m agentic_rag.main "What was Nvidia's R&D spend in 2025?"

# Streamlit UI
python -m streamlit run streamlit_app.py
```

## Example Questions

- *What was Apple's gross margin in 2025?* → SQL
- *What risks does Nvidia highlight around AI competition?* → Docs
- *Compare Microsoft and Google revenue in 2025* → SQL (multi-hop)
- *What is Tesla's strategy on autonomous vehicles?* → Docs
- *Latest news on Amazon?* → Web

## Project Structure

```
edgar-agentic-rag/
├── streamlit_app.py          # Streamlit frontend
├── .env.example              # Environment variable template
├── pipeline/
│   ├── ingest.py             # SEC EDGAR SQL ingestion
│   ├── embed.py              # 10-K chunking + embedding
│   └── requirements.txt
└── agentic_rag/              # LangGraph agent package
    ├── config.py             # Models, DB config, loop limits
    ├── state.py              # AgentState schema
    ├── graph.py              # LangGraph assembly
    ├── nodes.py              # All graph nodes + prompts
    ├── retrievers.py         # SQL, vector, web backends
    ├── main.py               # CLI entry point
    └── requirements.txt
```
