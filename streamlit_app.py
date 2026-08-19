"""Streamlit UI — Financial Research Agent."""

import uuid
import streamlit as st

st.set_page_config(
    page_title="Financial Research Agent",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Custom CSS ────────────────────────────────────────────────────────────────

st.markdown("""
<style>
/* ── Font & base ── */
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');

html, body, [class*="css"] { font-family: 'Inter', sans-serif; }

/* ── Hero header ── */
.hero {
    background: linear-gradient(135deg, #0f0c29, #302b63, #24243e);
    border-radius: 16px;
    padding: 40px 48px;
    margin-bottom: 28px;
    border: 1px solid rgba(255,255,255,0.08);
}
.hero h1 {
    font-size: 2.2rem;
    font-weight: 700;
    color: #ffffff;
    margin: 0 0 8px 0;
    letter-spacing: -0.5px;
}
.hero p {
    color: rgba(255,255,255,0.55);
    font-size: 1rem;
    margin: 0;
    font-weight: 400;
}
.hero-badge {
    display: inline-block;
    background: rgba(99,102,241,0.25);
    color: #a5b4fc;
    border: 1px solid rgba(99,102,241,0.4);
    border-radius: 20px;
    padding: 3px 12px;
    font-size: 0.72rem;
    font-weight: 500;
    margin-right: 8px;
    margin-bottom: 16px;
    letter-spacing: 0.3px;
}

/* ── Answer card ── */
.answer-card {
    background: linear-gradient(145deg, #1a1a2e, #16213e);
    border: 1px solid rgba(99,102,241,0.3);
    border-radius: 14px;
    padding: 28px 32px;
    margin: 20px 0;
    line-height: 1.75;
    color: #e2e8f0;
    font-size: 0.97rem;
}

/* ── Trace line ── */
.trace-line {
    padding: 7px 14px;
    border-radius: 8px;
    margin: 4px 0;
    font-size: 0.82rem;
    font-family: 'Inter', monospace;
    color: #94a3b8;
    background: rgba(255,255,255,0.03);
    border-left: 3px solid rgba(99,102,241,0.4);
    transition: all 0.2s;
}

/* ── Source badges ── */
.badge-sql  { background:#1e3a5f; color:#60a5fa; border:1px solid #2563eb33;
              border-radius:6px; padding:2px 9px; font-size:0.75rem; font-weight:600; }
.badge-docs { background:#1e3a2f; color:#34d399; border:1px solid #05966933;
              border-radius:6px; padding:2px 9px; font-size:0.75rem; font-weight:600; }
.badge-web  { background:#3a1e3a; color:#c084fc; border:1px solid #7c3aed33;
              border-radius:6px; padding:2px 9px; font-size:0.75rem; font-weight:600; }

/* ── Source card ── */
.source-card {
    background: rgba(255,255,255,0.03);
    border: 1px solid rgba(255,255,255,0.07);
    border-radius: 10px;
    padding: 14px 18px;
    margin-bottom: 10px;
}
.source-card .citation { color:#94a3b8; font-size:0.78rem; margin-bottom:6px; }
.source-card .snippet  { color:#cbd5e1; font-size:0.85rem; line-height:1.6; }

/* ── Stat cards ── */
.stat-row { display:flex; gap:14px; margin:18px 0; }
.stat-card {
    flex:1;
    background: rgba(255,255,255,0.04);
    border: 1px solid rgba(255,255,255,0.08);
    border-radius: 12px;
    padding: 16px 20px;
    text-align: center;
}
.stat-card .stat-val { font-size:1.5rem; font-weight:700; color:#e2e8f0; }
.stat-card .stat-lbl { font-size:0.75rem; color:#64748b; margin-top:2px; font-weight:500; }

/* ── Sidebar ── */
section[data-testid="stSidebar"] {
    background: #0d0d1a;
    border-right: 1px solid rgba(255,255,255,0.06);
}
.sidebar-section {
    background: rgba(255,255,255,0.04);
    border-radius: 10px;
    padding: 14px 16px;
    margin-bottom: 12px;
    border: 1px solid rgba(255,255,255,0.06);
}
.sidebar-section h4 { color:#a5b4fc; font-size:0.8rem; font-weight:600;
                      text-transform:uppercase; letter-spacing:0.8px; margin:0 0 10px 0; }
.sidebar-section p, .sidebar-section li {
    color:#94a3b8; font-size:0.85rem; line-height:1.6; margin:0;
}
.example-pill {
    display:block;
    background: rgba(99,102,241,0.1);
    border: 1px solid rgba(99,102,241,0.2);
    border-radius: 8px;
    padding: 8px 12px;
    color: #c7d2fe;
    font-size: 0.82rem;
    margin-bottom: 7px;
    cursor: pointer;
    line-height: 1.4;
}

/* ── Input ── */
.stTextInput > div > div > input {
    background: rgba(255,255,255,0.05) !important;
    border: 1px solid rgba(99,102,241,0.35) !important;
    border-radius: 10px !important;
    color: #e2e8f0 !important;
    font-size: 1rem !important;
    padding: 14px 18px !important;
}
.stTextInput > div > div > input:focus {
    border-color: rgba(99,102,241,0.7) !important;
    box-shadow: 0 0 0 3px rgba(99,102,241,0.15) !important;
}
.stButton > button {
    background: linear-gradient(135deg, #6366f1, #8b5cf6) !important;
    color: white !important;
    border: none !important;
    border-radius: 10px !important;
    padding: 10px 28px !important;
    font-weight: 600 !important;
    font-size: 0.95rem !important;
    transition: opacity 0.2s !important;
}
.stButton > button:hover { opacity: 0.88 !important; }

/* ── Expander ── */
.streamlit-expanderHeader {
    background: rgba(255,255,255,0.03) !important;
    border-radius: 8px !important;
    font-size: 0.85rem !important;
    color: #94a3b8 !important;
}
div[data-testid="stExpander"] {
    border: 1px solid rgba(255,255,255,0.07) !important;
    border-radius: 10px !important;
}
</style>
""", unsafe_allow_html=True)


# ── Cache graph ───────────────────────────────────────────────────────────────

@st.cache_resource(show_spinner="Initialising models…")
def load_graph():
    from agentic_rag.graph import graph
    return graph


# ── Sidebar ───────────────────────────────────────────────────────────────────

with st.sidebar:
    st.markdown("""
    <div style='padding:10px 0 18px 0'>
        <div style='font-size:1.3rem;font-weight:700;color:#e2e8f0;margin-bottom:4px'>
            📈 FinResearch AI
        </div>
        <div style='font-size:0.8rem;color:#64748b'>Agentic RAG · SEC EDGAR</div>
    </div>
    """, unsafe_allow_html=True)

    st.markdown("""
    <div class='sidebar-section'>
        <h4>Data Coverage</h4>
        <p>51 S&P 500 companies<br>
        Fiscal years 2025 – 2026<br>
        Source: SEC EDGAR DERA</p>
    </div>
    """, unsafe_allow_html=True)

    st.markdown("""
    <div class='sidebar-section'>
        <h4>Retrieval Layers</h4>
        <p>
        <span class='badge-sql'>SQL</span> &nbsp;Metrics, EPS, margins, cash flow<br><br>
        <span class='badge-docs'>DOCS</span> &nbsp;10-K MD&amp;A, Risks, Strategy<br><br>
        <span class='badge-web'>WEB</span> &nbsp;Real-time news &amp; prices
        </p>
    </div>
    """, unsafe_allow_html=True)

    st.markdown("""
    <div class='sidebar-section'>
        <h4>Try Asking</h4>
        <span class='example-pill'>What was Nvidia's R&D spend in 2025?</span>
        <span class='example-pill'>What risks does Apple highlight in its 10-K?</span>
        <span class='example-pill'>Compare Microsoft and Google revenue in 2025</span>
        <span class='example-pill'>What is Tesla's take on AI advancement?</span>
    </div>
    """, unsafe_allow_html=True)

    st.markdown("""
    <div style='margin-top:20px;padding:0 4px'>
        <div style='font-size:0.72rem;color:#334155;line-height:1.8'>
        LangGraph &nbsp;·&nbsp; BAAI/bge-base-en-v1.5<br>
        PostgreSQL + pgvector on Railway<br>
        Claude Haiku + Sonnet
        </div>
    </div>
    """, unsafe_allow_html=True)


# ── Hero ──────────────────────────────────────────────────────────────────────

st.markdown("""
<div class='hero'>
    <div>
        <span class='hero-badge'>S&P 500</span>
        <span class='hero-badge'>SEC EDGAR</span>
        <span class='hero-badge'>Agentic RAG</span>
        <span class='hero-badge'>2025 – 2026</span>
    </div>
    <h1>Financial Research Agent</h1>
    <p>Ask anything about S&P 500 financials — metrics, strategy, risks, and real-time news.<br>
    The agent routes your query across structured SQL, 10-K filings, and live web search.</p>
</div>
""", unsafe_allow_html=True)


# ── Input ─────────────────────────────────────────────────────────────────────

col_input, col_btn = st.columns([5, 1])
with col_input:
    question = st.text_input(
        label="q",
        placeholder="e.g. What was Apple's gross margin in 2025?",
        label_visibility="collapsed",
    )
with col_btn:
    run = st.button("Research →", type="primary", disabled=not question, use_container_width=True)


# ── Run ───────────────────────────────────────────────────────────────────────

SOURCE_ICONS = {"sql": "🗄", "docs": "📄", "web": "🌐"}
NODE_ICONS   = {
    "plan": "🗺", "route": "🔀", "retrieve_docs": "📄",
    "retrieve_sql": "🗄", "retrieve_web": "🌐", "grade": "✅",
    "rewrite": "✏️", "advance": "➡️", "synthesize": "💬",
    "verify": "🔍", "retry_hop": "🔄",
}

if run and question:
    graph = load_graph()
    config = {"configurable": {"thread_id": str(uuid.uuid4())}, "recursion_limit": 75}

    trace_expander = st.expander("🔍 Agent reasoning trace", expanded=True)
    trace_slot     = trace_expander.empty()
    trace_html_lines: list[str] = []
    final: dict = {}

    for chunk in graph.stream({"question": question}, config, stream_mode="updates"):
        for node, update in chunk.items():
            for line in update.get("trace", []):
                icon = NODE_ICONS.get(node, "•")
                trace_html_lines.append(
                    f"<div class='trace-line'>{icon} <strong>{node}</strong> &mdash; {line}</div>"
                )
                trace_slot.markdown(
                    "<div>" + "".join(trace_html_lines) + "</div>",
                    unsafe_allow_html=True,
                )
            final.update(update)

    answer   = final.get("answer", "*(no answer returned)*")
    grounded = final.get("grounded", False)
    evidence = final.get("evidence", [])
    plan     = final.get("plan", [])

    # ── Stats row ────────────────────────────────────────────────────────────
    grounded_val = "✓ Grounded" if grounded else "⚠ Unverified"
    grounded_col = "#34d399" if grounded else "#f59e0b"
    st.markdown(f"""
    <div class='stat-row'>
        <div class='stat-card'>
            <div class='stat-val' style='color:{grounded_col}'>{grounded_val}</div>
            <div class='stat-lbl'>Verification</div>
        </div>
        <div class='stat-card'>
            <div class='stat-val'>{len(evidence)}</div>
            <div class='stat-lbl'>Evidence passages</div>
        </div>
        <div class='stat-card'>
            <div class='stat-val'>{len(plan)}</div>
            <div class='stat-lbl'>Reasoning steps</div>
        </div>
        <div class='stat-card'>
            <div class='stat-val'>{len({e["source"] for e in evidence})}</div>
            <div class='stat-lbl'>Sources used</div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    # ── Answer ────────────────────────────────────────────────────────────────
    st.markdown(f"<div class='answer-card'>{answer}</div>", unsafe_allow_html=True)

    # ── Sources ───────────────────────────────────────────────────────────────
    if evidence:
        with st.expander(f"📎 {len(evidence)} source passages", expanded=False):
            for i, e in enumerate(evidence, 1):
                src   = e["source"]
                badge = f"<span class='badge-{src}'>{src.upper()}</span>"
                snip  = e["content"][:350] + ("…" if len(e["content"]) > 350 else "")
                st.markdown(f"""
                <div class='source-card'>
                    <div class='citation'>[{i}] {badge} &nbsp; <code>{e['citation']}</code></div>
                    <div class='snippet'>{snip}</div>
                </div>
                """, unsafe_allow_html=True)
