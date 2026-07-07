import streamlit as st
import json
import re
import networkx as nx
import plotly.graph_objects as go
import requests

# ── Page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="APIBrain — Microservices Intelligence Hub",
    page_icon="🧠",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ── Dark theme CSS + syntax highlighting ──────────────────────────────────────
st.markdown("""
<style>
  /* Global dark background */
  html, body, [data-testid="stAppViewContainer"], [data-testid="stApp"] {
      background-color: #0d1117 !important;
      color: #c9d1d9 !important;
  }
  [data-testid="stSidebar"] { background-color: #161b22 !important; }
  [data-testid="stHeader"]  { background-color: #0d1117 !important; }

  /* Tabs */
  .stTabs [data-baseweb="tab-list"] {
      background-color: #161b22;
      border-radius: 8px;
      padding: 4px;
      gap: 4px;
  }
  .stTabs [data-baseweb="tab"] {
      background-color: #21262d;
      color: #8b949e;
      border-radius: 6px;
      padding: 8px 18px;
      font-weight: 600;
      border: none;
  }
  .stTabs [aria-selected="true"] {
      background-color: #1f6feb !important;
      color: #ffffff !important;
  }

  /* Cards */
  .card {
      background-color: #161b22;
      border: 1px solid #30363d;
      border-radius: 10px;
      padding: 20px;
      margin-bottom: 16px;
  }

  /* Code / YAML / JSON blocks */
  .highlight-box {
      background-color: #0d1117;
      border: 1px solid #30363d;
      border-radius: 8px;
      padding: 16px;
      font-family: 'JetBrains Mono', 'Fira Code', monospace;
      font-size: 13px;
      white-space: pre-wrap;
      overflow-x: auto;
      color: #e6edf3;
  }
  .kw   { color: #ff7b72; font-weight: bold; }
  .str  { color: #a5d6ff; }
  .num  { color: #79c0ff; }
  .cmt  { color: #8b949e; font-style: italic; }
  .key  { color: #7ee787; }

  /* Buttons */
  .stButton > button {
      background-color: #1f6feb;
      color: #ffffff;
      border: none;
      border-radius: 6px;
      font-weight: 600;
      padding: 10px 24px;
      transition: background-color .2s;
  }
  .stButton > button:hover { background-color: #388bfd; }

  /* Text areas / inputs */
  textarea, .stTextArea textarea {
      background-color: #0d1117 !important;
      color: #c9d1d9 !important;
      border: 1px solid #30363d !important;
      border-radius: 6px !important;
      font-family: 'JetBrains Mono', monospace !important;
      font-size: 13px !important;
  }

  /* Info / warning banners */
  .info-banner {
      background-color: #0c2d6b;
      border-left: 4px solid #1f6feb;
      border-radius: 4px;
      padding: 12px 16px;
      margin-bottom: 12px;
      color: #cae8ff;
  }
  .warn-banner {
      background-color: #2d1a00;
      border-left: 4px solid #e3b341;
      border-radius: 4px;
      padding: 12px 16px;
      margin-bottom: 12px;
      color: #f0c674;
  }
  .success-banner {
      background-color: #0d2a0d;
      border-left: 4px solid #3fb950;
      border-radius: 4px;
      padding: 12px 16px;
      margin-bottom: 12px;
      color: #7ee787;
  }

  /* Section headings */
  h1 { color: #e6edf3 !important; }
  h2, h3, h4 { color: #c9d1d9 !important; }

  /* Metric labels */
  [data-testid="stMetricLabel"] { color: #8b949e !important; }
  [data-testid="stMetricValue"] { color: #e6edf3 !important; }
</style>
""", unsafe_allow_html=True)


# ── Ollama helper ──────────────────────────────────────────────────────────────
OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL       = "codellama"

