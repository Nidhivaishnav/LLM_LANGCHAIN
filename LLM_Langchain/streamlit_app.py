from __future__ import annotations

import streamlit as st
from dotenv import load_dotenv, find_dotenv
import pandas as pd
import altair as alt

from app.llm_chain import answer_query
from app.weather_tool import get_current_weather, get_forecast_summary, get_seven_day_forecast, detect_city_from_ip

load_dotenv(find_dotenv(), override=True)

st.set_page_config(page_title="Weather Chatbot", page_icon="", layout="wide")


def _inject_color_theme(sidebar_bg: str | None = None):
    sidebar_bg = sidebar_bg or "linear-gradient(180deg, #4338ca 0%, #14b8a6 100%)"
    css = """
        <style>
        .stApp {
            background:
              radial-gradient(1000px 800px at 8% 10%, #e3f2fd 0%, transparent 40%),
              radial-gradient(800px 600px at 92% 15%, #fff0f6 0%, transparent 35%),
              linear-gradient(135deg, #f8fbff 0%, #fff 60%);
        }
        [data-testid="stSidebar"] {
            background: __SIDEBAR_BG__;
        }
        [data-testid="stSidebar"] * { color: #f0f9ff !important; }

        /* Dark inputs in sidebar for better contrast */
        [data-testid="stSidebar"] input,
        [data-testid="stSidebar"] textarea,
        [data-testid="stSidebar"] div[role="combobox"] {
            background: #0f172a !important; /* slate-900 */
            color: #e2e8f0 !important;      /* slate-200 */
            border: 1px solid rgba(148,163,184,0.35) !important; /* slate-400/35 */
            border-radius: 10px !important;
        }
        [data-testid="stSidebar"] input::placeholder { color: #94a3b8 !important; }
        /* Dropdown menu panel (BaseWeb) */
        [data-baseweb="menu"],
        div[role="listbox"] {
            background: #0b1220 !important;
            color: #e2e8f0 !important;
        }

        /* Pretty metrics */
        div[data-testid="stMetric"]{
            background: linear-gradient(135deg, #ffe8cc, #fffaf2);
            border-radius: 14px;
            padding: 12px 14px;
            box-shadow: 0 6px 18px rgba(255, 159, 67, 0.25);
        }

        /* Tabs styling */
        div[role="tablist"] > div[role="tab"]{
            border-radius: 999px;
            padding: 8px 14px;
            margin-right: 8px;
        }
        div[role="tablist"] > div[aria-selected="true"]{
            background: linear-gradient(90deg, #6c5ce7, #00b894);
            color: white;
        }

        /* Big temperature text */
        .big-temp{ font-size: 52px; font-weight: 800; line-height: 1; background: linear-gradient(90deg,#6c5ce7,#00b894); -webkit-background-clip:text; -webkit-text-fill-color: transparent; }
        .pill{ display:inline-block; padding: 2px 10px; border-radius:999px; background: rgba(108,92,231,.15); color:#4a3fdc; font-size: 13px; }

        /* 7-day day cards */
        .day-card{ border-radius: 16px; padding: 10px; text-align:center; background: linear-gradient(135deg, #e7f5ff, #fff); box-shadow: 0 10px 24px rgba(0,0,0,0.06); }
        .day-card h4{ margin: 0 0 6px 0; font-weight: 700; }
        .day-card .t{ font-weight: 700; }
        </style>
    """
    st.markdown(css.replace("__SIDEBAR_BG__", sidebar_bg), unsafe_allow_html=True)

_inject_color_theme()

st.title(" Weather Chatbot")
st.caption("Ask about weather or anything else. For weather, provide a city for best results.")

if "messages" not in st.session_state:
    st.session_state["messages"] = []
if "auto_city" not in st.session_state:
    st.session_state["auto_city"] = None

with st.sidebar:
    st.header("Options")
    # Fixed sidebar theme; remove appearance controls
    _inject_color_theme()
    guessed = st.session_state.get("auto_city")
    location = st.text_input("Location (city)", value=guessed or "")
    units = "metric"  # fixed units; removed Units selector
    hours = st.slider("Forecast horizon (hours)", min_value=3, max_value=72, step=3, value=24)
    show_week = st.toggle("Show 7-day forecast", value=True)


   
# Simple metrics + hourly chart
if not location:
    # Try to guess a city once per session
    if st.session_state.get("auto_city") is None:
        with st.spinner("Detecting your city..."):
            auto = detect_city_from_ip() or ""
            st.session_state["auto_city"] = auto
            # Nudge the assistant to answer using the detected city (without user typing)
            if auto:
                st.session_state["messages"].append({"role": "user", "content": f"weather in {auto}"})
        location = st.session_state["auto_city"]

