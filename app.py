import base64
import re
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path

import altair as alt  # installed with Streamlit
import pandas as pd
import streamlit as st

CSV_PATH = "data/dishes.csv"
DB_PATH = "data/ratings.db"
IMAGE_DIR = Path("images")
TEXT_COLUMNS = ["dish", "vendor", "area", "cuisine"]
NUMBER_COLUMNS = ["price_aed", "mentions", "views", "weekly_growth_pct"]
RISING_FAST_PCT = 25
MIN_VOTES = 3  # votes needed before a dish gets a verdict
LIKED_PCT = 70  # this % thumbs up or more = people like it
DISLIKED_PCT = 50  # below this % thumbs up = people don't
WORTH_IT, OVERHYPED, HIDDEN_GEM = "🔥 Worth the hype", "😬 Overhyped", "💎 Hidden gem"
GREEN = "#22C55E"

CSS = """
<style>
h1 { font-weight: 900 !important; font-size: clamp(2.6rem, 6vw, 4.2rem) !important; letter-spacing: -0.02em;
     background: linear-gradient(90deg, #4ADE80, #16A34A);
     -webkit-background-clip: text; background-clip: text; color: transparent !important; }
/* Same photo shape everywhere */
[data-testid="stImage"] img { aspect-ratio: 4 / 3; object-fit: cover; width: 100%; }
/* Dish cards glow green on hover */
[class*="st-key-card-"] { background: #0D140F; transition: border-color .2s, box-shadow .2s; }
[class*="st-key-card-"]:hover { border-color: #22C55E !important; box-shadow: 0 0 22px rgba(34, 197, 94, .25); }
/* Line up the card buttons, and keep text readable on green */
[class*="st-key-details-"] { margin-top: auto; }
[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primary"] p { color: #052E16 !important; font-weight: 600; }
</style>
"""


def load_dishes():
    """Read the CSV, stopping with a clear message if something is wrong."""
    try:
        df = pd.read_csv(CSV_PATH)
    except (FileNotFoundError, pd.errors.EmptyDataError, pd.errors.ParserError, UnicodeDecodeError):
        st.error(f"Could not read {CSV_PATH}. Check that it exists and is a valid CSV.")
        st.stop()

    missing = [c for c in TEXT_COLUMNS + NUMBER_COLUMNS if c not in df.columns]
    if missing:
        st.error(f"{CSV_PATH} is missing these columns: {', '.join(missing)}")
        st.stop()

    df[NUMBER_COLUMNS] = df[NUMBER_COLUMNS].apply(pd.to_numeric, errors="coerce")
    bad_rows = df[df[TEXT_COLUMNS + NUMBER_COLUMNS].isna().any(axis=1)]
    if len(bad_rows) > 0:
        rows = ", ".join(str(i + 2) for i in bad_rows.index)  # +2: header row, 0-based index
        st.error(f"{CSV_PATH} has blank or non-numeric values in these rows: {rows}")
        st.stop()
    return df


def scale(column):
    """Scale a column to 0-100 between its min and max."""
    spread = column.max() - column.min()
    if spread == 0:
        return column * 0.0
    return (column - column.min()) / spread * 100


def add_scores(df):
    df["mentions_pts"] = 0.4 * scale(df["mentions"])
    df["views_pts"] = 0.3 * scale(df["views"])
    df["growth_pts"] = 0.3 * scale(df["weekly_growth_pct"])
    df["score"] = df["mentions_pts"] + df["views_pts"] + df["growth_pts"]
    df["tag"] = df["weekly_growth_pct"].ge(RISING_FAST_PCT).map({True: "🚀 Rising fast", False: ""})
    return df


def run_sql(sql, params=()):
    """Run one query on the ratings database, creating it on first use."""
    with closing(sqlite3.connect(DB_PATH)) as db, db:
        # The primary key allows one vote per visitor for each dish at a vendor
        db.execute(
            "CREATE TABLE IF NOT EXISTS votes (dish TEXT, vendor TEXT, voter TEXT, "
            "thumbs_up INTEGER, PRIMARY KEY (dish, vendor, voter))"
        )
        return db.execute(sql, params).fetchall()


def save_vote(dish, vendor, thumbs_up):
    """Save a vote, replacing this visitor's earlier one for the same dish."""
    # A visitor is one browser session: refreshing the page starts a new one
    voter = st.session_state.setdefault("voter", uuid.uuid4().hex)
    run_sql("INSERT OR REPLACE INTO votes VALUES (?, ?, ?, ?)", (dish, vendor, voter, int(thumbs_up)))


