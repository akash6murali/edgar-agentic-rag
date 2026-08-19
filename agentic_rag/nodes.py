"""Graph nodes. Each takes state and returns a partial state update."""

from .config import MAX_RETRIEVE_ATTEMPTS, MAX_VERIFY_ATTEMPTS, fast_llm, strong_llm
from .retrievers import BACKENDS, database
from .state import AgentState, Evidence, Grade, Plan, RouteDecision, Verdict


def _format(evidence: list[Evidence]) -> str:
    if not evidence:
        return "(none)"
    return "\n\n".join(
        f"[{i + 1}] source={e['source']} citation={e['citation']}\n{e['content']}"
        for i, e in enumerate(evidence)
    )


# --- Planner ----------------------------------------------------------------

PLAN_PROMPT = """Decompose this question into the minimum number of ordered sub-questions.

Question: {question}

Rules:
- One step is correct for a single-company or single-metric lookup.
- For comparisons across multiple companies, create one step per company so each
  retrieval is focused (e.g. "What was Microsoft revenue in 2025?" then
  "What was Google revenue in 2025?" then "Compare the two figures.").
- Only add steps when a later one genuinely depends on an earlier answer.
- Never exceed 4 steps.
"""


def plan(state: AgentState) -> dict:
    result = strong_llm().with_structured_output(Plan).invoke(
        PLAN_PROMPT.format(question=state["question"])
    )
    steps = result.steps or [state["question"]]
    return {
        "plan": steps,
        "step": 0,
        "query": steps[0],
        "evidence": [],
        "notes": [],
        "retrieve_attempts": 0,
        "tried_routes": [],
        "verify_attempts": 0,
        "trace": [f"plan: {len(steps)} step(s) -> {steps}"],
    }


# --- Router -----------------------------------------------------------------

ROUTE_PROMPT = """Pick the single best source for this sub-question.

Sub-question: {query}

Available sources:
- sql: SEC EDGAR financial data for S&P 500 companies covering 2025 and 2026 filings.
  Contains structured metrics: revenue, net income, EPS, gross profit, R&D expense,
  operating income, assets, liabilities, cash flow, and more. Use this for any
  question about specific financial figures, comparisons, or aggregates across companies.
  Schema: {schema}

- docs: Full text of 10-K annual filings (MD&A, Risk Factors, Business Overview sections)
  for S&P 500 companies, fiscal years 2025-2026. Use this for narrative questions about
  strategy, risks, competition, management commentary, or qualitative performance discussion.

- web: Real-time news, current stock prices, analyst ratings, recent earnings calls,
  or events after the filing dates. Use this ONLY when sql and docs cannot answer —
  e.g. very recent news, sentiment, or non-S&P-500 companies.

Routing rules:
- Specific financial metrics (revenue, profit, EPS, margins) for S&P 500 in 2025/2026 → sql
- Strategy, risks, competition, qualitative discussion from 10-K filings → docs
- Breaking news, real-time prices, post-filing events, non-S&P companies → web

Already tried and failed for this sub-question: {tried}
Do not pick a source in that list.

Findings from earlier steps:
{notes}
"""


def route(state: AgentState) -> dict:
    try:
        schema = database().get_table_info()[:2000]
    except Exception:
        schema = "(no SQL database configured)"

    decision = fast_llm().with_structured_output(RouteDecision).invoke(
        ROUTE_PROMPT.format(
            query=state["query"],
            schema=schema,
            tried=state.get("tried_routes") or "none",
            notes="\n".join(state.get("notes", [])) or "(none)",
        )
    )
    return {
        "route": decision.source,
        "query": decision.search_query or state["query"],
        "trace": [f"route -> {decision.source}: {decision.reason}"],
    }


def pick_backend(state: AgentState) -> str:
    """Conditional edge: send to the retrieval node for the chosen source."""
    return f"retrieve_{state['route']}"


# --- Retrievers as nodes ----------------------------------------------------


def _retrieve(state: AgentState, source: str) -> dict:
    hits = BACKENDS[source](state["query"])
    tried = state.get("tried_routes", [])
    return {
        "retrieved": hits,
        "retrieve_attempts": state.get("retrieve_attempts", 0) + 1,
        "tried_routes": tried + [source] if source not in tried else tried,
        "trace": [f"retrieve[{source}] '{state['query']}' -> {len(hits)} hit(s)"],
    }


def retrieve_docs(state: AgentState) -> dict:
    return _retrieve(state, "docs")


def retrieve_sql(state: AgentState) -> dict:
    return _retrieve(state, "sql")


def retrieve_web(state: AgentState) -> dict:
    return _retrieve(state, "web")


# --- Grader -----------------------------------------------------------------

GRADE_PROMPT = """Judge whether these passages are sufficient to answer the sub-question.

Sub-question: {query}

Passages:
{passages}

Be strict: topical overlap is not sufficiency. If the passages do not contain the
specific fact asked for, they are not relevant.
"""


