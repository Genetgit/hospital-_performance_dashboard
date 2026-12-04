import os
import re
from itertools import cycle
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from dash import Dash, html, dcc, dash_table, Input, Output, State, ctx, no_update

try:
    from scipy import stats

    def t_crit(n): return stats.t.ppf(0.975, n - 1)
except ImportError:
    def t_crit(n): return 1.96


# =====================================================================
# DATA: load -> clean -> log   (assignment item 3: explain every change)
# =====================================================================
try:
    BASE = Path(__file__).resolve().parent
except NameError:
    BASE = Path.cwd()

REQUIRED = ["Visit_Date", "Department", "Patient_Gender", "Visit_Type", "Age", "Wait_Time_Min",
            "Consultation_Time_Min", "Service_Cost_ETB", "Patient_Satisfaction"]
ALIASES = {
    "Visit_ID": ["visitid", "id", "patientid", "visitno"],
    "Visit_Date": ["visitdate", "date", "dateofvisit"],
    "Department": ["department", "dept"],
    "Patient_Gender": ["patientgender", "gender", "sex"],
    "Visit_Type": ["visittype", "typeofvisit"],
    "Age": ["age", "patientage", "ageyears"],
    "Wait_Time_Min": ["waittimemin", "waitingtimemin", "waitingtime", "waittime", "waitingtimeminutes"],
    "Consultation_Time_Min": ["consultationtimemin", "consultationtime", "consulttimemin", "consultationtimeminutes"],
    "Service_Cost_ETB": ["servicecostetb", "servicecost", "cost", "costetb"],
    "Patient_Satisfaction": ["patientsatisfaction", "satisfaction", "satisfactionscore", "satisfactionrating"],
}
KEY2CANON = {k: canon for canon, keys in ALIASES.items() for k in keys + [re.sub(r"[^a-z0-9]", "", canon.lower())]}
NUM_COLS = ["Age", "Wait_Time_Min", "Consultation_Time_Min", "Service_Cost_ETB", "Patient_Satisfaction"]


def load_and_clean():
    log = []
    candidates = [BASE / "data_set.xlsx", BASE / "data set.xlsx"] + sorted(BASE.glob("hospital*.xlsx"))
    xlsx = next((p for p in candidates if p.exists()), None)
    csv = BASE / "hospital_data_clean.csv"
    if xlsx is not None:
        try:
            raw = pd.read_excel(xlsx, sheet_name="Group 1Hospital")
        except ValueError:
            raw = pd.read_excel(xlsx)
        src = xlsx.name
    elif csv.exists():
        raw, src = pd.read_csv(csv), csv.name
    else:
        raise FileNotFoundError(f"Put data_set.xlsx in this folder: {BASE}")
    d = raw.copy()
    log.append(f"Loaded {len(d)} rows and {d.shape[1]} columns from {src}.")

    # 1. standard column names
    d.columns = [KEY2CANON.get(re.sub(r"[^a-z0-9]", "", str(c).lower()), str(c)) for c in d.columns]
    missing_cols = [c for c in REQUIRED if c not in d.columns]
    if missing_cols:
        raise ValueError(f"Columns not found: {missing_cols}. Columns in the file: {list(raw.columns)}")
    if "Visit_ID" not in d.columns:
        d.insert(0, "Visit_ID", [f"V{i:03d}" for i in range(1, len(d) + 1)])
        log.append("No visit ID column: created Visit_ID (V001, V002, ...).")
    d = d[["Visit_ID"] + REQUIRED]

    # 2. text columns: trim spaces, unify spelling
    for c in ["Visit_ID", "Department", "Patient_Gender", "Visit_Type"]:
        d[c] = d[c].astype("string").str.strip().str.replace(r"\s+", " ", regex=True)
    low = d["Department"].str.lower()
    best = d.groupby(low)["Department"].agg(lambda s: s.value_counts().index[0])
    changed = int((d["Department"] != low.map(best)).sum())
    d["Department"] = low.map(best)
    gmap = {"m": "Male", "male": "Male", "f": "Female", "female": "Female"}
    d["Patient_Gender"] = d["Patient_Gender"].str.lower().map(gmap).fillna(d["Patient_Gender"])
    tmap = {"new": "New", "follow-up": "Follow-up", "follow up": "Follow-up", "followup": "Follow-up"}
    d["Visit_Type"] = d["Visit_Type"].str.lower().map(tmap).fillna(d["Visit_Type"])
    log.append(f"Text cleaning: spaces trimmed; {changed} department spellings unified; gender and visit type "
               f"written in one standard form.")

    # 3. data types
    d["Visit_Date"] = pd.to_datetime(d["Visit_Date"], errors="coerce")
    for c in NUM_COLS:
        d[c] = pd.to_numeric(d[c], errors="coerce")

    # 4. missing values
    key = ["Visit_Date", "Department", "Patient_Gender", "Visit_Type"] + NUM_COLS
    n_missing_cells = int(d[key].isna().sum().sum())
    before = len(d)
    d = d.dropna(subset=key)
    log.append(f"Missing values: {n_missing_cells} found; {before - len(d)} rows removed."
               if n_missing_cells else "Missing values: none found.")

    # 5. duplicates
    before = len(d)
    d = d.drop_duplicates(subset=[c for c in d.columns if c != "Visit_ID"]).drop_duplicates(subset="Visit_ID")
    log.append(f"Duplicate records: {before - len(d)} removed." if before - len(d) else "Duplicate records: none found.")

    # 6. impossible values (removed) vs unusual values (kept)
    bad = (d["Patient_Satisfaction"].lt(1) | d["Patient_Satisfaction"].gt(5) | d["Age"].lt(0) |
           d[["Wait_Time_Min", "Consultation_Time_Min", "Service_Cost_ETB"]].lt(0).any(axis=1))
    log.append(f"Impossible values (rating outside 1-5, negative age/time/cost): {int(bad.sum())} rows removed."
               if bad.any() else "Impossible values (rating outside 1-5, negative age/time/cost): none found.")
    d = d[~bad]
    flags = []
    for c in ["Age", "Wait_Time_Min", "Consultation_Time_Min", "Service_Cost_ETB"]:
        q1, q3 = d[c].quantile([0.25, 0.75])
        n_out = int(((d[c] < q1 - 1.5 * (q3 - q1)) | (d[c] > q3 + 1.5 * (q3 - q1))).sum())
        if n_out:
            flags.append(f"{n_out} in {c}")
    log.append("Unusual values (IQR rule): " + (", ".join(flags) + ". Kept, because they are plausible and the "
                                                "observations must not be changed without a reason.")
               if flags else "Unusual values (IQR rule): none flagged.")

    d["Patient_Satisfaction"] = d["Patient_Satisfaction"].round().astype(int)
    for c in ["Age", "Wait_Time_Min", "Consultation_Time_Min"]:
        if (d[c] % 1 == 0).all():
            d[c] = d[c].astype(int)
    d = d.sort_values("Visit_Date").reset_index(drop=True)
    d["Visit_ID"] = d["Visit_ID"].astype(str)
    for c in ["Department", "Patient_Gender", "Visit_Type"]:
        d[c] = d[c].astype(str)
    log.append(f"Cleaned dataset: {len(d)} rows, {d['Visit_Date'].min():%d %b %Y} to {d['Visit_Date'].max():%d %b %Y}.")

    if src.endswith(".xlsx"):                      # deliverable: the cleaned dataset
        try:
            d.to_csv(csv, index=False)
            log.append("Saved the cleaned data as hospital_data_clean.csv (submit this file with the report).")
        except OSError:
            log.append("Could not save hospital_data_clean.csv (folder not writable).")
    return d, log, src


