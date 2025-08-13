from __future__ import annotations

import requests
from typing import Dict, List, Tuple, Optional
from datetime import datetime, timedelta

from .config import OPENWEATHER_API_KEY

# Optional import for monthly climate
try:
    from meteostat import Point, Monthly
except Exception:  # pragma: no cover
    Point = None  # type: ignore
    Monthly = None  # type: ignore

BASE_URL = "https://api.openweathermap.org/data/2.5"


def _require_key():
    if not OPENWEATHER_API_KEY:
        raise ValueError("OPENWEATHER_API_KEY not set. Add it to .env or environment.")


def get_current_weather(city: str, units: str = "metric") -> Dict:
    _require_key()
    params = {"q": city, "appid": OPENWEATHER_API_KEY, "units": units}
    response = requests.get(f"{BASE_URL}/weather", params=params, timeout=20)
    response.raise_for_status()
    data = response.json()

    coord = data.get("coord") or {}

    normalized = {
        "city": data.get("name"),
        "country": (data.get("sys") or {}).get("country"),
        "lat": coord.get("lat"),
        "lon": coord.get("lon"),
        "temperature": (data.get("main") or {}).get("temp"),
        "feels_like": (data.get("main") or {}).get("feels_like"),
        "humidity": (data.get("main") or {}).get("humidity"),
        "pressure": (data.get("main") or {}).get("pressure"),
        "wind_speed": (data.get("wind") or {}).get("speed"),
        "conditions": ", ".join(
            [w.get("description", "") for w in (data.get("weather") or [])]
        ).strip(", "),
        "icon": ((data.get("weather") or [{}])[0]).get("icon"),
    }
    return normalized


