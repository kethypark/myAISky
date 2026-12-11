"""Open-Meteo 기상 데이터 수집."""

from datetime import datetime, timezone
from typing import Optional

import requests

from .schemas import WeatherResponse

WEATHER_URL = "https://api.open-meteo.com/v1/forecast"

WEATHER_CODES = {
    0: "맑음",
    1: "대체로 맑음",
    2: "부분적으로 흐림",
    3: "흐림",
    45: "안개",
    48: "짙은 안개",
    51: "약한 이슬비",
    53: "이슬비",
    55: "강한 이슬비",
    61: "약한 비",
    63: "비",
    65: "강한 비",
    71: "약한 눈",
    73: "눈",
    75: "강한 눈",
    80: "소나기",
    81: "강한 소나기",
    82: "매우 강한 소나기",
    95: "뇌우",
    96: "우박을 동반한 뇌우",
    99: "강한 뇌우",
}


def describe_weather_code(code: Optional[int]) -> str:
    return WEATHER_CODES.get(code, "관측 대기")


def fetch_current_weather(latitude: float, longitude: float) -> WeatherResponse:
    """현재 기상을 조회한다. 실패 시 status='unavailable' 응답을 돌려준다."""
    observed_at = datetime.now(timezone.utc).isoformat()
    try:
        response = requests.get(
            WEATHER_URL,
            params={
                "latitude": latitude,
                "longitude": longitude,
                "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
                "timezone": "auto",
            },
            timeout=6,
        )
        response.raise_for_status()
        payload = response.json()
        current = payload["current"]
        return WeatherResponse(
            current_temperature_c=current.get("temperature_2m"),
            condition=describe_weather_code(current.get("weather_code")),
            humidity_percent=current.get("relative_humidity_2m"),
            wind_speed_kmh=current.get("wind_speed_10m"),
            observed_at=current.get("time", observed_at),
            latitude=latitude,
            longitude=longitude,
            source="Open-Meteo",
            status="live",
        )
    except (requests.RequestException, KeyError, TypeError, ValueError):
        return WeatherResponse(
            condition="데이터 연결 대기",
            observed_at=observed_at,
            latitude=latitude,
            longitude=longitude,
            source="Open-Meteo",
            status="unavailable",
        )