df, CLEAN_LOG, SOURCE = load_and_clean()
df["Month"] = df["Visit_Date"].dt.strftime("%Y-%m")
df["Sat_jitter"] = df["Patient_Satisfaction"] + np.random.RandomState(0).uniform(-0.15, 0.15, len(df))
TOTAL = len(df)
DEPTS, TYPES, GENDERS = (sorted(df[c].unique()) for c in ["Department", "Visit_Type", "Patient_Gender"])
D_MIN, D_MAX = df["Visit_Date"].min(), df["Visit_Date"].max()
PERIOD = f"{D_MIN:%b %Y} - {D_MAX:%b %Y}" if D_MIN.strftime("%Y%m") != D_MAX.strftime("%Y%m") else f"{D_MIN:%b %Y}"
LAST_MONTH_PARTIAL = D_MAX.day < D_MAX.days_in_month


# ---------------- THEME: WHO COVID-19 dashboard look ----------------
# Light page, white cards, navy banner. Okabe-Ito colour-blind-safe palette:
# department colours are used ONLY for departments; everything else is neutral (consistent meaning).
BG, PANEL, TEXT, MUTED, GRIDC = "#f3f5f8", "#ffffff", "#1f2937", "#4b5563", "#e5e7eb"
NAVY, LINK, SKY = "#001333", "#00418F", "#009ADE"
NEUTRAL, TARGET = "#6b7280", "#111827"
PALETTE = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#F0E442", "#999999"]
DEPT_COLORS = dict(zip(DEPTS, cycle(PALETTE)))
FONT = '"Noto Sans", "Segoe UI", Arial, sans-serif'

NUMERIC = {"Age (years)": "Age", "Waiting time (min)": "Wait_Time_Min", "Consultation time (min)": "Consultation_Time_Min",
           "Service cost (ETB)": "Service_Cost_ETB", "Satisfaction (1-5)": "Patient_Satisfaction"}
CATEGORICAL = {"Department": "Department", "Visit type": "Visit_Type", "Gender": "Patient_Gender"}
TABLE_LABELS = {"Visit_ID": "Visit ID", "Visit_Date": "Date", "Department": "Department", "Patient_Gender": "Gender",
                "Visit_Type": "Visit type", "Age": "Age (years)", "Wait_Time_Min": "Waiting (min)",
                "Consultation_Time_Min": "Consultation (min)", "Service_Cost_ETB": "Cost (ETB)",
                "Patient_Satisfaction": "Satisfaction (1-5)"}


def mean_ci(s):
    n = len(s)
    return (s.mean(), 0.0) if n < 2 else (s.mean(), t_crit(n) * s.std(ddof=1) / n ** 0.5)


def group_ci(d, col):
    return pd.DataFrame([(k, *mean_ci(g[col])) for k, g in d.groupby("Department")],
                        columns=["Department", "mean", "ci"])


def html_table(frame):
    th = {"textAlign": "left", "padding": "6px 8px", "borderBottom": f"2px solid {NAVY}", "color": NAVY}
    td = {"padding": "6px 8px", "borderBottom": f"1px solid {GRIDC}"}
    return html.Table([html.Thead(html.Tr([html.Th(c, style=th) for c in frame.columns])),
                       html.Tbody([html.Tr([html.Td(v, style=td) for v in r]) for r in frame.astype(str).values])],
                      style={"width": "100%", "borderCollapse": "collapse", "fontSize": "13px", "color": TEXT})


# Variable dictionary (assignment item 2, Chapter 1 data types)
DICTIONARY = html_table(pd.DataFrame([
    ["Visit_ID", "Identifier", "Categorical", "Nominal"], ["Visit_Date", "Date of visit", "Date", "Interval (time)"],
    ["Department", "Hospital department", "Categorical", "Nominal"], ["Patient_Gender", "Male / Female", "Categorical", "Nominal"],
    ["Visit_Type", "New / Follow-up", "Categorical", "Nominal"], ["Age", "Patient age (years)", "Numerical", "Discrete"],
    ["Wait_Time_Min", "Waiting time (minutes)", "Numerical", "Discrete"],
    ["Consultation_Time_Min", "Consultation time (minutes)", "Numerical", "Discrete"],
    ["Service_Cost_ETB", "Service cost (ETB)", "Numerical", "Continuous"],
    ["Patient_Satisfaction", "Rating 1 (lowest) to 5", "Categorical (rating)", "Ordinal"]],
    columns=["Variable", "Meaning", "Type", "Scale (Ch. 1)"]))


def summary_tables(d):
    f = lambda x: "-" if pd.isna(x) else f"{x:.2f}"
    st = pd.DataFrame([[k, f(d[c].mean()), f(d[c].median()), f(d[c].min()), f(d[c].max()), f(d[c].std())]
                       for k, c in NUMERIC.items()], columns=["Variable", "Mean", "Median", "Min", "Max", "Std. dev."])
    rows, notes = [], []
    for label, c in CATEGORICAL.items():
        vc = d[c].value_counts()
        rows += [[label, cat, n, f"{n / len(d) * 100:.1f}%"] for cat, n in vc.items()]
        notes.append(f"{label}: most visits are {vc.index[0]} ({vc.iloc[0] / len(d) * 100:.0f}%).")
    fq = pd.DataFrame(rows, columns=["Variable", "Category", "Visits", "Share"])
    return (html.Div([html.H4("Descriptive statistics", style={"marginTop": "0", "color": NAVY}), html_table(st)]),
            html.Div([html.H4("Frequency tables", style={"marginTop": "0", "color": NAVY}), html_table(fq),
                      html.P(" ".join(notes), style={"color": MUTED, "fontSize": "13px"})]))


