"""Pydantic 스키마 정의."""

from typing import Optional

from pydantic import BaseModel, Field


class WeatherResponse(BaseModel):
    """Open-Meteo 에서 수신한 현재 기상 데이터."""

    current_temperature_c: Optional[float] = None
    condition: str
    humidity_percent: Optional[int] = None
    wind_speed_kmh: Optional[float] = None
    observed_at: str
    latitude: float
    longitude: float
    source: str
    status: str


class WeatherLogCreate(BaseModel):
    """SQLite 에 적재할 기상 로그 입력 모델."""

    temperature: float = Field(..., ge=-120, le=120, description="섭씨 기온")
    condition: str = Field(..., min_length=1, max_length=120, description="기상 상태 설명")
    timestamp: Optional[str] = Field(
        default=None,
        max_length=64,
        description="ISO8601 관측 시각. 생략하면 서버 UTC 시각이 기록됩니다.",
    )


class WeatherLog(BaseModel):
    """SQLite 에서 조회한 기상 로그."""

    id: int
    temperature: float
    condition: str
    timestamp: str


class DeleteResult(BaseModel):
    deleted: int