if location:
    try:
        current = get_current_weather(location, units=units)
        forecast = get_forecast_summary(location, units=units, hours=hours)

        unit_symbol = "C" if units == "metric" else "F"
        wind_unit = "m/s" if units == "metric" else "mph"

        header_left, header_right = st.columns([2, 3])
        with header_left:
            temp_val = current.get("temperature")
            icon = current.get("icon")
            city_name = current.get("city") or location
            country = current.get("country") or ""
            if icon:
                st.image(f"https://openweathermap.org/img/wn/{icon}@2x.png", width=72)
            if temp_val is not None:
                try:
                    temp_disp = f"{int(round(float(temp_val)))}°{unit_symbol}"
                except Exception:
                    temp_disp = f"{temp_val}°{unit_symbol}"
                st.markdown(f"<div class='big-temp'>{temp_disp}</div>", unsafe_allow_html=True)
            cond = current.get("conditions")
            loc_str = f"{city_name}{', ' + country if country else ''}"
            if cond:
                st.markdown(f"<span class='pill'>{cond.title()}</span>  {loc_str}", unsafe_allow_html=True)
            else:
                st.caption(loc_str)
        with header_right:
            m1, m2, m3 = st.columns(3)
            m1.metric("Feels like", f"{current.get('feels_like')} {unit_symbol}")
            m2.metric("Humidity", f"{current.get('humidity')} %")
            m3.metric("Wind", f"{current.get('wind_speed')} {wind_unit}")

        hourly = forecast.get("hourly") or []
        hourly_details = forecast.get("hourly_details") or []
        if hourly or hourly_details:
            tabs = st.tabs(["Temperature", "Precipitation", "Wind"])
            with tabs[0]:
                if hourly:
                    df = pd.DataFrame({"time": [t for t, _ in hourly], "temp": [v for _, v in hourly]})
                    chart = (
                        alt.Chart(df)
                        .mark_line(point=True)
                        .encode(x=alt.X("time", title="Time"), y=alt.Y("temp", title=f"Temperature ({unit_symbol})"))
                        .properties(height=220)
                    )
                    st.altair_chart(chart, use_container_width=True)
                else:
                    st.caption("No temperature data available.")
            with tabs[1]:
                if hourly_details:
                    dfh = pd.DataFrame(hourly_details)
                    if "precip_prob" in dfh.columns and dfh["precip_prob"].notna().any():
                        chart2 = (
                            alt.Chart(dfh)
                            .mark_bar()
                            .encode(x=alt.X("time", title="Time"), y=alt.Y("precip_prob:Q", title="Precipitation (%)"))
                            .properties(height=220)
                        )
                        st.altair_chart(chart2, use_container_width=True)
                    else:
                        st.caption("No precipitation data available.")
                else:
                    st.caption("No precipitation data available.")
            with tabs[2]:
                if hourly_details:
                    dfh = pd.DataFrame(hourly_details)
                    if "wind_speed" in dfh.columns and dfh["wind_speed"].notna().any():
                        chart3 = (
                            alt.Chart(dfh)
                            .mark_line(point=True)
                            .encode(x=alt.X("time", title="Time"), y=alt.Y("wind_speed:Q", title=f"Wind ({wind_unit})"))
                            .properties(height=220)
                        )
                        st.altair_chart(chart3, use_container_width=True)
                    else:
                        st.caption("No wind data available.")
                else:
                    st.caption("No wind data available.")

        if show_week:
            try:
                daily7 = get_seven_day_forecast(location, units=units)
            except Exception as _exc:
                daily7 = []
            if daily7:
                st.markdown("### 7-day forecast")
                df7 = pd.DataFrame(daily7)
                # Top row of compact day cards with icon + min/max like Google box
                cols = st.columns(len(df7))
                for idx, row in enumerate(df7.itertuples(index=False)):
                    with cols[idx]:
                        day_label = row.date
                        if isinstance(day_label, str) and len(day_label) == 10:
                            # Convert YYYY-MM-DD to weekday short
                            try:
                                day_label = pd.to_datetime(day_label).strftime("%a")
                            except Exception:
                                pass
                        st.markdown(f"<div class='day-card'><h4>{day_label}</h4>", unsafe_allow_html=True)
                        if getattr(row, "icon", None):
                            st.image(f"https://openweathermap.org/img/wn/{row.icon}@2x.png", width=48)
                        st.markdown(f"<div class='t'>{row.max:.0f}{unit_symbol} / {row.min:.0f}{unit_symbol}</div>", unsafe_allow_html=True)
                        if getattr(row, "conditions", None):
                            st.caption(str(row.conditions).title())
                        st.markdown("</div>", unsafe_allow_html=True)

                st.divider()
                st.dataframe(df7, hide_index=True, use_container_width=True)
                if {"date", "min", "max"}.issubset(df7.columns):
                    chart7 = (
                        alt.Chart(df7)
                        .transform_fold(["min", "max"], as_=["kind", "temp"])
                        .mark_line(point=True)
                        .encode(
                            x=alt.X("date:N", title="Date"),
                            y=alt.Y("temp:Q", title=f"Temperature ({unit_symbol})"),
                            color="kind:N",
                        )
                        .properties(height=260)
                    )
                    st.altair_chart(chart7, use_container_width=True)
    except Exception as exc:
        st.warning(f"Weather data unavailable: {exc}")

st.subheader("Assistant")
for message in st.session_state["messages"]:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

user_input = st.chat_input("Type your question...")
if user_input:
    st.session_state["messages"].append({"role": "user", "content": user_input})
    with st.chat_message("user"):
        st.markdown(user_input)

    with st.chat_message("assistant"):
        with st.spinner("Thinking..."):
            try:
                answer = answer_query(
                    user_query=user_input,
                    location_hint=location or None,
                    units=units,
                    hours=hours,
                )
            except Exception as exc:
                answer = f"Error: {exc}"
            st.markdown(answer)
            st.session_state["messages"].append({"role": "assistant", "content": answer})