# =====================================================================
# LAYOUT
# =====================================================================
CARD = {"background": PANEL, "borderRadius": "4px", "padding": "14px", "color": TEXT, "border": f"1px solid {GRIDC}"}
PAGE_W = {"maxWidth": "1560px", "margin": "0 auto"}


def grid(cols): return {"display": "grid", "gridTemplateColumns": cols, "gap": "14px", "marginBottom": "14px"}


def kpi(title, cid, accent):
    """Big counter (like the case counters on the COVID-19 dashboard)."""
    return html.Div([html.Div(title, style={"fontSize": "13px", "color": MUTED}),
                     html.Div(id=cid, style={"fontSize": "42px", "fontWeight": "700", "color": NAVY, "lineHeight": "1.15"})],
                    style={**CARD, "borderLeft": f"5px solid {accent}", "flex": "1", "display": "flex",
                           "flexDirection": "column", "justifyContent": "center"})


def graph(gid, h=None):
    return html.Div(dcc.Graph(id=gid, config={"displayModeBar": False}, style={"height": h} if h else {}), style=CARD)


def section(t, sub, sid=None):
    return html.Div([html.H2(t, style={"margin": "26px 0 0 0", "color": NAVY, "fontSize": "22px"}),
                     html.P(sub, style={"color": MUTED, "margin": "2px 0 10px 0"})],
                    id=sid, style={"scrollMarginTop": "76px"})


def fbox(label, ctrl):
    return html.Div([html.Label(label, style={"fontWeight": "600", "fontSize": "12px", "color": MUTED}), ctrl],
                    style={"flex": "1", "minWidth": "180px"})


def nav_link(text, target, active=False):
    icons = {"Overview": "⌂", "Dashboard": "▦", "Findings": "✦", "Dataset": "▤", "About": "ⓘ"}
    return html.A([html.Span(icons.get(text, "•"), style={"marginRight": "7px"}),
                   html.Span(text)], href="/" + target, id="nav-" + target,
                  className="tab active" if active else "tab", style={
        "color": LINK, "fontWeight": "700", "fontSize": "14px", "textDecoration": "none",
        "padding": "14px 13px", "marginLeft": "5px", "display": "inline-block",
        "borderRadius": "9px", "borderBottom": "3px solid transparent"})


def brand():
    emblem = html.Div("+", style={"width": "54px", "height": "54px", "borderRadius": "50%", "border": f"3px solid {SKY}",
                                  "color": SKY, "fontSize": "42px", "fontWeight": "700", "display": "flex",
                                  "alignItems": "center", "justifyContent": "center", "lineHeight": "1",
                                  "boxShadow": f"inset 0 0 0 3px #fff, inset 0 0 0 5px {SKY}"})
    return html.Div([emblem, html.Div([html.Div("Hospital Service Performance", style={"fontSize": "17px"}),
                                       html.Div("Data", style={"fontSize": "32px", "fontWeight": "700", "lineHeight": "1.1"})],
                                      style={"marginLeft": "14px"})],
                    style={"display": "flex", "alignItems": "center"})


app = Dash(__name__)
server = app.server  # needed by gunicorn on the web host
app.title = "Hospital Service Performance Dashboard"
app.index_string = """<!DOCTYPE html>
<html>
<head>
{%metas%}<title>{%title%}</title>{%favicon%}{%css%}
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans:wght@400;600;700&display=swap" rel="stylesheet">
<style>
body { margin: 0; background: #f3f5f8; font-family: "Noto Sans", "Segoe UI", Arial, sans-serif; }
a.tab:hover { color: #009ADE !important; background: #eef8fd; }
a.tab:focus-visible { outline: 3px solid #009ADE; outline-offset: 2px; }
a.tab:focus-visible, button:focus-visible { outline: 3px solid #009ADE; outline-offset: 2px; }
a.tab.active { color: #001333 !important; background: #e6f4fb; border-bottom: 3px solid #009ADE !important; }
a.navcard { transition: box-shadow .15s, transform .15s; }
a.navcard:hover, a.navcard:focus-visible { box-shadow: 0 4px 14px rgba(0,19,51,.15); transform: translateY(-2px); outline: 3px solid #009ADE; }
.dash-table-container .dash-spreadsheet-container .dash-spreadsheet-inner td { font-family: inherit; }
</style>
</head>
<body>{%app_entry%}<footer>{%config%}{%scripts%}{%renderer%}</footer></body>
</html>"""

TABLE_COLS = [c for c in df.columns if c in TABLE_LABELS]

