"""기상 데이터 조합 계층.

주 데이터원은 기상청 초단기실황/초단기예보(`kma.py`)이고,
기상청 호출이 실패하면 Open-Meteo 로 대체해 대시보드가 멈추지 않게 한다.
"""

from datetime import datetime, timedelta
from typing import Optional

import requests

from . import cache, kma
from .kma import KST, SEOUL_LAT, SEOUL_LON, SEOUL_NX, SEOUL_NY, KmaError
from .schemas import WeatherResponse

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"

OPEN_METEO_CODES = {
    0: "맑음",
    1: "대체로 맑음",
    2: "구름많음",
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


def _now_kst_iso() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def _base_to_iso(base_date: str, base_time: str) -> str:
    """기상청 base_date/base_time('20261211','1100') -> ISO8601 KST."""
    try:
        parsed = datetime.strptime(f"{base_date}{base_time[:4]}", "%Y%m%d%H%M")
        return parsed.replace(tzinfo=KST).isoformat(timespec="seconds")
    except (TypeError, ValueError):
        return _now_kst_iso()


# --------------------------------------------------------------------------- #
# 기상청 (주 데이터원)
# --------------------------------------------------------------------------- #
def fetch_from_kma(nx: int = SEOUL_NX, ny: int = SEOUL_NY) -> WeatherResponse:
    """기상청 초단기실황 + 초단기예보로 현재 기상을 구성한다. 실패 시 KmaError."""
    observation = kma.fetch_observation(nx, ny)
    values = observation["values"]
    base_date = str(observation["base_date"])
    base_time = str(observation["base_time"])

    temperature = kma._to_float(values.get("T1H"))
    humidity = kma._to_int(values.get("REH"))
    wind_ms = kma._to_float(values.get("WSD"))
    rainfall = kma._to_float(values.get("RN1"))
    pty_code = kma._to_int(values.get("PTY"))
    sky_code = kma.fetch_sky_code(nx, ny)

    result = WeatherResponse(
        current_temperature_c=temperature,
        condition=kma.describe_condition(pty_code, sky_code),
        humidity_percent=humidity,
        wind_speed_kmh=round(wind_ms * 3.6, 1) if wind_ms is not None else None,
        wind_speed_ms=wind_ms,
        precipitation_mm=rainfall,
        sky_code=sky_code,
        precipitation_type_code=pty_code,
        base_date=base_date,
        base_time=base_time,
        nx=nx,
        ny=ny,
        observed_at=_base_to_iso(base_date, base_time),
        latitude=SEOUL_LAT,
        longitude=SEOUL_LON,
        source="기상청 초단기실황",
        status="live",
    )
    cache.put(nx, ny, result)
    return result


# --------------------------------------------------------------------------- #
# Open-Meteo (대체 데이터원)
# --------------------------------------------------------------------------- #
def fetch_from_open_meteo(
    latitude: float = SEOUL_LAT,
    longitude: float = SEOUL_LON,
    detail: Optional[str] = None,
) -> WeatherResponse:
    """기상청 실패 시 사용하는 대체 조회."""
    response = requests.get(
        OPEN_METEO_URL,
        params={
            "latitude": latitude,
            "longitude": longitude,
            "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m,precipitation",
            "timezone": "Asia/Seoul",
        },
        timeout=6,
    )
    response.raise_for_status()
    current = response.json()["current"]

    observed_at = current.get("time") or _now_kst_iso()
    if len(observed_at) == 16:  # '2026-12-11T12:00' -> 오프셋 보강
        observed_at = f"{observed_at}:00+09:00"

    return WeatherResponse(
        current_temperature_c=current.get("temperature_2m"),
        condition=OPEN_METEO_CODES.get(current.get("weather_code"), "관측 대기"),
        humidity_percent=current.get("relative_humidity_2m"),
        wind_speed_kmh=current.get("wind_speed_10m"),
        precipitation_mm=current.get("precipitation"),
        observed_at=observed_at,
        latitude=latitude,
        longitude=longitude,
        source="Open-Meteo (대체)",
        status="fallback",
        detail=detail,
    )


# --------------------------------------------------------------------------- #
# 공개 진입점
# --------------------------------------------------------------------------- #
def fetch_current_weather(
    nx: int = SEOUL_NX,
    ny: int = SEOUL_NY,
    use_cache: bool = True,
) -> WeatherResponse:
    """현재 기상을 돌려준다. 단계적으로 내려가며 절대 예외를 던지지 않는다.

    1. 신선한 캐시    -> 기상청 호출 생략 (쿼터 보호). status=live
    2. 기상청 조회    -> 성공 시 캐시 갱신.        status=live
    3. 오래된 캐시    -> 기상청 장애 시 마지막 정상값. status=cached
    4. Open-Meteo    -> 캐시조차 없을 때.          status=fallback
    5. 빈 응답        -> 전부 실패.                status=unavailable

    Args:
        use_cache: False 면 1단계를 건너뛰고 항상 기상청을 호출한다
            (스케줄러가 신선한 값을 받아오기 위해 사용).
    """
    # 1) 신선한 캐시 -- 기상청을 부르지 않는다
    if use_cache:
        hit = cache.get(nx, ny, max_age_seconds=cache.FRESH_SECONDS)
        if hit is not None:
            cached, age = hit
            cached.from_cache = True
            cached.cache_age_seconds = round(age, 1)
            return cached

    # 2) 기상청
    kma_error: Optional[str] = None
    try:
        return fetch_from_kma(nx, ny)
    except (KmaError, requests.RequestException) as exc:
        kma_error = f"기상청 조회 실패: {exc}"
    except Exception as exc:  # 예상 못 한 파싱 오류까지 흡수한다
        kma_error = f"기상청 처리 중 예외: {type(exc).__name__}: {exc}"

    # 3) 오래된 캐시 -- 기상청 데이터이므로 다른 소스보다 우선한다
    hit = cache.get(nx, ny)
    if hit is not None:
        stale, age = hit
        stale.status = "cached"
        stale.from_cache = True
        stale.cache_age_seconds = round(age, 1)
        stale.detail = f"{kma_error} / 마지막 정상값({int(age // 60)}분 전)으로 응답"
        return stale

    # 4) Open-Meteo
    try:
        return fetch_from_open_meteo(detail=kma_error)
    except Exception as exc:
        fallback_error = f"대체 조회도 실패: {type(exc).__name__}: {exc}"

    # 5) 전부 실패
    return WeatherResponse(
        condition="데이터 연결 대기",
        nx=nx,
        ny=ny,
        observed_at=_now_kst_iso(),
        latitude=SEOUL_LAT,
        longitude=SEOUL_LON,
        source="기상청 초단기실황",
        status="unavailable",
        detail=f"{kma_error} / {fallback_error}",
    )
