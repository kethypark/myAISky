"""Pydantic 스키마 정의."""

from typing import Optional

from pydantic import BaseModel, Field


class WeatherResponse(BaseModel):
    """현재 기상 데이터 (기상청 초단기실황 기준)."""

    current_temperature_c: Optional[float] = Field(default=None, description="기온 T1H (°C)")
    condition: str = Field(..., description="날씨 상태 (PTY 우선, 없으면 SKY)")
    humidity_percent: Optional[int] = Field(default=None, description="습도 REH (%)")
    wind_speed_kmh: Optional[float] = Field(default=None, description="풍속 WSD (km/h 환산)")
    wind_speed_ms: Optional[float] = Field(default=None, description="풍속 WSD 원본 (m/s)")
    precipitation_mm: Optional[float] = Field(default=None, description="1시간 강수량 RN1 (mm)")

    sky_code: Optional[int] = Field(default=None, description="하늘상태 코드 (1 맑음 / 3 구름많음 / 4 흐림)")
    precipitation_type_code: Optional[int] = Field(default=None, description="강수형태 코드 PTY")

    base_date: Optional[str] = Field(default=None, description="발표 일자 (YYYYMMDD)")
    base_time: Optional[str] = Field(default=None, description="발표 시각 (HHMM)")
    nx: Optional[int] = Field(default=None, description="격자 X")
    ny: Optional[int] = Field(default=None, description="격자 Y")

    observed_at: str = Field(..., description="관측 시각 (ISO8601, KST)")
    latitude: float
    longitude: float
    source: str = Field(..., description="데이터 출처")
    status: str = Field(..., description="live | cached | fallback | unavailable")
    detail: Optional[str] = Field(default=None, description="실패 또는 대체 사유")

    from_cache: bool = Field(default=False, description="캐시에서 제공된 응답인지")
    cache_age_seconds: Optional[float] = Field(default=None, description="캐시 나이(초)")

    stored: bool = Field(default=False, description="이번 응답이 SQLite 에 적재되었는지")
    stored_log_id: Optional[int] = Field(default=None, description="적재된 weather_logs.id")


class WeatherLogCreate(BaseModel):
    """SQLite 에 적재할 기상 로그 입력 모델."""

    temperature: float = Field(..., ge=-120, le=120, description="섭씨 기온")
    condition: str = Field(..., min_length=1, max_length=120, description="기상 상태 설명")
    timestamp: Optional[str] = Field(
        default=None,
        max_length=64,
        description="ISO8601 관측 시각. 생략하면 서버 KST 시각이 기록됩니다.",
    )


class WeatherLog(BaseModel):
    """SQLite 에서 조회한 기상 로그."""

    id: int
    temperature: float
    condition: str
    timestamp: str


class DeleteResult(BaseModel):
    deleted: int
