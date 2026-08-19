"""Graph assembly.

    plan -> route -> retrieve_{docs|sql|web} -> grade
                        ^                        |
                        |  rewrite <-------------+ (not relevant, attempts left)
                        |
                     advance --(more steps)--> route
                        |
                        +--(plan done)--> synthesize -> verify -> END
                                                          |
                                            retry_hop <---+ (not grounded)
                                                |
                                                +--> route
"""

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from . import nodes
from .state import AgentState


def build_graph(checkpointer=None):
    g = StateGraph(AgentState)

    g.add_node("plan", nodes.plan)
    g.add_node("route", nodes.route)
    g.add_node("retrieve_docs", nodes.retrieve_docs)
    g.add_node("retrieve_sql", nodes.retrieve_sql)
    g.add_node("retrieve_web", nodes.retrieve_web)
    g.add_node("grade", nodes.grade)
    g.add_node("rewrite", nodes.rewrite)
    g.add_node("advance", nodes.advance)
    g.add_node("synthesize", nodes.synthesize)
    g.add_node("verify", nodes.verify)
    g.add_node("retry_hop", nodes.retry_hop)

    g.add_edge(START, "plan")
    g.add_edge("plan", "route")

    # Router fans out to one retrieval backend.
    g.add_conditional_edges(
        "route",
        nodes.pick_backend,
        {
            "retrieve_docs": "retrieve_docs",
            "retrieve_sql": "retrieve_sql",
            "retrieve_web": "retrieve_web",
        },
    )
    for n in ("retrieve_docs", "retrieve_sql", "retrieve_web"):
        g.add_edge(n, "grade")

    # Grade: keep, retry with a new query, or move on.
    g.add_conditional_edges(
        "grade",
        nodes.after_grade,
        {"advance": "advance", "rewrite": "rewrite"},
    )
    # Rewrite goes back through the router, so a failed source can be swapped out.
    g.add_edge("rewrite", "route")

    # Multi-hop loop.
    g.add_conditional_edges(
        "advance",
        nodes.more_steps,
        {"route": "route", "synthesize": "synthesize"},
    )

    # Self-correction loop.
    g.add_edge("synthesize", "verify")
    g.add_conditional_edges(
        "verify",
        nodes.after_verify,
        {"end": END, "retry": "retry_hop"},
    )
    g.add_edge("retry_hop", "route")

    return g.compile(checkpointer=checkpointer or InMemorySaver())


graph = build_graph()