app.layout = html.Div(style={"fontFamily": FONT, "color": TEXT, "background": BG, "minHeight": "100vh"}, children=[
    # 1. brand header (white)
    html.Div(html.Div([
        brand(),
        html.Div([
            html.Div([nav_link("Overview", "overview", True), nav_link("Dashboard", "dashboard"), nav_link("Findings", "findings"),
                      nav_link("Dataset", "dataset"), nav_link("About", "about")],
                     style={"textAlign": "right"})]),
    ], style={**PAGE_W, "display": "flex", "justifyContent": "space-between", "alignItems": "center", "padding": "14px 40px 0 40px"}),
        style={"background": "#ffffff"}),

    # 2. navy banner
    html.Div(html.Div([html.Div("Hospital Service Performance", style={"fontSize": "24px", "fontWeight": "700"}),
                       html.Div("A clear view of patient flow, service efficiency & experience", style={"fontSize": "13px", "fontWeight": "700"})],
                      style={**PAGE_W, "display": "flex", "justifyContent": "space-between", "alignItems": "center",
                             "padding": "34px 40px"}),
             style={"background": NAVY, "color": "#ffffff"}),

    # Page routing: each navigation item displays one independent page.
    dcc.Location(id="url", refresh=False),

    html.Div(style={**PAGE_W, "padding": "16px 40px 30px 40px"}, children=[
        html.Div(id="page-overview", children=[
            html.Div([html.Div("WELCOME", style={"fontSize": "12px", "fontWeight": "700", "letterSpacing": "2px", "color": SKY}),
                      html.H1("Hospital Service Performance Overview", style={"fontSize": "32px", "color": NAVY, "margin": "8px 0"}),
                      html.P("A quick summary of patient visits, waiting time, service cost and patient satisfaction. "
                             "Use the menu above to move between the pages.",
                             style={"color": MUTED, "fontSize": "15px", "margin": "0"})],
                     style={**CARD, "padding": "30px", "border": "0", "borderTop": f"5px solid {SKY}", "marginBottom": "14px"}),
            html.Div([
                html.Div([html.Div(f"{TOTAL}", style={"fontSize": "34px", "fontWeight": "700", "color": NAVY}),
                          html.Div("Total patient visits", style={"color": MUTED, "fontSize": "12px"})],
                         style={**CARD, "flex": "1", "minWidth": "170px", "borderLeft": f"5px solid {SKY}"}),
                html.Div([html.Div(f"{len(DEPTS)}", style={"fontSize": "34px", "fontWeight": "700", "color": NAVY}),
                          html.Div("Departments", style={"color": MUTED, "fontSize": "12px"})],
                         style={**CARD, "flex": "1", "minWidth": "170px", "borderLeft": "5px solid #0072B2"}),
                html.Div([html.Div(f"{df['Wait_Time_Min'].mean():.1f}", style={"fontSize": "34px", "fontWeight": "700", "color": NAVY}),
                          html.Div("Average waiting time (min)", style={"color": MUTED, "fontSize": "12px"})],
                         style={**CARD, "flex": "1", "minWidth": "170px", "borderLeft": "5px solid #E69F00"}),
                html.Div([html.Div(f"{df['Patient_Satisfaction'].mean():.2f}", style={"fontSize": "34px", "fontWeight": "700", "color": NAVY}),
                          html.Div("Average satisfaction (1-5)", style={"color": MUTED, "fontSize": "12px"})],
                         style={**CARD, "flex": "1", "minWidth": "170px", "borderLeft": "5px solid #009E73"}),
                html.Div([html.Div(PERIOD, style={"fontSize": "22px", "fontWeight": "700", "color": NAVY, "lineHeight": "1.7"}),
                          html.Div("Observation period", style={"color": MUTED, "fontSize": "12px"})],
                         style={**CARD, "flex": "1", "minWidth": "170px", "borderLeft": f"5px solid {NEUTRAL}"}),
            ], style={"display": "flex", "gap": "14px", "flexWrap": "wrap", "marginBottom": "14px"}),
            html.H2("Explore the dashboard", style={"fontSize": "21px", "color": NAVY, "margin": "22px 0 10px 0"}),
            html.Div([
                html.A([html.Div("▦", style={"fontSize": "26px", "color": SKY}), html.H3("Dashboard", style={"color": NAVY, "margin": "6px 0"}),
                        html.P("KPIs, interactive filters and all charts.", style={"color": MUTED, "margin": "0", "fontSize": "13px"})],
                       href="/dashboard", className="navcard", style={**CARD, "textDecoration": "none", "display": "block"}),
                html.A([html.Div("✦", style={"fontSize": "26px", "color": SKY}), html.H3("Findings", style={"color": NAVY, "margin": "6px 0"}),
                        html.P("Key findings and one recommendation.", style={"color": MUTED, "margin": "0", "fontSize": "13px"})],
                       href="/findings", className="navcard", style={**CARD, "textDecoration": "none", "display": "block"}),
                html.A([html.Div("▤", style={"fontSize": "26px", "color": SKY}), html.H3("Dataset", style={"color": NAVY, "margin": "6px 0"}),
                        html.P("Records, cleaning log, statistics and frequency tables.", style={"color": MUTED, "margin": "0", "fontSize": "13px"})],
                       href="/dataset", className="navcard", style={**CARD, "textDecoration": "none", "display": "block"}),
                html.A([html.Div("ⓘ", style={"fontSize": "26px", "color": SKY}), html.H3("About", style={"color": NAVY, "margin": "6px 0"}),
                        html.P("Purpose, questions, method and how to use it.", style={"color": MUTED, "margin": "0", "fontSize": "13px"})],
                       href="/about", className="navcard", style={**CARD, "textDecoration": "none", "display": "block"}),
            ], style=grid("1fr 1fr 1fr 1fr")),
            html.Div([html.H3("Accessible colours", style={"color": NAVY, "marginTop": "0"}),
                      html.P("The charts use colour-blind-safe palettes (Okabe-Ito for departments, an orange-to-purple scale for "
                             "satisfaction, Viridis for the heatmap). Important charts also use labels, position and symbols, "
                             "so colour is never the only way to read them.",
                             style={"color": TEXT, "fontSize": "13px", "margin": "0", "lineHeight": "1.6"})],
                     style={**CARD, "marginTop": "4px"}),
        ]),
        html.Div(id="page-dashboard", children=[
        # filters
        html.Div([
            fbox("Department", dcc.Dropdown(id="f_dept", multi=True, value=DEPTS, options=[{"label": x, "value": x} for x in DEPTS])),
            fbox("Visit type", dcc.Dropdown(id="f_type", multi=True, value=TYPES, options=[{"label": x, "value": x} for x in TYPES])),
            fbox("Gender", dcc.Dropdown(id="f_gender", multi=True, value=GENDERS, options=[{"label": x, "value": x} for x in GENDERS])),
            fbox("Date range", html.Div(dcc.DatePickerRange(
                id="f_date", min_date_allowed=D_MIN, max_date_allowed=D_MAX, start_date=D_MIN, end_date=D_MAX,
                display_format="DD MMM YYYY"))),
            fbox("Parameter: waiting-time target (minutes)", dcc.Slider(
                id="p_wait", min=15, max=60, step=5, value=30, marks={15: "15", 30: "30", 45: "45", 60: "60"})),
            html.Button("Reset filters", id="btn_reset", n_clicks=0,
                        style={"alignSelf": "center", "padding": "9px 16px", "background": NAVY, "color": "#fff",
                               "border": "0", "borderRadius": "4px", "fontWeight": "600", "cursor": "pointer"}),
        ], style={**CARD, "display": "flex", "gap": "14px", "flexWrap": "wrap"}),
        html.P(id="filter_note", style={"color": MUTED, "fontSize": "13px", "margin": "6px 4px 12px 4px"}),

        html.Div(id="sec-summary", style={"scrollMarginTop": "76px"}),
        # Main COVID-style block: counters | main visual | ranked list
        html.Div([
            html.Div([kpi("Total visits", "k_visits", SKY), kpi("Average waiting time (min)", "k_wait", "#0072B2"),
                      kpi("Visits over the waiting target", "k_long", "#E69F00"), kpi("Average satisfaction (1-5)", "k_sat", "#009E73"),
                      kpi("Average service cost (ETB)", "k_cost", NEUTRAL)],
                     style={"display": "flex", "flexDirection": "column", "gap": "10px"}),
            graph("g_bubble", "590px"), graph("g_visits", "590px"),
        ], style=grid("230px 1fr 0.7fr")),
        html.Div([graph("g_trend"), graph("g_satdist"), graph("g_type")], style=grid("1.3fr 1fr 0.8fr")),

        section("Compare departments - with uncertainty", "Error bars show the 95% confidence interval of the average.", "sec-uncertainty"),
        html.Div([graph("g_wait"), graph("g_satdept"), graph("g_icon")], style=grid("1fr 1fr 1fr")),

        html.Div([
            html.H2("Further Analysis: Relationships and Distributions",
                    style={"fontSize": "21px", "color": NAVY, "margin": "24px 0 12px 0"}),
            html.Div([graph("g_scatter"), graph("g_corr"), graph("g_box"), graph("g_hist"),
                      graph("g_satstack"),
                      graph("g_heat")],
                     style=grid("1fr 1fr")),
        ]),

        ]),
        html.Div(id="page-findings", children=[
            html.Div([html.Div("INSIGHTS & ACTION PLAN", style={"fontSize": "12px", "fontWeight": "700", "letterSpacing": "2px", "color": SKY}),
                      html.H1("Key Findings & Recommendations", style={"fontSize": "30px", "color": NAVY, "margin": "8px 0"}),
                      html.P("Evidence from the selected hospital visits, translated into practical service improvements. Set filters on the Dashboard page to update these findings.",
                             style={"color": MUTED, "fontSize": "14px"})],
                     style={**CARD, "padding": "28px", "border": "0", "borderTop": f"5px solid {SKY}", "marginBottom": "16px"}),
            html.Div(id="findings", style={**CARD, "marginBottom": "14px", "borderLeft": f"5px solid {SKY}"}),
        ]),
        html.Div(id="page-dataset", children=[
            html.Div([html.Div("DATA CENTER", style={"fontSize": "12px", "fontWeight": "700", "letterSpacing": "2px", "color": SKY}),
                      html.H1("Hospital Visit Dataset", style={"fontSize": "30px", "color": NAVY, "margin": "8px 0"}),
                      html.P("Explore the records, data quality, variable definitions and statistical summaries.",
                             style={"color": MUTED, "fontSize": "14px"})],
                     style={**CARD, "padding": "28px", "border": "0", "borderTop": f"5px solid {SKY}", "marginBottom": "16px"}),

        section("Dataset", "The records behind every chart. The table follows the filters; click a column name to sort, "
                           "or type in the row under the names to search.", "sec-data"),
        html.Div([
            html.Div([html.Div(id="tbl_count", style={"fontWeight": "600", "color": NAVY}),
                      html.Div([
                          html.Button("Reset dataset filters", id="btn_reset_table", n_clicks=0,
                                      style={"padding": "8px 14px", "background": "#64748b", "color": "#fff",
                                             "border": "0", "borderRadius": "4px", "fontWeight": "600",
                                             "cursor": "pointer", "marginRight": "8px"}),
                          html.Button("Download filtered data (CSV)", id="btn_download", n_clicks=0,
                                      style={"padding": "8px 14px", "background": SKY, "color": "#fff", "border": "0",
                                             "borderRadius": "4px", "fontWeight": "600", "cursor": "pointer"}),
                      ]),
                      dcc.Download(id="dl_data")],
                     style={"display": "flex", "justifyContent": "space-between", "alignItems": "center", "marginBottom": "10px"}),
            dash_table.DataTable(
                id="tbl_data",
                # Keep the original per-column filter row and enable correct
                # text, numeric, and date filtering for every dataset variable.
                columns=[
                    {
                        "name": TABLE_LABELS[c],
                        "id": c,
                        "type": (
                            "datetime" if c == "Visit_Date"
                            else "numeric" if c in NUM_COLS
                            else "text"
                        ),
                        "filter_options": {"case": "insensitive"},
                    }
                    for c in TABLE_COLS
                ],
                data=[],
                page_size=12,
                sort_action="native",
                filter_action="native",
                filter_options={"case": "insensitive", "placeholder_text": "Filter this column..."},
                style_table={"overflowX": "auto"},
                style_header={"backgroundColor": NAVY, "color": "#fff", "fontWeight": "700", "border": "0"},
                style_filter={
                    "backgroundColor": "#eef5fb",
                    "color": NAVY,
                    "fontSize": "12px",
                    "padding": "8px",
                },
                style_cell={"fontFamily": FONT, "fontSize": "13px", "padding": "7px 10px", "textAlign": "left",
                            "border": "0", "borderBottom": f"1px solid {GRIDC}"},
                style_data_conditional=[{"if": {"row_index": "odd"}, "backgroundColor": "#f3f5f8"}]),
        ], style={**CARD, "marginBottom": "14px"}),
        html.Div([html.H4("Data cleaning log", style={"marginTop": "0", "color": NAVY}),
                  html.Ul([html.Li(x) for x in CLEAN_LOG], style={"color": TEXT, "fontSize": "13px", "lineHeight": "1.6"})],
                 style={**CARD, "marginBottom": "14px"}),
        html.Div([html.Div([html.H4("Variable dictionary", style={"marginTop": "0", "color": NAVY}), DICTIONARY], style=CARD),
                  html.Div(id="tbl_stats", style=CARD)], style=grid("1fr 1fr")),
        html.Div(id="tbl_freq", style={**CARD, "marginBottom": "14px"}),
        ]),
        html.Div(id="page-about", children=[
            html.Div([html.Div("PROJECT OVERVIEW", style={"fontSize": "12px", "fontWeight": "700", "letterSpacing": "2px", "color": SKY}),
                      html.H1("About This Dashboard", style={"fontSize": "32px", "color": NAVY, "margin": "8px 0"}),
                      html.P("A data-driven view of hospital service performance, patient flow and patient experience.",
                             style={"color": MUTED, "fontSize": "15px"})],
                     style={**CARD, "padding": "30px", "border": "0", "borderTop": f"5px solid {SKY}", "marginBottom": "18px"}),
            html.Div([
                html.Div([html.H3("Project purpose", style={"color": NAVY}),
                          html.P("This project analyzes hospital visit records to understand how patients use hospital departments and how waiting time, consultation time, service cost and satisfaction vary. The dashboard helps users identify service strengths and areas that may need improvement.")], style=CARD),
                html.Div([html.H3("Main questions", style={"color": NAVY}),
                          html.Ul([html.Li("How many patient visits were recorded, and which departments received the most visits?"),
                                   html.Li("Which departments have longer average waiting times?"),
                                   html.Li("How does patient satisfaction differ across departments?"),
                                   html.Li("How are service cost and consultation time distributed?"),
                                   html.Li("Does waiting time appear to be related to satisfaction?")],
                                  style={"lineHeight": "1.9", "color": TEXT})], style=CARD),
            ], style=grid("1fr 1fr")),
            html.Div([
                html.Div([html.H3("Dataset profile", style={"color": NAVY}),
                          html.Div([html.Div([html.Div(str(TOTAL), style={"fontSize": "30px", "fontWeight": "700", "color": NAVY}), html.Div("Patient visits", style={"color": MUTED, "fontSize": "12px"})], style={**CARD, "flex": "1"}),
                                    html.Div([html.Div("5", style={"fontSize": "30px", "fontWeight": "700", "color": NAVY}), html.Div("Departments", style={"color": MUTED, "fontSize": "12px"})], style={**CARD, "flex": "1"}),
                                    html.Div([html.Div("10", style={"fontSize": "30px", "fontWeight": "700", "color": NAVY}), html.Div("Main variables", style={"color": MUTED, "fontSize": "12px"})], style={**CARD, "flex": "1"})],
                                   style={"display": "flex", "gap": "12px", "flexWrap": "wrap"}),
                          html.P(f"Source file: {SOURCE}. Observation period: {PERIOD}. Each row represents one hospital visit.", style={"color": MUTED, "fontSize": "13px"})], style=CARD),
                html.Div([html.H3("Analysis and data preparation", style={"color": NAVY}),
                          html.Ol([html.Li("Load the supplied hospital visit dataset."),
                                   html.Li("Standardize column names and category labels."),
                                   html.Li("Convert dates and numeric fields to suitable data types."),
                                   html.Li("Check missing values, duplicates and impossible values."),
                                   html.Li("Keep plausible unusual observations and document cleaning decisions."),
                                   html.Li("Calculate descriptive statistics, frequency tables and dashboard indicators.")],
                                  style={"lineHeight": "1.9", "color": TEXT})], style=CARD),
            ], style=grid("1fr 1fr")),
            html.Div([
                html.H3("Understanding the dashboard indicators", style={"color": NAVY}),
                html_table(pd.DataFrame([
                    ["Total visits", "Number of visit records remaining after the selected filters."],
                    ["Average waiting time", "Mean time patients waited before consultation, in minutes."],
                    ["Visits over target", "Percentage of visits whose waiting time is above the selected target."],
                    ["Average satisfaction", "Mean patient rating on a scale from 1 (lowest) to 5 (highest)."],
                    ["Average service cost", "Mean recorded service cost in Ethiopian Birr (ETB)."],
                ], columns=["Indicator", "What it means"]))
            ], style={**CARD, "marginBottom": "14px"}),
            html.Div([
                html.H3("How to use the dashboard", style={"color": NAVY}),
                html.Ol([html.Li("Open Dashboard to view the KPIs and charts."),
                         html.Li("Use department, visit type, gender and date filters to focus the analysis."),
                         html.Li("Change the waiting-time target to compare visits against a different threshold."),
                         html.Li("Open Findings to read the evidence-based observations and recommendations."),
                         html.Li("Open Dataset to inspect records, sort or search the table, and download filtered data."),
                         html.Li("Use Reset filters to restore the original selection.")],
                        style={"lineHeight": "2", "color": TEXT}),
                html.P("Important limitations: the dataset contains a limited number of visit records. Satisfaction is an ordinal rating, and a relationship between two variables does not prove that one causes the other.",
                       style={"color": MUTED, "fontSize": "13px", "borderTop": f"1px solid {GRIDC}", "paddingTop": "12px"})
            ], style={**CARD, "marginBottom": "14px"}),
        ]),
    ]),
])

