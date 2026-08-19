"""State schema for the agentic RAG graph."""

from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, Field

Source = Literal["docs", "sql", "web"]


class Evidence(TypedDict):
    """A single retrieved piece of evidence."""

    source: Source
    content: str
    citation: str


def merge_evidence(left: list[Evidence], right: list[Evidence]) -> list[Evidence]:
    """Reducer: append new evidence, de-duplicating on (citation, content)."""
    seen = {(e["citation"], e["content"]) for e in left}
    out = list(left)
    for e in right:
        key = (e["citation"], e["content"])
        if key not in seen:
            seen.add(key)
            out.append(e)
    return out


class AgentState(TypedDict, total=False):
    # Input
    question: str

    # Planner (multi-hop)
    plan: list[str]
    step: int

    # Current hop
    query: str              # active search query, may be rewritten
    route: Source
    tried_routes: list[Source]
    retrieved: list[Evidence]   # candidates for the current hop, pre-grading
    retrieve_attempts: int
    graded_ok: bool

    # Accumulated across hops
    evidence: Annotated[list[Evidence], merge_evidence]
    notes: list[str]        # per-hop findings, feeds later hops

    # Output
    answer: str
    grounded: bool
    problem: str            # verifier feedback, fed back into synthesis
    verify_attempts: int
    trace: Annotated[list[str], lambda a, b: a + b]


# --- Structured LLM outputs -------------------------------------------------


class Plan(BaseModel):
    """Decomposition of the question into ordered, self-contained sub-questions."""

    steps: list[str] = Field(
        description=(
            "Ordered sub-questions. Use one step for simple lookups. Use multiple "
            "steps only when a later step genuinely depends on an earlier answer."
        ),
        max_length=4,   # hard cap — prevents runaway LLM call chains
    )


class RouteDecision(BaseModel):
    source: Source = Field(
        description=(
            "'docs' for internal/private documents and policies, "
            "'sql' for aggregates, counts, metrics over structured records, "
            "'web' for public, current, or post-cutoff information."
        )
    )
    search_query: str = Field(description="Query optimised for the chosen source.")
    reason: str


class Grade(BaseModel):
    relevant: bool = Field(description="True only if the passages can answer the sub-question.")
    missing: str = Field(default="", description="What is still missing, if anything.")


class Verdict(BaseModel):
    grounded: bool = Field(description="True if every claim in the answer is supported by the evidence.")
    problem: str = Field(default="", description="The unsupported claim or gap, if any.")