def add_votes(df):
    totals = run_sql("SELECT dish, vendor, SUM(thumbs_up), COUNT(*) FROM votes GROUP BY dish, vendor")
    totals = pd.DataFrame(totals, columns=["dish", "vendor", "ups", "votes"])
    df = df.merge(totals.astype({"dish": object, "vendor": object}), on=["dish", "vendor"], how="left")
    df["ups"] = pd.to_numeric(df["ups"]).fillna(0).astype(int)
    df["votes"] = pd.to_numeric(df["votes"]).fillna(0).astype(int)
    df["verdict"] = df.apply(get_verdict, axis=1, median_score=df["score"].median())
    df["thumbs"] = df.apply(thumbs_text, axis=1)
    return df


def get_verdict(row, median_score):
    """Compare the hype (virality score) with what people who tried it think."""
    if row["votes"] < MIN_VOTES:
        return ""
    liked_pct = row["ups"] / row["votes"] * 100
    viral = row["score"] >= median_score
    if liked_pct >= LIKED_PCT:
        return WORTH_IT if viral else HIDDEN_GEM
    if liked_pct < DISLIKED_PCT and viral:
        return OVERHYPED
    return ""


def thumbs_text(row):
    return f"👍 {row['ups']}  👎 {row['votes'] - row['ups']}" if row["votes"] else "No votes yet"


def image_path(dish):
    """Find a dish's photo by name: 'Hummus Fries' -> images/hummus-fries.jpg"""
    path = IMAGE_DIR / (re.sub(r"[^a-z0-9]+", "-", dish.lower()).strip("-") + ".jpg")
    return path if path.exists() else None


def image_data(dish):
    """The photo as text, which is what the table's image column needs."""
    path = image_path(dish)
    return "data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode() if path else None


def show_photo(dish):
    path = image_path(dish)
    if path:
        st.image(str(path), width="stretch")
    else:
        st.caption("📷 Photo coming soon")


def show_vote_buttons(row):
    st.markdown(f"**Hype or nope?** {row['thumbs']} {row['verdict']}")
    up_column, down_column = st.columns(2)
    up = up_column.button("👍 Thumbs up", key="vote-up", width="stretch")
    down = down_column.button("👎 Thumbs down", key="vote-down", width="stretch")
    if up or down:
        save_vote(row["dish"], row["vendor"], up)
        st.session_state["message"] = f"Thanks! Your {'👍' if up else '👎'} for {row['dish']} is in."
        st.rerun()


@st.dialog("Dish details")
def show_details(row):
    show_photo(row["dish"])
    st.subheader(row["dish"])
    st.markdown(f"**{row['vendor']}** · 📍 {row['area']} · {row['cuisine']}")
    if row["tag"]:
        st.badge(row["tag"], color="green")
    a, b, c = st.columns(3)
    a.metric("Score", f"{row['score']:.0f}")
    b.metric("Price", f"AED {row['price_aed']:.0f}")
    c.metric("Growth", f"{row['weekly_growth_pct']:+.0f}%")
    show_vote_buttons(row)
    st.markdown("**Where the score comes from**")
    parts = [
        (f"{row['mentions']:,.0f} mentions", row["mentions_pts"], 40),
        (f"{row['views']:,.0f} views", row["views_pts"], 30),
        ("Weekly growth", row["growth_pts"], 30),
    ]
    for label, points, most in parts:
        st.progress(min(points / most, 1.0), text=f"{label}: {points:.0f} of {most} points")


def show_card(row):
    medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(row["rank"], f"#{row['rank']}")
    with st.container(border=True, height="stretch", key=f"card-{row['rank']}"):
        show_photo(row["dish"])
        st.markdown(f"##### {medal} {row['dish']}")
        st.caption(f"{row['vendor']} · 📍 {row['area']} · AED {row['price_aed']:.0f}")
        st.markdown(f"Virality score: :green[**{row['score']:.0f}**]")
        st.caption(row["thumbs"])
        for badge in [row["verdict"], row["tag"]]:
            if badge:
                st.badge(badge, color="red" if badge == OVERHYPED else "green")
        if st.button("😋 Hype or nope?", key=f"details-{row['rank']}", width="stretch"):
            show_details(row)


def show_cards(rows, per_row):
    for start in range(0, len(rows), per_row):
        for column, (_, row) in zip(st.columns(per_row), rows.iloc[start:start + per_row].iterrows()):
            with column:
                show_card(row)


st.set_page_config(page_title="Dubai Viral Foods", page_icon="🔥", layout="wide")
st.markdown(CSS, unsafe_allow_html=True)
st.title("Dubai Viral Foods", anchor=False, text_alignment="center")
st.markdown("Marhaba! 👋 Hungry? Here's what Dubai can't stop eating right now.", text_alignment="center")

# Score every dish before filtering, so filters never change a dish's score
dishes = add_votes(add_scores(load_dishes()))

# Show the thank-you message left by a vote just before the page refreshed
if "message" in st.session_state:
    st.toast(st.session_state.pop("message"), icon="✅")