# =====================================================================
# Each navigation route displays only its own page.
PAGES = ("overview", "dashboard", "findings", "dataset", "about")


@app.callback(
    [Output(f"page-{p}", "style") for p in PAGES] + [Output(f"nav-{p}", "className") for p in PAGES],
    Input("url", "pathname"))
def show_page(pathname):
    visible = {"display": "block"}
    hidden = {"display": "none"}
    route = (pathname or "/overview").strip("/")
    if route not in PAGES:
        route = "overview"
    return ([visible if route == p else hidden for p in PAGES]
            + ["tab active" if route == p else "tab" for p in PAGES])


# CALLBACKS
# =====================================================================
FIGS = [("g_bubble", "Departments: waiting time vs satisfaction"),
        ("g_visits", "Visits by department"), ("g_trend", "Visits per month"),
        ("g_satdist", "Satisfaction ratings"), ("g_type", "Visit type"),
        ("g_wait", "Average waiting time (min)"), ("g_satdept", "Average satisfaction (1-5)"),
        ("g_icon", "Dissatisfied patients"), ("g_scatter", "Waiting time vs satisfaction"),
        ("g_corr", "Correlation of numeric variables"), ("g_box", "Waiting time by department"),
        ("g_hist", "Waiting time distribution"), ("g_heat", "Average satisfaction by department and month"),
        ("g_satstack", "Satisfaction ratings by department (% of visits)")]