def query_ollama(prompt: str, system: str = "") -> str:
    """Send a prompt to the local Ollama instance and stream the full response."""
    full_prompt = f"{system}\n\n{prompt}" if system else prompt
    payload = {
        "model": MODEL,
        "prompt": full_prompt,
        "stream": False,
    }
    try:
        resp = requests.post(OLLAMA_URL, json=payload, timeout=180)
        resp.raise_for_status()
        return resp.json().get("response", "⚠️ Empty response from Ollama.")
    except requests.exceptions.ConnectionError:
        return (
            "⚠️ **Cannot reach Ollama.**\n\n"
            "Make sure Ollama is running locally: `ollama serve`\n"
            f"and that **{MODEL}** is pulled: `ollama pull {MODEL}`"
        )
    except Exception as exc:
        return f"⚠️ Error: {exc}"


# ── Syntax highlighter (YAML / JSON) ──────────────────────────────────────────
def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def highlight_yaml(text: str) -> str:
    lines, out = text.split("\n"), []
    for line in lines:
        esc = _esc(line)
        # comment
        if re.match(r"^\s*#", line):
            out.append(f'<span class="cmt">{esc}</span>'); continue
        # key: value
        m = re.match(r"^(\s*)([\w\-/$]+)(:)(.*)", esc)
        if m:
            indent, key, colon, rest = m.groups()
            # highlight string values and numbers in rest
            rest = re.sub(r"(&quot;.*?&quot;|'[^']*')", r'<span class="str">\1</span>', rest)
            rest = re.sub(r"\b(\d+)\b", r'<span class="num">\1</span>', rest)
            out.append(f'{indent}<span class="key">{key}</span><span class="kw">{colon}</span>{rest}')
            continue
        # list item
        if re.match(r"^\s*-\s", esc):
            out.append(f'<span class="kw">{esc}</span>'); continue
        out.append(esc)
    return '<div class="highlight-box">' + "<br>".join(out) + "</div>"

def highlight_json(text: str) -> str:
    try:
        parsed = json.loads(text)
        pretty = json.dumps(parsed, indent=2)
    except Exception:
        pretty = text
    esc = _esc(pretty)
    esc = re.sub(r'(&quot;[^&]*&quot;)\s*:', r'<span class="key">\1</span>:', esc)
    esc = re.sub(r':\s*(&quot;[^&]*&quot;)', r': <span class="str">\1</span>', esc)
    esc = re.sub(r":\s*(\b\d+\.?\d*\b)", r': <span class="num">\1</span>', esc)
    esc = esc.replace("&quot;", '"')
    return '<div class="highlight-box">' + esc.replace("\n", "<br>") + "</div>"


# ── Shared spinner wrapper ─────────────────────────────────────────────────────
def run_with_spinner(label: str, prompt: str, system: str = "") -> str:
    with st.spinner(label):
        return query_ollama(prompt, system)


# ═══════════════════════════════════════════════════════════════════════════════
#  HEADER
# ═══════════════════════════════════════════════════════════════════════════════
st.markdown("""
<div style="text-align:center; padding: 24px 0 8px 0;">
  <span style="font-size:2.8rem; font-weight:800; color:#e6edf3; letter-spacing:-1px;">
    🧠 APIBrain
  </span><br>
  <span style="font-size:1.1rem; color:#8b949e; font-weight:400;">
    Microservices Intelligence Hub &nbsp;·&nbsp; Powered by Ollama / CodeLlama
  </span>
</div>
""", unsafe_allow_html=True)
st.divider()


# ═══════════════════════════════════════════════════════════════════════════════
#  TABS
# ═══════════════════════════════════════════════════════════════════════════════
tabs = st.tabs([
    "📄 Doc Generator",
    "⚠️ Breaking Change Detector",
    "⏱️ Rate Limit Advisor",
    "🔗 Dependency Mapper",
    "💥 Failure Risk Analyzer",
])