def grade(state: AgentState) -> dict:
    retrieved = state.get("retrieved", [])
    if not retrieved:
        return {"graded_ok": False, "trace": ["grade: no passages -> irrelevant"]}

    verdict = fast_llm().with_structured_output(Grade).invoke(
        GRADE_PROMPT.format(query=state["query"], passages=_format(retrieved))
    )
    if verdict.relevant:
        return {
            "graded_ok": True,
            "evidence": retrieved,
            "notes": state.get("notes", []) + [f"Step {state['step'] + 1}: {state['query']}"],
            "trace": ["grade: relevant"],
        }
    return {"graded_ok": False, "trace": [f"grade: not relevant ({verdict.missing})"]}


def after_grade(state: AgentState) -> str:
    """relevant -> advance; salvageable -> rewrite; exhausted -> give up on this hop."""
    if state.get("graded_ok"):
        return "advance"
    if state.get("retrieve_attempts", 0) >= MAX_RETRIEVE_ATTEMPTS:
        return "advance"          # move on with what we have; verifier will flag gaps
    return "rewrite"


# --- Rewriter ---------------------------------------------------------------

REWRITE_PROMPT = """This search query failed to retrieve useful results. Rewrite it.

Original sub-question: {query}
Source tried: {route}
Attempt: {attempt} of {max_attempts}

Change the strategy, not just the wording: use domain vocabulary and likely
document phrasing, drop over-specific qualifiers, or split a compound query.
Return only the new query.
"""


def rewrite(state: AgentState) -> dict:
    new_query = fast_llm().invoke(
        REWRITE_PROMPT.format(
            query=state["query"],
            route=state.get("route"),
            attempt=state.get("retrieve_attempts", 0),
            max_attempts=MAX_RETRIEVE_ATTEMPTS,
        )
    ).content.strip()
    return {"query": new_query, "retrieved": [], "trace": [f"rewrite -> '{new_query}'"]}


# --- Step advance (multi-hop) -----------------------------------------------


def advance(state: AgentState) -> dict:
    next_step = state.get("step", 0) + 1
    plan_steps = state.get("plan", [])
    if next_step >= len(plan_steps):
        return {"step": next_step, "trace": ["advance: plan complete"]}
    return {
        "step": next_step,
        "query": plan_steps[next_step],
        "retrieved": [],
        "retrieve_attempts": 0,
        "tried_routes": [],
        "trace": [f"advance: step {next_step + 1}/{len(plan_steps)}"],
    }


def more_steps(state: AgentState) -> str:
    return "route" if state.get("step", 0) < len(state.get("plan", [])) else "synthesize"


# --- Synthesizer ------------------------------------------------------------

SYNTH_PROMPT = """Answer the question using only the evidence below.

Question: {question}

Evidence:
{evidence}

Rules:
- Cite the bracketed number after each claim, e.g. [2].
- If the evidence does not support an answer, say exactly what is missing.
- Do not use outside knowledge.
{feedback}
"""


def synthesize(state: AgentState) -> dict:
    problem = state.get("problem", "")
    feedback = f"\nA previous attempt failed review: {problem}. Fix it." if problem else ""
    answer = strong_llm().invoke(
        SYNTH_PROMPT.format(
            question=state["question"],
            evidence=_format(state.get("evidence", [])),
            feedback=feedback,
        )
    ).content
    return {"answer": answer, "trace": ["synthesize"]}


# --- Verifier (self-correction) ---------------------------------------------

VERIFY_PROMPT = """Check this answer against its evidence for hallucination.

Question: {question}
Answer: {answer}

Evidence:
{evidence}

Mark grounded=false if any claim is not traceable to the evidence, or if a citation
points at a passage that does not support the claim.
"""


def verify(state: AgentState) -> dict:
    verdict = fast_llm().with_structured_output(Verdict).invoke(
        VERIFY_PROMPT.format(
            question=state["question"],
            answer=state.get("answer", ""),
            evidence=_format(state.get("evidence", [])),
        )
    )
    return {
        "grounded": verdict.grounded,
        "problem": verdict.problem,
        "verify_attempts": state.get("verify_attempts", 0) + 1,
        "trace": [f"verify: grounded={verdict.grounded} {verdict.problem}"],
    }


def after_verify(state: AgentState) -> str:
    if state.get("grounded") or state.get("verify_attempts", 0) >= MAX_VERIFY_ATTEMPTS:
        return "end"
    return "retry"


def retry_hop(state: AgentState) -> dict:
    """Not grounded: re-open the weakest sub-question for another retrieval pass."""
    plan_steps = state.get("plan", [])
    return {
        "step": max(0, len(plan_steps) - 1),
        "query": plan_steps[-1] if plan_steps else state["question"],
        "retrieved": [],
        "retrieve_attempts": 0,
        "tried_routes": [],
        "trace": ["retry: re-opening final sub-question after failed verification"],
    }
