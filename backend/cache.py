"""마지막 정상 응답 캐시 (자가 치유 계층).

두 가지 역할을 한다.

1. 쿼터 보호: 기상청 초단기실황은 1시간 단위로만 갱신되는데 대시보드는
   1분마다 폴링한다. 신선한 캐시가 있으면 기상청을 다시 부르지 않는다.
2. 장애 복구: 기상청이 403/타임아웃 등으로 실패하면, 마지막 정상 응답을
   내려 대시보드가 빈 화면이 되지 않게 한다.
"""

import threading
from datetime import datetime
from typing import Dict, Optional, Tuple

from .kma import KST
from .schemas import WeatherResponse

# 이 시간 안의 캐시는 "신선" 하다고 보고 기상청을 재호출하지 않는다.
FRESH_SECONDS = 600  # 10분

# 이보다 오래된 캐시는 장애 시에도 쓰지 않는다 (틀린 날씨를 보여주는 것보다 낫다).
MAX_STALE_SECONDS = 10_800  # 3시간

_lock = threading.Lock()
_store: Dict[Tuple[int, int], Tuple[datetime, WeatherResponse]] = {}


def put(nx: int, ny: int, response: WeatherResponse) -> None:
    """정상 응답을 캐시에 저장한다."""
    with _lock:
        _store[(int(nx), int(ny))] = (datetime.now(KST), response.model_copy(deep=True))


def get(
    nx: int,
    ny: int,
    max_age_seconds: Optional[float] = None,
) -> Optional[Tuple[WeatherResponse, float]]:
    """캐시를 꺼낸다.

    Args:
        max_age_seconds: 허용 최대 나이. None 이면 MAX_STALE_SECONDS 를 쓴다.

    Returns:
        (응답 복사본, 나이(초)) 또는 조건에 맞는 캐시가 없으면 None.
    """
    limit = MAX_STALE_SECONDS if max_age_seconds is None else max_age_seconds
    with _lock:
        entry = _store.get((int(nx), int(ny)))
        if entry is None:
            return None
        stored_at, response = entry
        age = (datetime.now(KST) - stored_at).total_seconds()
        if age > limit:
            return None
        return response.model_copy(deep=True), age


def clear() -> None:
    """캐시를 비운다 (테스트용)."""
    with _lock:
        _store.clear()


def stats() -> dict:
    """캐시 현황 (운영 점검용)."""
    now = datetime.now(KST)
    with _lock:
        return {
            "entries": len(_store),
            "keys": [
                {
                    "nx": nx,
                    "ny": ny,
                    "age_seconds": round((now - stored_at).total_seconds(), 1),
                    "base_time": response.base_time,
                }
                for (nx, ny), (stored_at, response) in _store.items()
            ],
            "fresh_seconds": FRESH_SECONDS,
            "max_stale_seconds": MAX_STALE_SECONDS,
        }