# ───────────────────────────────────────────────────────────────────────────────
# TAB 1 — OPENAPI DOC GENERATOR
# ───────────────────────────────────────────────────────────────────────────────
with tabs[0]:
    st.markdown("### 📄 OpenAPI 3.0 Doc Generator")
    st.markdown(
        '<div class="info-banner">Paste your Python (FastAPI / Flask) or JavaScript '
        '(Express / Fastify) endpoint code and get a complete OpenAPI 3.0 YAML spec '
        'with schemas, examples, and error responses.</div>',
        unsafe_allow_html=True,
    )

    col1, col2 = st.columns([1, 1], gap="large")

    with col1:
        st.markdown("#### 📥 Input — Endpoint Code")
        lang = st.selectbox("Language", ["Python", "JavaScript"], key="doc_lang")
        code_input = st.text_area(
            "Paste your endpoint code here",
            height=320,
            placeholder=(
                "# Python example\n"
                "@app.post('/users')\n"
                "def create_user(name: str, email: str, role: str = 'viewer'):\n"
                "    ..."
            ),
            key="doc_code",
        )
        options = st.multiselect(
            "Include extras",
            ["Authentication / Security schemes", "Pagination parameters",
             "Webhook examples", "Deprecation notices"],
            default=["Authentication / Security schemes"],
            key="doc_extras",
        )
        generate_btn = st.button("⚡ Generate OpenAPI YAML", key="doc_gen")

    with col2:
        st.markdown("#### 📤 Generated OpenAPI 3.0 YAML")
        if generate_btn:
            if not code_input.strip():
                st.warning("Please paste some endpoint code first.")
            else:
                extras_str = ", ".join(options) if options else "none"
                system = (
                    "You are an expert API architect. Always respond with valid, "
                    "complete OpenAPI 3.0 YAML only. No prose outside the YAML block."
                )
                prompt = (
                    f"Generate a complete OpenAPI 3.0 YAML specification for the following "
                    f"{lang} endpoint code.\n"
                    f"Include: full schemas, request/response examples, all relevant HTTP "
                    f"error responses (400, 401, 403, 404, 422, 500), and these extras: {extras_str}.\n\n"
                    f"Code:\n```{lang.lower()}\n{code_input}\n```\n\n"
                    f"Output only the YAML, starting with 'openapi: 3.0.3'."
                )
                result = run_with_spinner("🔄 Generating OpenAPI spec…", prompt, system)
                st.session_state["doc_result"] = result

        if "doc_result" in st.session_state:
            raw = st.session_state["doc_result"]
            # Extract YAML block if model wrapped it in fences
            yaml_match = re.search(r"```(?:yaml|yml)?\n([\s\S]+?)```", raw)
            clean = yaml_match.group(1) if yaml_match else raw
            st.markdown(highlight_yaml(clean), unsafe_allow_html=True)
            st.download_button(
                "💾 Download YAML", clean,
                file_name="openapi_spec.yaml", mime="text/yaml",
            )


# ───────────────────────────────────────────────────────────────────────────────
# TAB 2 — BREAKING CHANGE DETECTOR
# ───────────────────────────────────────────────────────────────────────────────
with tabs[1]:
    st.markdown("### ⚠️ Breaking Change Detector")
    st.markdown(
        '<div class="warn-banner">Paste your old and new API specs (OpenAPI YAML/JSON or '
        'plain route descriptions). AI will flag every breaking change, explain the client '
        'impact, and suggest migration steps.</div>',
        unsafe_allow_html=True,
    )

    col1, col2 = st.columns([1, 1], gap="large")

    with col1:
        old_spec = st.text_area(
            "📋 Old API Spec (v1)",
            height=280,
            placeholder="Paste old OpenAPI YAML or describe endpoints…",
            key="bc_old",
        )
        new_spec = st.text_area(
            "📋 New API Spec (v2)",
            height=280,
            placeholder="Paste new OpenAPI YAML or describe endpoints…",
            key="bc_new",
        )
        severity = st.select_slider(
            "Minimum severity to flag",
            options=["Low", "Medium", "High", "Critical"],
            value="Low",
            key="bc_severity",
        )
        bc_btn = st.button("🔍 Detect Breaking Changes", key="bc_run")

    with col2:
        st.markdown("#### 📊 Analysis Report")
        if bc_btn:
            if not old_spec.strip() or not new_spec.strip():
                st.warning("Provide both old and new specs.")
            else:
                system = (
                    "You are a senior API compatibility analyst. Be precise, technical, "
                    "and structured. Categorise each change as BREAKING or NON-BREAKING, "
                    "assign a severity (Low / Medium / High / Critical), and list client impact."
                )
                prompt = (
                    f"Compare these two API specifications and identify all breaking changes.\n"
                    f"Report only changes with severity >= {severity}.\n\n"
                    f"For each breaking change provide:\n"
                    f"  - Change type (removed field, type change, renamed endpoint, etc.)\n"
                    f"  - Severity: Low / Medium / High / Critical\n"
                    f"  - Affected endpoint / field\n"
                    f"  - Client impact\n"
                    f"  - Suggested migration step\n\n"
                    f"--- OLD SPEC ---\n{old_spec}\n\n"
                    f"--- NEW SPEC ---\n{new_spec}\n\n"
                    f"Format the output as a well-structured markdown report."
                )
                result = run_with_spinner("🔄 Analysing specs…", prompt, system)
                st.session_state["bc_result"] = result

        if "bc_result" in st.session_state:
            st.markdown(
                f'<div class="card">{st.session_state["bc_result"]}</div>',
                unsafe_allow_html=True,
            )
            st.download_button(
                "💾 Download Report",
                st.session_state["bc_result"],
                file_name="breaking_changes.md",
                mime="text/markdown",
            )