KPI_IDS = ["k_visits", "k_wait", "k_long", "k_sat", "k_cost"]
OUT_IDS = ([(k, "children") for k in KPI_IDS] + [("filter_note", "children"), ("findings", "children")]
           + [(i, "figure") for i, _ in FIGS] + [("tbl_stats", "children"), ("tbl_freq", "children"),
                                                 ("tbl_count", "children"), ("tbl_data", "data")])


def style_fig(fig, title, legend=False):
    fig.update_layout(template="simple_white", paper_bgcolor=PANEL, plot_bgcolor=PANEL,
                      font=dict(size=13, color=TEXT, family=FONT),
                      title=dict(text=title, font=dict(size=14, color=NAVY)), margin=dict(l=45, r=20, t=55, b=80 if legend else 45),
                      showlegend=legend, legend=dict(orientation="h", y=-0.25, title_text=""))
    fig.update_xaxes(gridcolor=GRIDC, zeroline=False); fig.update_yaxes(gridcolor=GRIDC, zeroline=False)
    return fig


def empty_fig(title):
    fig = go.Figure()
    fig.add_annotation(text="No data for the selected filters", showarrow=False, font=dict(size=14, color=MUTED))
    fig.update_xaxes(visible=False); fig.update_yaxes(visible=False)
    return style_fig(fig, title)


def filter_df(depts, types, genders, start, end):
    mask = (df["Department"].isin(depts or []) & df["Visit_Type"].isin(types or []) & df["Patient_Gender"].isin(genders or [])
            & (df["Visit_Date"] >= pd.to_datetime(start)) & (df["Visit_Date"] <= pd.to_datetime(end)))
    return df.loc[mask].copy()


def table_records(d):
    t = d[TABLE_COLS].copy()
    t["Visit_Date"] = t["Visit_Date"].dt.strftime("%Y-%m-%d")
    return t.to_dict("records")


@app.callback(Output("f_dept", "value"), Output("f_type", "value"), Output("f_gender", "value"),
              Output("f_date", "start_date"), Output("f_date", "end_date"),
              Input("g_visits", "clickData"), Input("btn_reset", "n_clicks"), prevent_initial_call=True)