col1, col2, col3, col4 = st.columns([3, 3, 3, 2], vertical_alignment="bottom")
areas = col1.multiselect("📍 Area", sorted(dishes["area"].unique()), placeholder="All areas")
cuisines = col2.multiselect("🍽️ Cuisine", sorted(dishes["cuisine"].unique()), placeholder="All cuisines")
verdicts = col3.multiselect("⚖️ Verdict", [WORTH_IT, HIDDEN_GEM, OVERHYPED], placeholder="All verdicts")
rising_only = col4.toggle("🚀 Rising fast only")

results = dishes
if areas:
    results = results[results["area"].isin(areas)]
if cuisines:
    results = results[results["cuisine"].isin(cuisines)]
if verdicts:
    results = results[results["verdict"].isin(verdicts)]
if rising_only:
    results = results[results["tag"] != ""]

if results.empty:
    st.info("No dishes match those filters. Try changing or clearing one.")
    st.stop()

top = results.sort_values("score", ascending=False).head(10).reset_index(drop=True)
top["rank"] = top.index + 1
top["photo"] = top["dish"].map(image_data)
top["trend"] = top["tag"].str[:1]  # just the rocket, to keep the table narrow

heading, surprise = st.columns([4, 1], vertical_alignment="bottom")
heading.subheader("🏆 Most viral right now")
if surprise.button("🎲 Surprise me", type="primary", width="stretch"):
    show_details(top.sample(1).iloc[0])
show_cards(top.head(3), per_row=3)

if len(top) > 3:
    with st.expander("**🍴 More viral dishes**", expanded=True):
        show_cards(top.iloc[3:], per_row=4)

with st.expander(f"**📋 Top {len(top)} table**", expanded=True):
    st.dataframe(
        top[["rank", "photo", "dish", "vendor", "area", "cuisine", "price_aed", "score", "thumbs", "verdict", "trend", "weekly_growth_pct", "mentions", "views"]],
        hide_index=True,
        width="stretch",
        height="content",
        row_height=56,
        column_config={
            "rank": st.column_config.NumberColumn("#", width=40),
            "photo": st.column_config.ImageColumn("Photo", width=70),
            "dish": "Dish",
            "vendor": "Vendor",
            "area": "Area",
            "cuisine": "Cuisine",
            "price_aed": st.column_config.NumberColumn("Price", format="AED %d"),
            "score": st.column_config.ProgressColumn(
                "Score", format="%.0f", min_value=0, max_value=100, width=100,
                help="40% mentions + 30% views + 30% weekly growth",
            ),
            "thumbs": "Thumbs",
            "verdict": st.column_config.TextColumn("Verdict", width=140),
            "trend": st.column_config.TextColumn("Trend", width=55, help=f"🚀 = growing {RISING_FAST_PCT}% or more a week"),
            "weekly_growth_pct": st.column_config.NumberColumn("Growth", help="Change in the last week", format="%+d%%"),
            "mentions": st.column_config.NumberColumn("Mentions (30d)", help="Last 30 days", format="localized"),
            "views": st.column_config.NumberColumn("Views (30d)", help="Last 30 days", format="compact"),
        },
    )

with st.expander("**📊 Virality score by dish**", expanded=True):
    chart_data = top.drop(columns="photo")  # keep the photos out of the chart
    chart_data["label"] = top["rank"].astype(str) + ". " + top["dish"] + " – " + top["vendor"]
    base = alt.Chart(chart_data).encode(
        x=alt.X("score", title="Virality score (0–100)", scale=alt.Scale(domain=[0, 100]), axis=alt.Axis(tickCount=5)),
        y=alt.Y("label", title=None, sort=chart_data["label"].tolist(), axis=alt.Axis(labelLimit=320)),
        tooltip=[
            alt.Tooltip("dish", title="Dish"),
            alt.Tooltip("vendor", title="Vendor"),
            alt.Tooltip("area", title="Area"),
            alt.Tooltip("score", title="Score", format=".0f"),
        ],
    )
    bars = base.mark_bar(color=GREEN, size=20, cornerRadiusEnd=4)
    numbers = base.mark_text(align="left", dx=6, color="#A7B8AD").encode(text=alt.Text("score", format=".0f"))
    st.altair_chart((bars + numbers).properties(height=alt.Step(34)), width="stretch")

with st.expander("**ℹ️ How the score works**"):
    st.markdown(
        "Each dish scores 0–100: **40% mentions**, **30% views** and **30% weekly growth**. "
        f"🚀 marks dishes growing {RISING_FAST_PCT}% or more a week."
    )
    st.markdown(
        f"Verdicts compare that hype with thumbs, once a dish has {MIN_VOTES} votes:\n"
        f"- **{WORTH_IT}**: virality in the top half, and {LIKED_PCT}% or more thumbs up\n"
        f"- **{OVERHYPED}**: virality in the top half, but under {DISLIKED_PCT}% thumbs up\n"
        f"- **{HIDDEN_GEM}**: virality in the bottom half, but {LIKED_PCT}% or more thumbs up"
    )
