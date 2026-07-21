"""Streamlit GUI for the PDGA Tournament Tracker (v1, sanctioned events only).

Run locally:   streamlit run app.py
Deploy:        push to GitHub, then point Streamlit Community Cloud at app.py.

This file stays thin: all data logic lives in the `pdga_tracker` package. The
only responsibilities here are collecting input, driving the fetch with a
progress bar and caching, and rendering the table.
"""

from __future__ import annotations

import time
from datetime import date

import pandas as pd
import streamlit as st

from pdga_tracker.aggregate import aggregate, build_table, collect_errors
from pdga_tracker.fetch_pdga import fetch_player
from pdga_tracker.inputs import parse_player_numbers

CACHE_TTL_SECONDS = 6 * 3600  # profiles refetch at most every 6 hours
POLITE_DELAY_SECONDS = 0.5  # spacing between live PDGA requests

# Columns shown in the lean v1 table (location/tier live on event pages and are
# intentionally out of scope for v1).
DISPLAY_COLUMNS = ["When", "Date", "Tournament", "# Players", "Players", "URL"]

st.set_page_config(page_title="PDGA Tournament Tracker", page_icon="🥏", layout="wide")


@st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
def cached_fetch_player(number: int):
    """Fetch one player's upcoming events, cached for the TTL.

    The polite delay lives here so it only costs time on a real network fetch
    (cache miss), never on a cache hit.
    """
    result = fetch_player(number)
    time.sleep(POLITE_DELAY_SECONDS)
    return result


def run_fetch(numbers):
    """Fetch all players with a progress bar; returns list[PlayerResult]."""
    results = []
    progress = st.progress(0.0, text="Starting…")
    for i, number in enumerate(numbers, start=1):
        results.append(cached_fetch_player(number))
        progress.progress(i / len(numbers), text=f"Fetched {i} of {len(numbers)} players")
    progress.empty()
    return results


# --------------------------------------------------------------------------- #
# Sidebar: input
# --------------------------------------------------------------------------- #
st.sidebar.header("Players")
st.sidebar.caption("Paste PDGA numbers (one per line, or comma/space separated).")

pasted = st.sidebar.text_area("PDGA numbers", height=220, placeholder="27523\n75892\n51739")

uploaded = st.sidebar.file_uploader("…or upload a .txt / .csv", type=["txt", "csv"])
if uploaded is not None:
    file_text = uploaded.getvalue().decode("utf-8", errors="ignore")
    pasted = (pasted + "\n" + file_text).strip()

horizon = st.sidebar.slider(
    "Show events within the next … days", min_value=14, max_value=365, value=365, step=7
)

col_a, col_b = st.sidebar.columns(2)
go = col_a.button("Find tournaments", type="primary", use_container_width=True)
if col_b.button("Clear cache", use_container_width=True):
    st.cache_data.clear()
    st.sidebar.success("Cache cleared — next search refetches.")


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
st.title("🥏 PDGA Tournament Tracker")
st.caption(
    "Upcoming PDGA-sanctioned tournaments for a group of players, soonest first. "
    "Unsanctioned (Disc Golf Scene) events are planned for a future version."
)

if go:
    numbers = parse_player_numbers(pasted)
    if not numbers:
        st.warning("No PDGA numbers found. Paste some numbers in the sidebar first.")
        st.stop()

    st.session_state["numbers"] = numbers
    st.session_state["results"] = run_fetch(numbers)
    st.session_state["fetched_on"] = date.today()

results = st.session_state.get("results")

if not results:
    st.info("Enter PDGA numbers in the sidebar and press **Find tournaments** to begin.")
    st.stop()

today = st.session_state.get("fetched_on", date.today())
numbers = st.session_state.get("numbers", [])
errors = collect_errors(results)
tournaments = aggregate(results, today=today)

# Apply the date-horizon filter (keep undated/ongoing regardless).
def _within_horizon(t):
    if t.start_date is None:
        return True
    return (t.start_date - today).days <= horizon


tournaments = [t for t in tournaments if _within_horizon(t)]

loaded = len(numbers) - len(errors)
m1, m2, m3 = st.columns(3)
m1.metric("Players loaded", f"{loaded} / {len(numbers)}")
m2.metric("Upcoming tournaments", len(tournaments))
m3.metric("As of", today.strftime("%b %d, %Y"))

if tournaments:
    rows = build_table(tournaments, today=today)
    df = pd.DataFrame(rows)[DISPLAY_COLUMNS]
    st.dataframe(
        df,
        hide_index=True,
        use_container_width=True,
        column_config={
            "URL": st.column_config.LinkColumn("Event", display_text="Open ↗"),
            "Players": st.column_config.TextColumn("Players", width="large"),
            "# Players": st.column_config.NumberColumn("#", width="small"),
        },
    )
    st.download_button(
        "Download as CSV",
        df.to_csv(index=False).encode("utf-8"),
        file_name=f"pdga_tournaments_{today.isoformat()}.csv",
        mime="text/csv",
    )
else:
    st.info("No upcoming tournaments found for these players in the selected window.")

if errors:
    with st.expander(f"⚠️ {len(errors)} player(s) could not be loaded"):
        for e in errors:
            st.write(f"**#{e.player.number}** — {e.error}")

with st.expander("🔧 Diagnostics (per-player fetch details)"):
    st.caption(
        "If the table is empty, this shows why: HTTP status, whether the page "
        "was fetched, whether the 'Upcoming Events' section was located, and how "
        "many events were parsed for each player."
    )
    diag = []
    for r in results:
        d = r.debug or {}
        diag.append(
            {
                "PDGA #": r.player.number,
                "Name": r.player.name or "—",
                "OK": r.ok,
                "HTTP": d.get("http_status", ""),
                "HTML bytes": d.get("html_len", ""),
                "Section found": d.get("label_found", ""),
                "Fallback": d.get("fallback_used", ""),
                "Events": d.get("parsed_events", "" if not r.ok else 0),
                "Error": r.error or "",
            }
        )
    st.dataframe(pd.DataFrame(diag), hide_index=True, use_container_width=True)