def actions(click, reset):
    if ctx.triggered_id == "btn_reset":
        return DEPTS, TYPES, GENDERS, D_MIN, D_MAX
    if click and click.get("points"):
        return [click["points"][0]["y"]], no_update, no_update, no_update, no_update
    return no_update, no_update, no_update, no_update, no_update


@app.callback(
    Output("tbl_data", "filter_query"),
    Input("btn_reset_table", "n_clicks"),
    prevent_initial_call=True,
)
def reset_dataset_filters(n_clicks):
    # Clear the filter row under every Dataset column without changing
    # the Dashboard filters or the dashboard's current selection.
    return ""


@app.callback(Output("dl_data", "data"),
              Input("btn_download", "n_clicks"),
              State("f_dept", "value"), State("f_type", "value"), State("f_gender", "value"),
              State("f_date", "start_date"), State("f_date", "end_date"), prevent_initial_call=True)
def download(n, depts, types, genders, start, end):
    d = filter_df(depts, types, genders, start, end)[TABLE_COLS]
    return dcc.send_data_frame(d.to_csv, "hospital_filtered_data.csv", index=False)


def findings(d, target):
    w, s = group_ci(d, "Wait_Time_Min"), group_ci(d, "Patient_Satisfaction")
    ow = d["Wait_Time_Min"].mean()
    items = []
    if len(w) > 1:
        hw, ls, hs = w.loc[w["mean"].idxmax()], s.loc[s["mean"].idxmin()], s.loc[s["mean"].idxmax()]
        items.append(f"Finding 1 - {hw.Department} has the longest average wait ({hw['mean']:.1f} min vs {ow:.1f} min overall).")
        ov = (ls["mean"] + ls["ci"]) >= (hs["mean"] - hs["ci"])
        items.append(f"Finding 2 - {ls.Department} has the lowest average satisfaction ({ls['mean']:.2f}), {hs.Department} the highest "
                     f"({hs['mean']:.2f}). " + ("The 95% intervals overlap, so this gap is not clearly different from chance."
                                                if ov else "The 95% intervals do not overlap."))
    else:
        items += [f"Finding 1 - {w.Department.iloc[0]}: average wait {ow:.1f} min.",
                  f"Finding 2 - average satisfaction {d['Patient_Satisfaction'].mean():.2f} of 5."]
    r = d["Wait_Time_Min"].corr(d["Patient_Satisfaction"])
    r_txt = "not defined (too few visits)" if pd.isna(r) else f"{r:.2f}"
    items.append(f"Finding 3 - waiting time and satisfaction: r = {r_txt} (close to 0 means weak, close to -1 or 1 means strong); "
                 f"{(d['Wait_Time_Min'] > target).mean() * 100:.0f}% of visits exceed the {target}-minute target.")
    per = round(len(d) / max(len(w), 1))
    return html.Div([html.Ul([html.Li(t) for t in items], style={"lineHeight": "1.7"}),
                     html.P(f"Recommendation - review patient flow and service experience in the lowest-rated department, monitor it "
                            f"monthly, and collect more visits (about {per} per department now) before drawing firm conclusions.",
                            style={"fontWeight": "700"}),
                     html.P("Limits - small sample, satisfaction is an ordinal rating, correlation is not causation.",
                            style={"color": MUTED, "marginBottom": "0"})])


@app.callback([Output(i, p) for i, p in OUT_IDS],
              Input("f_dept", "value"), Input("f_type", "value"), Input("f_gender", "value"),
              Input("f_date", "start_date"), Input("f_date", "end_date"), Input("p_wait", "value"))
