"""
weather_control.py — Live spoken weather for ORION MK2
────────────────────────────────────────────────────────
Uses Open-Meteo (free, no API key) + Open-Meteo Geocoding API.
pip install requests
────────────────────────────────────────────────────────
"""

import datetime
import requests

# ── WMO weather code → human description ─────────────────
_WMO_CODES = {
    0:  "clear skies",
    1:  "mainly clear",
    2:  "partly cloudy",
    3:  "overcast",
    45: "foggy",
    48: "icy fog",
    51: "light drizzle",
    53: "moderate drizzle",
    55: "heavy drizzle",
    61: "light rain",
    63: "moderate rain",
    65: "heavy rain",
    71: "light snow",
    73: "moderate snow",
    75: "heavy snow",
    77: "snow grains",
    80: "light showers",
    81: "moderate showers",
    82: "violent showers",
    85: "light snow showers",
    86: "heavy snow showers",
    95: "thunderstorms",
    96: "thunderstorms with hail",
    99: "severe thunderstorms with heavy hail",
}


# Countries treated as "home" — a place here wins over a bigger namesake
# abroad, as long as it isn't tiny by comparison (so "Washington" is
# still Washington DC, but "Newport" is the Welsh one).
HOME_COUNTRIES = ("GB", "IM", "JE", "GG")
HOME_MIN_SHARE = 0.2      # home place needs >= 20% of the top result's population


def find_place(city: str) -> dict:
    """
    Look up a place. Returns {lat, lon, name, display, country_code, timezone}.
    `display` adds the country when it isn't the UK, so a wrong guess is
    obvious when Orion says it ("Man, Ivory Coast").
    Raises WeatherError if not found.
    """
    try:
        r = requests.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": 10, "language": "en", "format": "json"},
            timeout=5,
        )
        r.raise_for_status()
        results = r.json().get("results")
    except requests.RequestException as e:
        raise WeatherError(f"Geocoding request failed: {e}") from e
    if not results:
        raise WeatherError(f"Could not find a location called '{city}'.")

    top  = results[0]
    pick = top
    if top.get("country_code") not in HOME_COUNTRIES:
        top_pop = top.get("population") or 0
        for place in results[1:5]:
            if place.get("country_code") in HOME_COUNTRIES:
                if not top_pop or (place.get("population") or 0) >= top_pop * HOME_MIN_SHARE:
                    pick = place
                break

    name = pick.get("name", city)
    home = pick.get("country_code") in HOME_COUNTRIES
    return {
        "lat":          pick["latitude"],
        "lon":          pick["longitude"],
        "name":         name,
        "display":      name if home or not pick.get("country") else f"{name}, {pick['country']}",
        "country_code": pick.get("country_code", ""),
        "timezone":     pick.get("timezone", "Europe/London"),
    }


def _geocode(city: str) -> tuple[float, float, str]:
    """(latitude, longitude, display_name) — kept for the existing callers."""
    p = find_place(city)
    return p["lat"], p["lon"], p["display"]


def get_weather(city: str = "Birmingham") -> dict:
    """
    Fetch current weather for a city.
    Returns a dict with temperature, feels_like, condition, wind_speed, humidity.
    """
    try:
        lat, lon, display_name = _geocode(city)

        r = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude":               lat,
                "longitude":              lon,
                "current":                [
                    "temperature_2m",
                    "apparent_temperature",
                    "weathercode",
                    "windspeed_10m",
                    "relativehumidity_2m",
                ],
                "temperature_unit":       "celsius",
                "windspeed_unit":         "mph",
                "timezone":               "Europe/London",
            },
            timeout=5,
        )
        r.raise_for_status()
        data    = r.json()
        current = data["current"]

        code      = current.get("weathercode", 0)
        condition = _WMO_CODES.get(code, "unknown conditions")

        return {
            "city":        display_name,
            "temperature": round(current["temperature_2m"]),
            "feels_like":  round(current["apparent_temperature"]),
            "condition":   condition,
            "wind_speed":  round(current["windspeed_10m"]),
            "humidity":    current.get("relativehumidity_2m", 0),
        }

    except requests.RequestException as e:
        raise WeatherError(f"Weather request failed: {e}") from e


