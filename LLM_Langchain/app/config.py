from __future__ import annotations

import os
import ast
from dotenv import load_dotenv, find_dotenv

# Load environment variables from .env and allow overrides
# Use find_dotenv so it works when run from different working directories
_env_path = find_dotenv(usecwd=True)
load_dotenv(_env_path, override=True)

# Common keys
OPENWEATHER_API_KEY: str | None = os.getenv("OPENWEATHER_API_KEY")

# Provider selection
LLM_PROVIDER: str = (os.getenv("LLM_PROVIDER", "openai") or "openai").lower()

# OpenAI config
OPENAI_API_KEY: str | None = os.getenv("OPENAI_API_KEY")
OPENAI_BASE_URL: str | None = os.getenv("OPENAI_BASE_URL")
OPENAI_MODEL: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

# Google Gemini config
GOOGLE_API_KEY: str | None = os.getenv("GOOGLE_API_KEY")
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-1.5-flash")


def get_llm(model: str | None = None, temperature: float = 0.2):
    """Return a chat LLM client based on env provider.

    Supported providers: 'openai' (default), 'gemini'.
    If Gemini is requested but unavailable (package/key), gracefully falls back to OpenAI when possible.
    """
    provider = LLM_PROVIDER
    gemini_error: Exception | None = None

    if provider == "gemini":
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI
            if not GOOGLE_API_KEY:
                raise ValueError("GOOGLE_API_KEY not set. Add it to your environment or .env file.")
            used_model = model or GEMINI_MODEL
            return ChatGoogleGenerativeAI(model=used_model, temperature=temperature, api_key=GOOGLE_API_KEY)
        except Exception as exc:  # fall back to OpenAI below
            gemini_error = exc

    # Fallback and default: OpenAI-compatible
    try:
        from langchain_openai import ChatOpenAI
    except Exception:
        ChatOpenAI = None  # type: ignore[assignment]

    # Development fallback LLM (no external API required)
    class SimpleDevLLM:
        def __init__(self, temperature: float = 0.2):
            self.temperature = temperature

        def _extract_last_content(self, messages) -> str:
            try:
                from langchain_core.messages import BaseMessage  # type: ignore
            except Exception:
                BaseMessage = object  # type: ignore
            if isinstance(messages, list) and messages:
                for item in reversed(messages):
                    content = getattr(item, "content", None)
                    if content:
                        return str(content)
                    if isinstance(item, dict) and "content" in item:
                        return str(item["content"])
            return str(messages)

        def _build_weather_reply(self, ctx: dict | None) -> str:
            if not ctx:
                return (
                    "I'm running in demo mode without LLM API keys. "
                    "Provide a city for weather, or set OPENAI_API_KEY / GOOGLE_API_KEY to enable full responses."
                )
            units = ctx.get("units", "metric")
            unit_symbol = "C" if units == "metric" else "F"
            hours = ctx.get("hours", 24)
            current = ctx.get("current") or {}
            forecast = ctx.get("forecast") or {}
            week = ctx.get("week") or []
            parts: list[str] = []
            city = current.get("city") or ""
            if current:
                parts.append(
                    f"{city}: {current.get('temperature')}°{unit_symbol}, feels {current.get('feels_like')}°{unit_symbol}, {current.get('conditions')}."
                )
            if forecast:
                min_t = forecast.get("min_temp")
                max_t = forecast.get("max_temp")
                if min_t is not None or max_t is not None:
                    parts.append(f"Next {hours}h: min {min_t}°{unit_symbol}, max {max_t}°{unit_symbol}.")
            if isinstance(week, list) and week:
                try:
                    snippet = "; ".join(
                        f"{d.get('date','')}: {d.get('min')}–{d.get('max')}°{unit_symbol}" for d in week[:3]
                    )
                    parts.append(f"Week: {snippet}.")
                except Exception:
                    pass
            return " ".join(p for p in parts if p) or (
                "Demo mode: weather context received but no details available."
            )

        def invoke(self, messages):
            text = self._extract_last_content(messages)
            ctx = None
            if "Weather data context:" in text:
                import re
                match = re.search(r"Weather data context:\s*(\{[\s\S]*\})", text)
                if match:
                    dict_text = match.group(1)
                    try:
                        ctx = ast.literal_eval(dict_text)
                    except Exception:
                        ctx = None
            content = self._build_weather_reply(ctx)
            class _Result:
                def __init__(self, content: str):
                    self.content = content
            return _Result(content)

    # Prefer OpenAI when properly configured
    if ChatOpenAI is not None and OPENAI_API_KEY:
        used_model = model or OPENAI_MODEL
        if OPENAI_BASE_URL:
            return ChatOpenAI(model=used_model, temperature=temperature, api_key=OPENAI_API_KEY, base_url=OPENAI_BASE_URL)
        return ChatOpenAI(model=used_model, temperature=temperature, api_key=OPENAI_API_KEY)

    # Otherwise return a local, no-API fallback so the app keeps working
    return SimpleDevLLM(temperature=temperature)