# ───────────────────────────────────────────────────────────────────────────────
# TAB 3 — RATE LIMIT ADVISOR
# ───────────────────────────────────────────────────────────────────────────────
with tabs[2]:
    st.markdown("### ⏱️ Rate Limit Advisor")
    st.markdown(
        '<div class="info-banner">Describe your traffic patterns and SLA requirements. '
        'AI will recommend concrete rate-limiting rules per tier with full justification '
        'and suggested implementation config.</div>',
        unsafe_allow_html=True,
    )

    col1, col2 = st.columns([1, 1], gap="large")

    with col1:
        st.markdown("#### 🚦 Traffic & SLA Inputs")
        traffic_desc = st.text_area(
            "Traffic pattern description",
            height=160,
            placeholder=(
                "Example: 10 000 RPM peak, 500 RPM average. "
                "50% read, 50% write. Spikes on market open (09:30 UTC)."
            ),
            key="rl_traffic",
        )
        sla_desc = st.text_area(
            "SLA requirements",
            height=120,
            placeholder=(
                "Example: p99 latency < 200 ms, 99.9% uptime, "
                "free tier / pro tier / enterprise tier."
            ),
            key="rl_sla",
        )
        c1, c2, c3 = st.columns(3)
        with c1:
            tiers = st.multiselect(
                "Tiers",
                ["Free", "Basic", "Pro", "Enterprise", "Internal"],
                default=["Free", "Pro", "Enterprise"],
                key="rl_tiers",
            )
        with c2:
            algo = st.selectbox(
                "Preferred algorithm",
                ["Token Bucket", "Leaky Bucket", "Fixed Window",
                 "Sliding Window", "Let AI decide"],
                index=4,
                key="rl_algo",
            )
        with c3:
            granularity = st.selectbox(
                "Limit granularity",
                ["Per IP", "Per API key", "Per user", "Per org", "Mixed"],
                key="rl_gran",
            )
        rl_btn = st.button("📐 Generate Rate Limit Rules", key="rl_run")

    with col2:
        st.markdown("#### 📋 Recommended Rules")
        if rl_btn:
            if not traffic_desc.strip():
                st.warning("Please describe your traffic pattern.")
            else:
                system = (
                    "You are a cloud infrastructure and API gateway expert. "
                    "Provide specific numeric recommendations (req/sec, burst sizes, "
                    "window durations) with clear engineering justification."
                )
                tiers_str = ", ".join(tiers) if tiers else "Free, Pro, Enterprise"
                prompt = (
                    f"Based on the following traffic and SLA information, recommend "
                    f"specific rate-limiting rules.\n\n"
                    f"Traffic pattern:\n{traffic_desc}\n\n"
                    f"SLA requirements:\n{sla_desc}\n\n"
                    f"Tiers to configure: {tiers_str}\n"
                    f"Preferred algorithm: {algo}\n"
                    f"Granularity: {granularity}\n\n"
                    f"For each tier provide:\n"
                    f"  - Requests per second (sustained)\n"
                    f"  - Burst limit and burst window\n"
                    f"  - Daily / monthly quota (if applicable)\n"
                    f"  - Penalty / backoff strategy\n"
                    f"  - Algorithm config snippet (pseudo-code or nginx/envoy config)\n"
                    f"  - Justification for each number\n\n"
                    f"Then provide a summary of trade-offs and monitoring recommendations."
                )
                result = run_with_spinner("🔄 Generating recommendations…", prompt, system)
                st.session_state["rl_result"] = result

        if "rl_result" in st.session_state:
            st.markdown(
                f'<div class="card">{st.session_state["rl_result"]}</div>',
                unsafe_allow_html=True,
            )
            st.download_button(
                "💾 Download Rules",
                st.session_state["rl_result"],
                file_name="rate_limit_rules.md",
                mime="text/markdown",
            )


