from typing import Any, Dict

import httpx
from fastapi import APIRouter, HTTPException, Query
from config import OPEN_METEO_API_KEY

router = APIRouter(prefix="/api/weather", tags=["weather"])

WEATHER_LABELS = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Depositing rime fog", 51: "Light drizzle", 53: "Drizzle",
    55: "Dense drizzle", 56: "Freezing drizzle", 57: "Dense freezing drizzle",
    61: "Slight rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain",
    67: "Heavy freezing rain", 71: "Slight snow", 73: "Snow", 75: "Heavy snow",
    77: "Snow grains", 80: "Rain showers", 81: "Rain showers", 82: "Heavy rain showers",
    85: "Snow showers", 86: "Heavy snow showers", 95: "Thunderstorm",
    96: "Thunderstorm with hail", 99: "Thunderstorm with heavy hail",
}

GEOCODING_URL = (
    "https://customer-geocoding-api.open-meteo.com/v1/search"
    if OPEN_METEO_API_KEY else
    "https://geocoding-api.open-meteo.com/v1/search"
)
FORECAST_URL = (
    "https://customer-api.open-meteo.com/v1/forecast"
    if OPEN_METEO_API_KEY else
    "https://api.open-meteo.com/v1/forecast"
)


async def _get_json(client: httpx.AsyncClient, url: str, params: Dict[str, Any]) -> dict:
    response = await client.get(url, params=params)
    response.raise_for_status()
    return response.json()


@router.get("")
async def get_local_weather(location: str = Query(min_length=2, max_length=160)):
    """Resolve a farmer-provided place and return current conditions plus a 7-day forecast."""
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            location_parts = [part.strip() for part in location.split(",") if part.strip()]
            # Open-Meteo accepts a location plus its country or first-level area;
            # include the farmer's state in the search and use the district to rank matches.
            search_name = ", ".join(location_parts[:1] + location_parts[-1:]) if len(location_parts) > 1 else location_parts[0]
            geo_data = await _get_json(
                client,
                GEOCODING_URL,
                {
                    "name": search_name,
                    "count": 10,
                    "language": "en",
                    "format": "json",
                    "countryCode": "IN",
                    **({"apikey": OPEN_METEO_API_KEY} if OPEN_METEO_API_KEY else {}),
                },
            )
            places = geo_data.get("results") or []
            if not places and len(location_parts) > 2:
                district_name = ", ".join(location_parts[-2:])
                geo_data = await _get_json(
                    client,
                    GEOCODING_URL,
                    {
                        "name": district_name,
                        "count": 10,
                        "language": "en",
                        "format": "json",
                        "countryCode": "IN",
                        **({"apikey": OPEN_METEO_API_KEY} if OPEN_METEO_API_KEY else {}),
                    },
                )
                places = geo_data.get("results") or []
            if not places:
                raise HTTPException(status_code=404, detail="Location not found. Add a village, district, or state.")
            district = location_parts[1].casefold() if len(location_parts) > 2 else ""
            state = location_parts[-1].casefold() if len(location_parts) > 1 else ""

            def relevance(place: dict) -> int:
                score = 0
                if state and state in str(place.get("admin1", "")).casefold():
                    score += 4
                if district and district in " ".join(str(place.get(key, "")) for key in ("admin1", "admin2", "admin3", "admin4")).casefold():
                    score += 8
                if location_parts and location_parts[0].casefold() == str(place.get("name", "")).casefold():
                    score += 2
                return score

            place = max(places, key=relevance)
            forecast_data = await _get_json(
                client,
                FORECAST_URL,
                {
                    "latitude": place["latitude"],
                    "longitude": place["longitude"],
                    "current": "temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m,uv_index",
                    "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,weather_code",
                    "forecast_days": 7,
                    "timezone": "auto",
                    **({"apikey": OPEN_METEO_API_KEY} if OPEN_METEO_API_KEY else {}),
                },
            )
    except HTTPException:
        raise
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="Weather service is temporarily unavailable.") from exc

    current = forecast_data.get("current") or {}
    daily = forecast_data.get("daily") or {}
    times = daily.get("time") or []
    forecast = []
    for index, day in enumerate(times):
        code = (daily.get("weather_code") or [None] * len(times))[index]
        forecast.append({
            "day": day,
            "temp": (daily.get("temperature_2m_max") or [None] * len(times))[index],
            "low": (daily.get("temperature_2m_min") or [None] * len(times))[index],
            "rain": (daily.get("precipitation_probability_max") or [None] * len(times))[index],
            "rainfallMm": (daily.get("precipitation_sum") or [None] * len(times))[index],
            "condition": WEATHER_LABELS.get(code, "Conditions unavailable"),
        })

    current_code = current.get("weather_code")
    return {
        "location": ", ".join(dict.fromkeys(filter(None, [place.get("name"), place.get("admin2"), place.get("admin1"), place.get("country")]))),
        "latitude": place.get("latitude"),
        "longitude": place.get("longitude"),
        "district": place.get("admin2") or place.get("admin3"),
        "stateCountry": ", ".join(filter(None, [place.get("admin1"), place.get("country")])),
        "current": {
            "temperature": current.get("temperature_2m"),
            "feelsLike": current.get("apparent_temperature"),
            "humidity": current.get("relative_humidity_2m"),
            "rainfall": current.get("precipitation"),
            "wind": current.get("wind_speed_10m"),
            "uv": current.get("uv_index"),
            "rainChance": forecast[0]["rain"] if forecast else None,
            "condition": WEATHER_LABELS.get(current_code, "Conditions unavailable"),
            "observedAt": current.get("time"),
        },
        "forecast": forecast,
        "source": "Open-Meteo",
    }
