"""Configuration and model factories."""

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

# Models: a strong one for planning/synthesis, a cheap one for the hot loop
# (routing, grading, rewriting) which runs many times per question.
STRONG_MODEL = os.getenv("STRONG_MODEL", "claude-sonnet-4-6")
FAST_MODEL   = os.getenv("FAST_MODEL",   "claude-haiku-4-5-20251001")
EMBED_MODEL  = os.getenv("EMBED_MODEL",  "BAAI/bge-base-en-v1.5")  # 768-dim, free, local

# Single PostgreSQL URL — used for both SQL queries and PGVector retrieval
DATABASE_URL = os.getenv("DATABASE_URL", "")

# Loop limits. Without these an agentic graph will happily burn your budget.
MAX_RETRIEVE_ATTEMPTS = int(os.getenv("MAX_RETRIEVE_ATTEMPTS", 3))
MAX_VERIFY_ATTEMPTS   = int(os.getenv("MAX_VERIFY_ATTEMPTS",   2))
TOP_K                 = int(os.getenv("TOP_K", 6))


@lru_cache
def strong_llm():
    from langchain_anthropic import ChatAnthropic

    return ChatAnthropic(model=STRONG_MODEL, temperature=0, max_tokens=2048)


@lru_cache
def fast_llm():
    from langchain_anthropic import ChatAnthropic

    return ChatAnthropic(model=FAST_MODEL, temperature=0, max_tokens=1024)


@lru_cache
def embed_model():
    """Local sentence-transformers model — same one used during ingestion."""
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(EMBED_MODEL)