def get_forecast_summary(city: str, units: str = "metric", hours: int = 24) -> Dict:
    _require_key()
    params = {"q": city, "appid": OPENWEATHER_API_KEY, "units": units}
    response = requests.get(f"{BASE_URL}/forecast", params=params, timeout=20)
    response.raise_for_status()
    data = response.json()

    entries = data.get("list") or []  # 3-hour steps
    count = max(1, min(len(entries), hours // 3 if hours > 0 else 8))
    window = entries[:count]

    temps: List[float] = [e.get("main", {}).get("temp") for e in window if e.get("main")]
    min_temp = min(temps) if temps else None
    max_temp = max(temps) if temps else None

    rain_expected = any(
        (w.get("main", "").lower().find("rain") >= 0)
        or (w.get("description", "").lower().find("rain") >= 0)
        for e in window
        for w in (e.get("weather") or [])
    )

    # Hourly points (approx from 3-hour steps)
    hourly: List[Tuple[str, float]] = []
    hourly_details: List[Dict] = []
    for e in window:
        dt_txt = e.get("dt_txt")
        temp = (e.get("main") or {}).get("temp")
        pop = e.get("pop")  # probability of precipitation (0..1)
        wind_speed = (e.get("wind") or {}).get("speed")
        icon = ((e.get("weather") or [{}])[0]).get("icon")
        if dt_txt and temp is not None:
            label = dt_txt[-8:-3]  # HH:MM
            hourly.append((label, float(temp)))
            hourly_details.append(
                {
                    "time": label,
                    "temp": float(temp),
                    "precip_prob": None if pop is None else float(pop) * 100.0,
                    "wind_speed": None if wind_speed is None else float(wind_speed),
                    "icon": icon,
                }
            )

    return {
        "min_temp": min_temp,
        "max_temp": max_temp,
        "rain_expected": rain_expected,
        "hourly": hourly,
        "hourly_details": hourly_details,
    }


def get_daily_forecast(city: str, units: str = "metric", days: int = 5) -> List[Dict]:
    """Aggregate 3-hour forecast into daily min/max and condition.
    Returns up to days entries.
    """
    _require_key()
    params = {"q": city, "appid": OPENWEATHER_API_KEY, "units": units}
    response = requests.get(f"{BASE_URL}/forecast", params=params, timeout=20)
    response.raise_for_status()
    data = response.json()

    entries = data.get("list") or []
    bucket: Dict[str, Dict[str, object]] = {}
    for e in entries:
        dt_txt: str = e.get("dt_txt") or ""
        if not dt_txt:
            continue
        day = dt_txt.split(" ")[0]
        temp = (e.get("main") or {}).get("temp")
        if temp is None:
            continue
        weather_descs = [w.get("description", "") for w in (e.get("weather") or [])]
        bucket.setdefault(day, {"temps": [], "descs": []})
        bucket[day]["temps"].append(float(temp))  # type: ignore[index]
        bucket[day]["descs"].extend(weather_descs)  # type: ignore[index]

    results: List[Dict] = []
    for day, info in sorted(bucket.items())[: max(1, days)]:
        temps: List[float] = info["temps"]  # type: ignore[assignment]
        descs: List[str] = info["descs"]  # type: ignore[assignment]
        if not temps:
            continue
        # Pick the most frequent description
        mode_desc = max(set(descs), key=descs.count) if descs else ""
        results.append(
            {
                "date": day,
                "min": min(temps),
                "max": max(temps),
                "conditions": mode_desc,
            }
        )
    return results


def get_air_quality(lat: float, lon: float) -> Optional[Dict]:
    """Fetch AQI and pollutant components for given coordinates.
    Returns None if API not available for the coordinates.
    """
    _require_key()
    params = {"lat": lat, "lon": lon, "appid": OPENWEATHER_API_KEY}
    response = requests.get(f"{BASE_URL}/air_pollution", params=params, timeout=15)
    response.raise_for_status()
    data = response.json()
    items = (data.get("list") or [])
    if not items:
        return None
    item = items[0]
    comps = item.get("components") or {}
    return {
        "aqi": (item.get("main") or {}).get("aqi"),  # 1-5
        "pm2_5": comps.get("pm2_5"),
        "pm10": comps.get("pm10"),
        "o3": comps.get("o3"),
        "no2": comps.get("no2"),
        "so2": comps.get("so2"),
        "co": comps.get("co"),
    }


def get_seven_day_forecast(city: str, units: str = "metric") -> List[Dict]:
    """Return up to 7 days of daily min/max and conditions using One Call API.

    Falls back to the 5-day aggregate from the 3-hour forecast if One Call is unavailable.
    """
    _require_key()
    # Resolve coordinates via current weather to keep a single API key footprint
    current_info = get_current_weather(city, units=units)
    lat = current_info.get("lat")
    lon = current_info.get("lon")
    if lat is None or lon is None:
        # As a last resort, return the 5-day aggregate
        return get_daily_forecast(city, units=units, days=5)

    params = {
        "lat": lat,
        "lon": lon,
        "appid": OPENWEATHER_API_KEY,
        "units": units,
        "exclude": "current,minutely,hourly,alerts",
    }

    def _try_onecall(base: str) -> Optional[List[Dict]]:
        try:
            resp = requests.get(f"{base}/onecall", params=params, timeout=20)
            resp.raise_for_status()
            payload = resp.json() or {}
            daily = payload.get("daily") or []
            if not daily:
                return None
            results: List[Dict] = []
            for d in daily[:7]:
                dt_val = d.get("dt")
                try:
                    date_str = datetime.utcfromtimestamp(int(dt_val)).strftime("%Y-%m-%d") if dt_val else ""
                except Exception:
                    date_str = ""
                temp_obj = d.get("temp") or {}
                w0 = (d.get("weather") or [{}])[0]
                desc = w0.get("description", "")
                icon = w0.get("icon")
                results.append(
                    {
                        "date": date_str,
                        "min": temp_obj.get("min"),
                        "max": temp_obj.get("max"),
                        "conditions": desc,
                        "icon": icon,
                    }
                )
            return results
        except Exception:
            return None

    # Prefer One Call 3.0 and fallback to 2.5 if not enabled on the account
    for base in ("https://api.openweathermap.org/data/3.0", "https://api.openweathermap.org/data/2.5"):
        parsed = _try_onecall(base)
        if parsed:
            return parsed

    # Fallback: aggregate 5-day forecast into daily buckets
    return get_daily_forecast(city, units=units, days=5)


def get_monthly_climate(lat: float, lon: float) -> List[Dict]:
    """Return last ~12 months of average temperature and precipitation using Meteostat.
    If Meteostat is unavailable, return empty list.
    """
    if Point is None or Monthly is None:
        return []
    point = Point(lat, lon)
    end = datetime.utcnow()
    start = end - timedelta(days=365)
    try:
        df = Monthly(point, start, end).fetch()
    except Exception:
        return []
    results: List[Dict] = []
    if df is None or df.empty:
        return results
    for idx, row in df.iterrows():
        # idx is Timestamp
        month_str = idx.strftime("%Y-%m")
        results.append(
            {
                "month": month_str,
                "tavg": None if pd_is_na(row.get("tavg")) else float(row.get("tavg")),
                "prcp": None if pd_is_na(row.get("prcp")) else float(row.get("prcp")),
            }
        )
    return results


def pd_is_na(val) -> bool:
    try:
        import pandas as pd  # local import
        return pd.isna(val)
    except Exception:
        return val is None


def detect_city_from_ip(timeout: int = 6) -> Optional[str]:
    """Best-effort city detection from public IP.

    Tries a couple of free geolocation endpoints without requiring keys.
    Returns a city name or None if detection fails.
    """
    try:
        r = requests.get("https://ipapi.co/json/", timeout=timeout)
        if r.ok:
            city = (r.json() or {}).get("city")
            if city:
                return str(city)
    except Exception:
        pass
    try:
        r = requests.get("http://ip-api.com/json", timeout=timeout)
        if r.ok:
            city = (r.json() or {}).get("city")
            if city:
                return str(city)
    except Exception:
        pass
    return None
