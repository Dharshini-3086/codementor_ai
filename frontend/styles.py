"""Custom developer-oriented SaaS CSS for CodeMentor AI."""

CUSTOM_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');

html, body, [class*="css"] {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
}

code, pre, textarea {
    font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace !important;
}

/* Main container spacing */
.block-container {
    padding-top: 1.5rem;
    padding-bottom: 3rem;
    max-width: 1260px;
}

/* Sidebar styling */
[data-testid="stSidebar"] {
    background: #0f172a;
    border-right: 1px solid #1e293b;
}
[data-testid="stSidebar"] * {
    color: #e2e8f0;
}
[data-testid="stSidebar"] .stRadio label {
    padding: 0.45rem 0.65rem;
    border-radius: 8px;
    transition: background 0.15s ease;
}
[data-testid="stSidebar"] .stRadio label:hover {
    background: #1e293b;
}

/* Brand header */
.cm-brand {
    font-size: 1.35rem;
    font-weight: 700;
    letter-spacing: -0.02em;
    color: #f8fafc;
    margin-bottom: 0.15rem;
}
.cm-brand span {
    color: #38bdf8;
}
.cm-tagline {
    font-size: 0.78rem;
    color: #94a3b8;
    margin-bottom: 1rem;
}

/* Hero Banner */
.cm-hero {
    background: linear-gradient(135deg, #0f172a 0%, #1e293b 65%, #0c4a6e 100%);
    color: #f8fafc;
    padding: 1.6rem 1.8rem;
    border-radius: 14px;
    border: 1px solid #334155;
    margin-bottom: 1.25rem;
}
.cm-hero h1 {
    font-size: 1.7rem;
    font-weight: 700;
    margin: 0 0 0.35rem 0;
    color: #f8fafc;
}
.cm-hero p {
    font-size: 0.95rem;
    color: #cbd5e1;
    margin: 0;
}

/* Cards */
.cm-card {
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 12px;
    padding: 1.1rem 1.25rem;
    margin-bottom: 0.85rem;
    box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}
.cm-card h4 {
    margin: 0 0 0.35rem 0;
    font-size: 1rem;
    font-weight: 600;
    color: #0f172a;
}
.cm-card p {
    margin: 0;
    font-size: 0.88rem;
    color: #475569;
    line-height: 1.45;
}

/* Metric cards */
.cm-kpi {
    background: #f8fafc;
    border: 1px solid #e2e8f0;
    border-radius: 12px;
    padding: 0.95rem 1.1rem;
    text-align: left;
}
.cm-kpi-label {
    font-size: 0.78rem;
    font-weight: 600;
    color: #64748b;
    text-transform: uppercase;
    letter-spacing: 0.04em;
}
.cm-kpi-value {
    font-size: 1.75rem;
    font-weight: 700;
    color: #0f172a;
    margin-top: 0.2rem;
}

/* Status pills */
.cm-badge {
    display: inline-block;
    padding: 0.18rem 0.58rem;
    border-radius: 999px;
    font-size: 0.73rem;
    font-weight: 600;
    margin-right: 0.35rem;
}
.cm-badge-strong { background: #dcfce7; color: #166534; }
.cm-badge-weak { background: #fee2e2; color: #991b1b; }
.cm-badge-improving { background: #fef3c7; color: #92400e; }
.cm-badge-emerging { background: #e0f2fe; color: #075985; }
.cm-badge-neutral { background: #f1f5f9; color: #334155; }
.cm-badge-pref { background: #ede9fe; color: #5b21b6; }

/* Integration status dot */
.cm-status-row {
    font-size: 0.76rem;
    color: #cbd5e1;
    margin: 0.2rem 0;
}
.dot-ok { color: #22c55e; }
.dot-warn { color: #f59e0b; }
.dot-err { color: #ef4444; }
</style>
"""


def badge_html(label: str, variant: str = "neutral") -> str:
    cls = {
        "strong": "cm-badge-strong",
        "weak": "cm-badge-weak",
        "improving": "cm-badge-improving",
        "emerging": "cm-badge-emerging",
        "preference": "cm-badge-pref",
    }.get(variant, "cm-badge-neutral")
    return f'<span class="cm-badge {cls}">{label}</span>'