def get_forecast(city: str = "Birmingham", days: int = 3) -> list[dict]:
    """
    Fetch a daily forecast for the next `days` days.
    Returns a list of dicts with date, max_temp, min_temp, condition.
    """
    try:
        lat, lon, display_name = _geocode(city)
        days = min(days, 7)

        r = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude":         lat,
                "longitude":        lon,
                "daily":            ["weathercode", "temperature_2m_max", "temperature_2m_min"],
                "temperature_unit": "celsius",
                "timezone":         "Europe/London",
                "forecast_days":    days,
            },
            timeout=5,
        )
        r.raise_for_status()
        data  = r.json()
        daily = data["daily"]

        forecast = []
        for i in range(days):
            code = daily["weathercode"][i]
            forecast.append({
                "city":     display_name,
                "date":     daily["time"][i],
                "max_temp": round(daily["temperature_2m_max"][i]),
                "min_temp": round(daily["temperature_2m_min"][i]),
                "condition": _WMO_CODES.get(code, "unknown conditions"),
                "wmo_code": code,
                "day":      _day_label(daily["time"][i], i),
            })
        return forecast

    except requests.RequestException as e:
        raise WeatherError(f"Forecast request failed: {e}") from e


def format_weather_speech(data: dict) -> str:
    """Turn a weather dict into a natural spoken sentence."""
    return (
        f"Currently in {data['city']}: {data['condition']}, "
        f"{data['temperature']} degrees Celsius, "
        f"feels like {data['feels_like']}. "
        f"Wind speed is {data['wind_speed']} miles per hour "
        f"with {data['humidity']} percent humidity."
    )


def _day_label(iso_date: str, index: int) -> str:
    """'today', 'tomorrow', then weekday names."""
    if index == 0:
        return "today"
    if index == 1:
        return "tomorrow"
    try:
        return datetime.date.fromisoformat(iso_date).strftime("%A")
    except Exception:
        return iso_date


_WET_WORDS = ("rain", "drizzle", "shower", "thunder", "snow", "sleet", "hail")

def _join_days(days: list[str]) -> str:
    """['today', 'Tuesday'] -> 'today and on Tuesday'"""
    parts = [d if d in ("today", "tomorrow") else f"on {d}" for d in days]
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def format_forecast_speech(forecast: list[dict]) -> str:
    """
    A short spoken summary — the full details go in the forecast widget.
    e.g. "Next 3 days in Manchester: highs of 11 to 13 degrees.
          Rain today and tomorrow, dry on Tuesday."
    """
    if not forecast:
        return "No forecast data available, sir."

    city  = forecast[0]["city"]
    highs = [d["max_temp"] for d in forecast]
    temps = (f"highs around {highs[0]} degrees" if min(highs) == max(highs)
            else f"highs of {min(highs)} to {max(highs)} degrees")

    wet = [d for d in forecast if any(w in d["condition"].lower() for w in _WET_WORDS)]
    dry = [d for d in forecast if d not in wet]
    word = ("storms" if any("thunder" in d["condition"].lower() for d in wet)
            else "snow" if any("snow" in d["condition"].lower() for d in wet)
            else "rain")

    if not wet:
        outlook = "Dry throughout."
    elif not dry:
        outlook = f"Expect {word} every day." if len(forecast) > 1 else f"Expect {word}."
    else:
        outlook = (f"{word.capitalize()} {_join_days([d['day'] for d in wet])}, "
                    f"dry {_join_days([d['day'] for d in dry])}.")

    span = "today" if len(forecast) == 1 else f"the next {len(forecast)} days"
    return f"For {span} in {city}: {temps}. {outlook}"


class WeatherError(Exception):
    """Raised when a weather operation fails."""