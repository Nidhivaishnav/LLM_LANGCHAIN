from __future__ import annotations

import re
from typing import Optional, Dict, Any, List

from langchain_core.prompts import ChatPromptTemplate

from .config import get_llm
from .weather_tool import get_current_weather, get_forecast_summary, get_seven_day_forecast

WEATHER_KEYWORDS = (
    "weather",
    "temperature",
    "temp",
    "rain",
    "snow",
    "humidity",
    "wind",
    "forecast",
    "sunny",
    "cloud",
    "storm",
    "umbrella",
    "hot",
    "cold",
)


def is_weather_query(text: str) -> bool:
    t = text.lower()
    return any(k in t for k in WEATHER_KEYWORDS)


def extract_city(text: str) -> Optional[str]:
    """Extract a plausible city token from a casual weather query.

    Handles patterns like:
    - "weather in Delhi"
    - "Delhi weather today"
    - "temperature at New York"
    - "forecast for San Francisco"
    """
    t = text.strip()
    # 1) Explicit prepositions: in/at/for <city>
    m = re.search(r"(?:\b(in|at|for)\b)\s+([A-Za-z][A-Za-z\s,]+)", t, flags=re.I)
    if m:
        candidate = m.group(2)
        candidate = re.sub(r"[\?\.!]+$", "", candidate).strip()
        # Remove trailing common words
        candidate = re.sub(r"\b(today|tomorrow|now|this week|weather|temperature|forecast)\b$", "", candidate, flags=re.I).strip()
        return candidate if candidate else None

    # 2) "<city> weather ..."
    m = re.search(r"^\s*([A-Za-z][A-Za-z\s,]+?)\s+(?:weather|temperature|forecast)\b", t, flags=re.I)
    if m:
        candidate = m.group(1)
        candidate = re.sub(r"[\?\.!]+$", "", candidate).strip()
        return candidate if candidate else None

    # 3) "weather ... in <city>" (broader)
    m = re.search(r"\b(?:weather|temperature|forecast)\b.*?\b(?:in|at|for)\b\s+([A-Za-z][A-Za-z\s,]+)", t, flags=re.I)
    if m:
        candidate = m.group(1)
        candidate = re.sub(r"[\?\.!]+$", "", candidate).strip()
        return candidate if candidate else None

    return None


def answer_query(
    user_query: str,
    location_hint: Optional[str] = None,
    units: str = "metric",
    hours: int = 24,
) -> str:
    """Answer any question; if it's about weather, use real weather data.

    - If weather-related or a location is provided, fetch current conditions and a short forecast.
    - Always let the LLM produce a conversational answer grounded in the tool output when present.
    """
    llm: Any = get_llm()

    used_weather = False
    weather_context: Dict = {}

    # Clamp forecast horizon to a reasonable range
    hours = max(3, min(72, int(hours)))

    city = location_hint or extract_city(user_query)

    if is_weather_query(user_query) or location_hint:
        if city:
            try:
                current = get_current_weather(city, units=units)
                forecast = get_forecast_summary(city, units=units, hours=hours)
                week = get_seven_day_forecast(city, units=units)
                weather_context = {
                    "current": current,
                    "forecast": forecast,
                    "week": week,
                    "units": units,
                    "hours": hours,
                }
                used_weather = True
            except Exception as exc:
                weather_context = {"error": str(exc), "city": city, "units": units}
                used_weather = True
        else:
            # No city specified, still mark as weather to nudge LLM to ask for it
            weather_context = {"note": "missing city", "units": units, "hours": hours}
            used_weather = True

    system_msg = (
        "You are a helpful weather and general knowledge assistant. "
        "Be concise, factual, and clear. When weather data is provided, cite concrete values and units."
    )

    human_template = (
        "User question: {question}\n"
        "{weather_section}"
        "Instructions:\n"
        "- If weather data is provided, ground the answer in it (numbers, conditions, units).\n"
        "- If the question is not about weather, ignore weather data.\n"
        "- If the location is missing for a weather question, ask a brief follow-up to get the city."
    )

    weather_str = f"Weather data context: {weather_context}\n" if used_weather else ""

    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", system_msg),
            ("human", human_template),
        ]
    )

    messages = prompt.format_messages(question=user_query, weather_section=weather_str)
    response = llm.invoke(messages)
    return response.content