# ───────────────────────────────────────────────────────────────────────────────
# TAB 4 — DEPENDENCY MAPPER
# ───────────────────────────────────────────────────────────────────────────────
with tabs[3]:
    st.markdown("### 🔗 Dependency Mapper")
    st.markdown(
        '<div class="info-banner">Enter your microservices and their dependencies. '
        'Get an interactive dependency graph, single points of failure, and circular '
        'dependency detection.</div>',
        unsafe_allow_html=True,
    )

    col1, col2 = st.columns([1, 2], gap="large")

    with col1:
        st.markdown("#### 🗂️ Service Definitions")
        dep_input = st.text_area(
            "Services & dependencies (one per line: ServiceA → ServiceB,ServiceC)",
            height=260,
            value=(
                "APIGateway → AuthService,UserService,ProductService\n"
                "AuthService → UserService,TokenStore\n"
                "UserService → Database,CacheService\n"
                "ProductService → Database,InventoryService,PricingService\n"
                "InventoryService → Database,NotificationService\n"
                "PricingService → ExternalPricingAPI\n"
                "NotificationService → EmailService,SMSService\n"
                "OrderService → UserService,ProductService,PaymentService\n"
                "PaymentService → ExternalPaymentGateway,AuditService\n"
                "AuditService → Database\n"
                "CacheService → Redis\n"
                "TokenStore → Redis"
            ),
            key="dm_input",
        )
        layout_opt = st.selectbox(
            "Graph layout",
            ["Spring (force-directed)", "Kamada-Kawai", "Shell", "Spectral"],
            key="dm_layout",
        )
        analyze_btn = st.button("🔍 Analyse & Render Graph", key="dm_run")

    with col2:
        st.markdown("#### 📊 Dependency Graph")

        def parse_dependencies(text: str):
            G = nx.DiGraph()
            for line in text.strip().split("\n"):
                line = line.strip()
                if not line:
                    continue
                sep = "→" if "→" in line else ("->" if "->" in line else ":")
                parts = line.split(sep, 1)
                if len(parts) != 2:
                    continue
                source = parts[0].strip()
                targets = [t.strip() for t in parts[1].split(",") if t.strip()]
                G.add_node(source)
                for t in targets:
                    G.add_edge(source, t)
            return G

        def find_spof(G: nx.DiGraph):
            undirected = G.to_undirected()
            spofs = []
            for node in undirected.nodes():
                temp = undirected.copy()
                temp.remove_node(node)
                if not nx.is_connected(temp) if len(temp.nodes) > 0 else False:
                    spofs.append(node)
            return spofs

        def find_cycles(G: nx.DiGraph):
            try:
                cycles = list(nx.simple_cycles(G))
                return cycles
            except Exception:
                return []

        def build_plotly_graph(G: nx.DiGraph, layout: str, spofs: list, cycles_flat: set):
            # Choose layout
            if layout.startswith("Kamada"):
                pos = nx.kamada_kawai_layout(G)
            elif layout.startswith("Shell"):
                pos = nx.shell_layout(G)
            elif layout.startswith("Spectral"):
                pos = nx.spectral_layout(G)
            else:
                pos = nx.spring_layout(G, seed=42, k=2.0)

            # Edges
            edge_x, edge_y = [], []
            for u, v in G.edges():
                x0, y0 = pos[u]
                x1, y1 = pos[v]
                edge_x += [x0, x1, None]
                edge_y += [y0, y1, None]

            edge_trace = go.Scatter(
                x=edge_x, y=edge_y,
                mode="lines",
                line=dict(width=1.5, color="#4d9de0"),
                hoverinfo="none",
                showlegend=False,
            )

            # Nodes
            node_x, node_y, node_text, node_color, node_size = [], [], [], [], []
            in_degrees = dict(G.in_degree())

            for node in G.nodes():
                x, y = pos[node]
                node_x.append(x)
                node_y.append(y)
                node_text.append(node)

                if node in spofs:
                    node_color.append("#f85149")   # red — SPOF
                    node_size.append(22)
                elif node in cycles_flat:
                    node_color.append("#e3b341")   # yellow — circular dep
                    node_size.append(20)
                elif in_degrees.get(node, 0) == 0:
                    node_color.append("#3fb950")   # green — entry point
                    node_size.append(18)
                else:
                    node_color.append("#388bfd")   # blue — normal
                    node_size.append(16)

            node_trace = go.Scatter(
                x=node_x, y=node_y,
                mode="markers+text",
                text=node_text,
                textposition="top center",
                textfont=dict(color="#e6edf3", size=11),
                hovertext=[
                    f"{n}<br>In: {G.in_degree(n)}  Out: {G.out_degree(n)}"
                    for n in G.nodes()
                ],
                hoverinfo="text",
                marker=dict(
                    size=node_size,
                    color=node_color,
                    line=dict(width=1.5, color="#0d1117"),
                ),
                showlegend=False,
            )

            # Legend traces
            legend_items = [
                go.Scatter(x=[None], y=[None], mode="markers",
                           marker=dict(size=12, color="#f85149"),
                           name="⚠️ Single Point of Failure"),
                go.Scatter(x=[None], y=[None], mode="markers",
                           marker=dict(size=12, color="#e3b341"),
                           name="🔄 Circular Dependency"),
                go.Scatter(x=[None], y=[None], mode="markers",
                           marker=dict(size=12, color="#3fb950"),
                           name="🟢 Entry Point"),
                go.Scatter(x=[None], y=[None], mode="markers",
                           marker=dict(size=12, color="#388bfd"),
                           name="🔵 Service Node"),
            ]

            fig = go.Figure(
                data=[edge_trace, node_trace] + legend_items,
                layout=go.Layout(
                    paper_bgcolor="#0d1117",
                    plot_bgcolor="#0d1117",
                    font=dict(color="#c9d1d9"),
                    showlegend=True,
                    legend=dict(
                        bgcolor="#161b22",
                        bordercolor="#30363d",
                        borderwidth=1,
                        font=dict(color="#c9d1d9"),
                        orientation="h",
                        yanchor="bottom", y=1.02,
                        xanchor="left", x=0,
                    ),
                    margin=dict(l=20, r=20, t=60, b=20),
                    xaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
                    yaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
                    height=520,
                )
            )
            return fig

        if analyze_btn:
            G = parse_dependencies(dep_input)
            if len(G.nodes()) == 0:
                st.warning("No valid service definitions parsed.")
            else:
                spofs  = find_spof(G)
                cycles = find_cycles(G)
                cycles_flat = {n for c in cycles for n in c}

                fig = build_plotly_graph(G, layout_opt, spofs, cycles_flat)
                st.plotly_chart(fig, use_container_width=True)
                st.session_state["dm_graph"] = G
                st.session_state["dm_spofs"]  = spofs
                st.session_state["dm_cycles"] = cycles

        if "dm_graph" in st.session_state:
            G      = st.session_state["dm_graph"]
            spofs  = st.session_state["dm_spofs"]
            cycles = st.session_state["dm_cycles"]

            c1, c2, c3 = st.columns(3)
            c1.metric("Total Services", len(G.nodes()))
            c2.metric("Total Edges",    len(G.edges()))
            c3.metric("SPOFs Found",    len(spofs))

            if spofs:
                st.markdown(
                    f'<div class="warn-banner">⚠️ <b>Single Points of Failure:</b> '
                    f'{", ".join(spofs)}</div>',
                    unsafe_allow_html=True,
                )
            if cycles:
                cycle_strs = [" → ".join(c + [c[0]]) for c in cycles]
                st.markdown(
                    f'<div class="warn-banner">🔄 <b>Circular Dependencies detected:</b><br>'
                    f'{"<br>".join(cycle_strs)}</div>',
                    unsafe_allow_html=True,
                )

            # AI analysis
            if st.button("🤖 Get AI Architectural Recommendations", key="dm_ai"):
                edge_list = "\n".join([f"  {u} → {v}" for u, v in G.edges()])
                spof_str  = ", ".join(spofs) if spofs else "none"
                cycle_str = "; ".join([" → ".join(c) for c in cycles]) if cycles else "none"
                prompt = (
                    f"Analyse this microservices dependency graph and provide architectural recommendations.\n\n"
                    f"Services and dependencies:\n{edge_list}\n\n"
                    f"Single points of failure: {spof_str}\n"
                    f"Circular dependencies: {cycle_str}\n\n"
                    f"Provide: risk assessment, refactoring suggestions to eliminate SPOFs, "
                    f"how to break circular dependencies, and resilience patterns to apply."
                )
                result = run_with_spinner("🔄 Generating AI analysis…", prompt)
                st.markdown(f'<div class="card">{result}</div>', unsafe_allow_html=True)