def update(depts, types, genders, start, end, target):
    d = filter_df(depts, types, genders, start, end)
    if d.empty:
        return (["0", "-", "-", "-", "-", f"Showing 0 of {TOTAL} visits", html.P("No data for these filters.")]
                + [empty_fig(t) for _, t in FIGS] + [html.P("No data."), html.P("No data."), "0 records", []])
    kp = [f"{len(d)}", f"{d['Wait_Time_Min'].mean():.1f}", f"{(d['Wait_Time_Min'] > target).mean() * 100:.0f}%",
          f"{d['Patient_Satisfaction'].mean():.2f}", f"{d['Service_Cost_ETB'].mean():,.0f}"]
    note = f"Showing {len(d)} of {TOTAL} visits."
    F, titles = {}, dict(FIGS)
    cm = dict(color_discrete_map=DEPT_COLORS)

    # MAIN VISUAL (replaces the map): one bubble per department
    g = d.groupby("Department").agg(wait=("Wait_Time_Min", "mean"), sat=("Patient_Satisfaction", "mean"),
                                    visits=("Visit_ID", "count")).reset_index()
    F["g_bubble"] = px.scatter(g, x="wait", y="sat", size="visits", color="Department", text="Department", size_max=60, **cm)
    F["g_bubble"].update_traces(textposition="top center", textfont=dict(color=TEXT))
    F["g_bubble"].add_vline(x=target, line_dash="dash", line_color=TARGET, annotation_text=f"target {target} min")
    F["g_bubble"].update_xaxes(title="Average waiting time (minutes)", range=[max(0, g["wait"].min() - 12), max(g["wait"].max(), target) + 12])
    F["g_bubble"].update_yaxes(title="Average satisfaction (1-5)", range=[1, 5])

    # RANKED LIST (like the country list): comparison -> bar chart
    v = d["Department"].value_counts().sort_values().reset_index(); v.columns = ["Department", "Visits"]
    F["g_visits"] = px.bar(v, x="Visits", y="Department", orientation="h", color="Department", text="Visits", **cm)
    F["g_visits"].update_xaxes(title="Number of visits"); F["g_visits"].update_yaxes(title="")

    t = d.groupby("Month").size().reset_index(name="Visits")           # trend -> line
    F["g_trend"] = px.line(t, x="Month", y="Visits", markers=True, color_discrete_sequence=[NEUTRAL])
    F["g_trend"].update_xaxes(title="Month (last month is partial)" if LAST_MONTH_PARTIAL else "Month")
    F["g_trend"].update_yaxes(title="Visits", rangemode="tozero")
    titles["g_trend"] = "Visits per month (trend)"

    sd = d["Patient_Satisfaction"].value_counts().reindex([1, 2, 3, 4, 5], fill_value=0).reset_index()
    sd.columns = ["Rating", "Patients"]                                  # distribution
    F["g_satdist"] = px.bar(sd, x="Rating", y="Patients", text="Patients", color_discrete_sequence=[NEUTRAL])
    F["g_satdist"].update_xaxes(title="Rating (1 = lowest, 5 = highest)", dtick=1); F["g_satdist"].update_yaxes(title="Patients")

    vt = d["Visit_Type"].value_counts().reset_index(); vt.columns = ["Visit_Type", "Visits"]   # composition
    F["g_type"] = px.pie(vt, names="Visit_Type", values="Visits", hole=0.55, color_discrete_sequence=["#374151", "#cbd5e1"])
    F["g_type"].update_traces(textinfo="label+percent")

    w = group_ci(d, "Wait_Time_Min")
    F["g_wait"] = px.bar(w, x="Department", y="mean", error_y="ci", color="Department", text=w["mean"].round(1), **cm)
    F["g_wait"].add_hline(y=target, line_dash="dash", line_color=TARGET, annotation_text=f"target {target} min")
    F["g_wait"].update_yaxes(title="Minutes"); F["g_wait"].update_xaxes(title="")
    titles["g_wait"] = f"Average waiting time (min), with 95% CI; target = {target}"
    s = group_ci(d, "Patient_Satisfaction")
    F["g_satdept"] = px.bar(s, x="Department", y="mean", error_y="ci", color="Department", text=s["mean"].round(2), **cm)
    F["g_satdept"].update_yaxes(title="Rating (1-5)", range=[0, 5]); F["g_satdept"].update_xaxes(title="")
    titles["g_satdept"] = "Average satisfaction (1-5), with 95% CI"
    for k in ("g_wait", "g_satdept"):
        F[k].update_traces(error_y_color=TEXT)

    k = int(round((d["Patient_Satisfaction"] <= 2).mean() * 100)); idx = np.arange(100)   # frequency framing
    F["g_icon"] = go.Figure()
    for flag, name, color, sym in [(True, "Rated 1-2 (dissatisfied)", TARGET, "diamond"), (False, "Rated 3-5", "#cbd5e1", "circle")]:
        m = (idx < k) if flag else (idx >= k)
        F["g_icon"].add_trace(go.Scatter(x=idx[m] % 10, y=9 - idx[m] // 10, mode="markers", name=name,
                                         marker=dict(size=16, color=color, symbol=sym)))
    F["g_icon"].update_xaxes(visible=False); F["g_icon"].update_yaxes(visible=False)
    titles["g_icon"] = f"{k} out of 100 patients rated their visit 1 or 2"

    F["g_scatter"] = px.scatter(d, x="Wait_Time_Min", y="Sat_jitter", color="Department", symbol="Department", size="Service_Cost_ETB",
                                size_max=14, opacity=0.65, hover_data={"Sat_jitter": False, "Patient_Satisfaction": True}, **cm)
    F["g_scatter"].update_xaxes(title="Waiting time (minutes)")
    F["g_scatter"].update_yaxes(title="Satisfaction (1-5, jittered)", tickvals=[1, 2, 3, 4, 5])
    titles["g_scatter"] = "Waiting time vs satisfaction (size = cost)"

    names = {"Age": "Age", "Wait_Time_Min": "Wait", "Consultation_Time_Min": "Consult", "Service_Cost_ETB": "Cost", "Patient_Satisfaction": "Satisfaction"}
    F["g_corr"] = px.imshow(d[list(names)].rename(columns=names).corr(), text_auto=".2f", color_continuous_scale="PuOr", zmin=-1, zmax=1)
    F["g_corr"].update_layout(coloraxis_colorbar=dict(title="r"))

    F["g_box"] = px.box(d, x="Department", y="Wait_Time_Min", color="Department", points="all", **cm)
    F["g_box"].update_yaxes(title="Waiting time (minutes)"); F["g_box"].update_xaxes(title="")

    F["g_hist"] = px.histogram(d, x="Wait_Time_Min", nbins=12, color_discrete_sequence=[NEUTRAL])
    F["g_hist"].add_vline(x=target, line_dash="dash", line_color=TARGET, annotation_text=f"target {target} min")
    F["g_hist"].update_xaxes(title="Waiting time (minutes)"); F["g_hist"].update_yaxes(title="Visits")

    hm = d.pivot_table(index="Department", columns="Month", values="Patient_Satisfaction", aggfunc="mean")
    F["g_heat"] = px.imshow(hm, text_auto=".1f", color_continuous_scale="Viridis", zmin=1, zmax=5, aspect="auto")
    F["g_heat"].update_layout(coloraxis_colorbar=dict(title="Avg")); F["g_heat"].update_xaxes(title="Month (YYYY-MM)")

    # COLOUR-BLIND-SAFE CHART: 100% stacked bar of ratings by department.
    # ColorBrewer 5-class PuOr diverging scale (safe for all common colour-vision deficiencies):
    # orange = low, light = middle, purple = high. Segments are also in fixed order (1 -> 5)
    # and carry printed % labels, so the reading never depends on colour alone.
    RATING_COLORS = {1: "#e66101", 2: "#fdb863", 3: "#f7f7f7", 4: "#b2abd2", 5: "#5e3c99"}
    RATING_NAMES = {1: "1 (lowest)", 2: "2", 3: "3", 4: "4", 5: "5 (highest)"}
    ct = pd.crosstab(d["Department"], d["Patient_Satisfaction"]).reindex(columns=[1, 2, 3, 4, 5], fill_value=0)
    pct = ct.div(ct.sum(axis=1), axis=0) * 100
    pct = pct.loc[(pct[4] + pct[5]).sort_values().index]            # most satisfied department at the top
    F["g_satstack"] = go.Figure()
    for r in [1, 2, 3, 4, 5]:
        F["g_satstack"].add_trace(go.Bar(
            y=pct.index, x=pct[r], orientation="h", name=RATING_NAMES[r],
            marker=dict(color=RATING_COLORS[r], line=dict(color="#374151", width=0.8)),
            text=[f"{v:.0f}%" if v >= 5 else "" for v in pct[r]], textposition="inside", insidetextanchor="middle",
            textfont=dict(color="#ffffff" if r == 5 else "#111827", size=12),
            customdata=ct.loc[pct.index, r], hovertemplate="%{y}<br>Rating " + str(r) + ": %{x:.1f}% (%{customdata} visits)<extra></extra>"))
    F["g_satstack"].update_layout(barmode="stack")
    F["g_satstack"].update_xaxes(title="Share of visits in the department (%)", range=[0, 100], ticksuffix="%")
    F["g_satstack"].update_yaxes(title="")

    figs = [style_fig(F[i], titles[i], legend=(i in ("g_icon", "g_satstack"))) for i, _ in FIGS]
    return (kp + [note, findings(d, target)] + figs + list(summary_tables(d))
            + [f"{len(d)} of {TOTAL} records", table_records(d)])


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8060)), debug=False)