# ───────────────────────────────────────────────────────────────────────────────
# TAB 5 — FAILURE RISK ANALYZER
# ───────────────────────────────────────────────────────────────────────────────
with tabs[4]:
    st.markdown("### 💥 Failure Risk Analyzer")
    st.markdown(
        '<div class="info-banner">Describe a service outage or failure scenario. AI will '
        'trace cascade failure paths, quantify blast radius, and recommend circuit breaker '
        'placements and remediation strategies.</div>',
        unsafe_allow_html=True,
    )

    col1, col2 = st.columns([1, 1], gap="large")

    with col1:
        st.markdown("#### 🔥 Scenario Input")
        scenario = st.text_area(
            "Describe the outage scenario",
            height=180,
            placeholder=(
                "Example: The PaymentService database becomes unresponsive. "
                "There are 5 upstream services calling PaymentService synchronously. "
                "Current timeout is set to 30s with no circuit breakers."
            ),
            key="fr_scenario",
        )
        arch_context = st.text_area(
            "Architecture context (optional)",
            height=140,
            placeholder=(
                "Example: Kubernetes cluster, 3 replicas per service, "
                "Istio service mesh, Redis cache with 5-min TTL, "
                "synchronous REST calls between all services."
            ),
            key="fr_arch",
        )

        c1, c2 = st.columns(2)
        with c1:
            traffic_level = st.selectbox(
                "Traffic level at incident",
                ["Low (off-peak)", "Medium (normal)", "High (peak)", "Extreme (10× peak)"],
                index=2,
                key="fr_traffic",
            )
        with c2:
            recovery_goal = st.selectbox(
                "Recovery objective",
                ["Best-effort", "RTO < 5 min", "RTO < 15 min", "RTO < 1 hr"],
                index=1,
                key="fr_rto",
            )
        fr_btn = st.button("💥 Analyse Failure Cascade", key="fr_run")

    with col2:
        st.markdown("#### 📊 Cascade Analysis & Recommendations")
        if fr_btn:
            if not scenario.strip():
                st.warning("Please describe the failure scenario.")
            else:
                system = (
                    "You are a principal site reliability engineer with deep expertise in "
                    "distributed systems failure modes. Be specific, use engineering terminology, "
                    "and provide actionable circuit breaker and fallback configurations."
                )
                prompt = (
                    f"Perform a detailed cascade failure analysis for the following scenario.\n\n"
                    f"Scenario:\n{scenario}\n\n"
                    f"Architecture context:\n{arch_context or 'Not provided'}\n"
                    f"Traffic level: {traffic_level}\n"
                    f"Recovery objective: {recovery_goal}\n\n"
                    f"Provide:\n"
                    f"1. **Failure propagation timeline** — step-by-step how the failure cascades "
                    f"   (include estimated times)\n"
                    f"2. **Blast radius** — which services/users/operations are affected and "
                    f"   estimated % degradation\n"
                    f"3. **Root cause chain** — the dependency chain that amplified the failure\n"
                    f"4. **Circuit breaker placements** — exactly where to add them, with "
                    f"   thresholds (error rate %, latency ms, half-open probe interval)\n"
                    f"5. **Fallback strategies** — caching, graceful degradation, static responses\n"
                    f"6. **Immediate remediation steps** — ordered runbook for on-call engineers\n"
                    f"7. **Long-term architectural improvements** to prevent recurrence\n\n"
                    f"Format as a structured markdown report with clear section headers."
                )
                result = run_with_spinner("🔄 Analysing failure cascade…", prompt, system)
                st.session_state["fr_result"] = result

        if "fr_result" in st.session_state:
            st.markdown(
                f'<div class="card">{st.session_state["fr_result"]}</div>',
                unsafe_allow_html=True,
            )
            st.download_button(
                "💾 Download Incident Report",
                st.session_state["fr_result"],
                file_name="failure_cascade_report.md",
                mime="text/markdown",
            )

            # Secondary: blast radius visualisation prompt
            if st.button("📊 Visualise Blast Radius Graph", key="fr_graph"):
                service_input = (
                    "PaymentService → Database\n"
                    "OrderService → PaymentService\n"
                    "UserDashboard → OrderService\n"
                    "NotificationService → PaymentService\n"
                    "AuditService → PaymentService\n"
                    "APIGateway → OrderService,UserDashboard"
                )
                try:
                    import io, contextlib
                    buf = io.StringIO()
                    with contextlib.redirect_stdout(buf):
                        pass
                    # Parse and render the blast-radius sub-graph
                    G2 = nx.DiGraph()
                    affected = {
                        "PaymentService", "OrderService", "UserDashboard",
                        "NotificationService", "AuditService", "APIGateway",
                    }
                    root = "PaymentService"
                    for line in service_input.split("\n"):
                        parts = line.split("→", 1)
                        if len(parts) == 2:
                            src  = parts[0].strip()
                            dsts = [d.strip() for d in parts[1].split(",")]
                            for d in dsts:
                                G2.add_edge(src, d)
                    pos2  = nx.spring_layout(G2, seed=7)
                    ex2, ey2 = [], []
                    for u, v in G2.edges():
                        x0, y0 = pos2[u]; x1, y1 = pos2[v]
                        ex2 += [x0, x1, None]; ey2 += [y0, y1, None]
                    nx2, ny2, nt2, nc2 = [], [], [], []
                    for node in G2.nodes():
                        x, y = pos2[node]
                        nx2.append(x); ny2.append(y); nt2.append(node)
                        if node == root:
                            nc2.append("#f85149")
                        elif node in affected:
                            nc2.append("#e3b341")
                        else:
                            nc2.append("#388bfd")
                    fig2 = go.Figure(
                        data=[
                            go.Scatter(x=ex2, y=ey2, mode="lines",
                                       line=dict(width=2, color="#4d9de0"),
                                       hoverinfo="none", showlegend=False),
                            go.Scatter(x=nx2, y=ny2, mode="markers+text",
                                       text=nt2, textposition="top center",
                                       textfont=dict(color="#e6edf3", size=11),
                                       marker=dict(size=18, color=nc2,
                                                   line=dict(width=2, color="#0d1117")),
                                       showlegend=False),
                        ],
                        layout=go.Layout(
                            title="Blast Radius — Red: Origin, Yellow: Affected",
                            paper_bgcolor="#0d1117", plot_bgcolor="#0d1117",
                            font=dict(color="#c9d1d9"),
                            xaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
                            yaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
                            height=420, margin=dict(l=20, r=20, t=50, b=20),
                        )
                    )
                    st.plotly_chart(fig2, use_container_width=True)
                except Exception as e:
                    st.error(f"Graph error: {e}")


# ── Footer ─────────────────────────────────────────────────────────────────────
st.divider()
st.markdown(
    '<div style="text-align:center; color:#484f58; font-size:0.8rem; padding:8px 0;">'
    '🧠 APIBrain · Microservices Intelligence Hub · '
    'Powered by <b style="color:#8b949e;">Ollama / CodeLlama</b> · '
    'Runs 100% locally — no data leaves your machine'
    '</div>',
    unsafe_allow_html=True,
)