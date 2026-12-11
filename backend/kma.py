"""기상청 단기예보 조회서비스(VilageFcstInfoService_2.0) 클라이언트.

- 초단기실황(getUltraSrtNcst): 기온(T1H), 습도(REH), 풍속(WSD), 강수량(RN1), 강수형태(PTY)
- 초단기예보(getUltraSrtFcst): 하늘상태(SKY) — 실황에는 없는 항목이라 함께 조회한다.

인증키는 환경변수 ``KMA_API_KEY`` 에서 읽는다 (프로젝트 루트 .env 지원).
"""

import os
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterator, Optional, Tuple

import requests

KST = timezone(timedelta(hours=9))

BASE_URL = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0"
NCST_PATH = "getUltraSrtNcst"  # 초단기실황
FCST_PATH = "getUltraSrtFcst"  # 초단기예보

# 서울 기준 격자 좌표
SEOUL_NX = 55
SEOUL_NY = 127
SEOUL_LAT = 37.5665
SEOUL_LON = 126.9780

# 강수형태 코드
PTY_CODES = {
    0: None,  # 강수 없음 -> 하늘상태(SKY)로 판단
    1: "비",
    2: "비/눈",
    3: "눈",
    5: "빗방울",
    6: "빗방울/눈날림",
    7: "눈날림",
}

# 하늘상태 코드
SKY_CODES = {
    1: "맑음",
    3: "구름많음",
    4: "흐림",
}

REQUEST_TIMEOUT = 8


class KmaError(RuntimeError):
    """기상청 API 호출 실패."""


# --------------------------------------------------------------------------- #
# 인증키
# --------------------------------------------------------------------------- #
def get_api_key() -> str:
    """환경변수에서 기상청 인증키를 읽는다."""
    key = (os.getenv("KMA_API_KEY") or "").strip()
    if not key:
        raise KmaError(
            "KMA_API_KEY 환경변수가 비어 있습니다. "
            "프로젝트 루트 .env 에 KMA_API_KEY=<인증키> 를 설정하세요."
        )
    return key


# --------------------------------------------------------------------------- #
# base_date / base_time 계산
# --------------------------------------------------------------------------- #
def ncst_base_times(now: Optional[datetime] = None, attempts: int = 3) -> Iterator[Tuple[str, str]]:
    """초단기실황 base_date/base_time 후보.

    실황은 매시 정시 자료가 약 40분 뒤에 공개되므로, 40분 이전이면 이전 시각을 쓴다.
    자료 공백(NODATA)에 대비해 한 시간씩 뒤로 물러나며 후보를 생성한다.
    """
    current = now or datetime.now(KST)
    anchor = current if current.minute >= 40 else current - timedelta(hours=1)
    for step in range(attempts):
        slot = anchor - timedelta(hours=step)
        yield slot.strftime("%Y%m%d"), slot.strftime("%H00")


def fcst_base_times(now: Optional[datetime] = None, attempts: int = 3) -> Iterator[Tuple[str, str]]:
    """초단기예보 base_date/base_time 후보.

    예보는 매시 30분에 생성되어 약 45분 뒤 공개된다.
    """
    current = now or datetime.now(KST)
    anchor = current if current.minute >= 45 else current - timedelta(hours=1)
    anchor = anchor.replace(minute=30, second=0, microsecond=0)
    for step in range(attempts):
        slot = anchor - timedelta(hours=step)
        yield slot.strftime("%Y%m%d"), slot.strftime("%H%M")


# --------------------------------------------------------------------------- #
# HTTP 호출
# --------------------------------------------------------------------------- #
def _request(path: str, base_date: str, base_time: str, nx: int, ny: int) -> list:
    """단일 base_time 으로 조회하고 item 리스트를 돌려준다."""
    response = requests.get(
        f"{BASE_URL}/{path}",
        params={
            "serviceKey": get_api_key(),
            "pageNo": 1,
            "numOfRows": 100,
            "dataType": "JSON",
            "base_date": base_date,
            "base_time": base_time,
            "nx": nx,
            "ny": ny,
        },
        timeout=REQUEST_TIMEOUT,
    )

    try:
        payload = response.json()
    except ValueError as exc:
        # 인증키 오류 등은 JSON 대신 XML/HTML 로 돌아온다.
        snippet = response.text[:200].replace("\n", " ")
        raise KmaError(f"기상청 응답을 JSON 으로 해석할 수 없습니다 (HTTP {response.status_code}): {snippet}") from exc

    # 인증키 오류·트래픽 초과 등은 403 + OpenAPI_ServiceResponse 스키마로 온다.
    common = payload.get("OpenAPI_ServiceResponse", {}).get("cmmMsgHeader")
    if common:
        raise KmaError(
            f"기상청 인증 오류 [{common.get('returnReasonCode')}] "
            f"{common.get('returnAuthMsg')} ({common.get('errMsg')})"
        )

    response.raise_for_status()

    header = payload.get("response", {}).get("header", {})
    code = header.get("resultCode")
    message = header.get("resultMsg", "UNKNOWN")
    if code != "00":
        raise KmaError(f"기상청 API 오류 [{code}] {message}")

    items = payload.get("response", {}).get("body", {}).get("items", {}).get("item", [])
    if not items:
        raise KmaError(f"기상청 응답에 자료가 없습니다 (base {base_date} {base_time})")
    return items


def _try_slots(path: str, slots: Iterator[Tuple[str, str]], nx: int, ny: int) -> Tuple[list, str, str]:
    """후보 base_time 을 순서대로 시도하고 첫 성공 결과를 돌려준다."""
    last_error: Optional[Exception] = None
    for base_date, base_time in slots:
        try:
            return _request(path, base_date, base_time, nx, ny), base_date, base_time
        except (requests.RequestException, KmaError) as exc:
            last_error = exc
    raise KmaError(f"{path} 조회에 모두 실패했습니다: {last_error}")


# --------------------------------------------------------------------------- #
# 파싱
# --------------------------------------------------------------------------- #
def _to_float(value: object) -> Optional[float]:
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def _to_int(value: object) -> Optional[int]:
    number = _to_float(value)
    return int(number) if number is not None else None


def fetch_observation(nx: int = SEOUL_NX, ny: int = SEOUL_NY) -> Dict[str, object]:
    """초단기실황을 조회해 category -> obsrValue 로 정리한다."""
    items, base_date, base_time = _try_slots(NCST_PATH, ncst_base_times(), nx, ny)
    values = {item.get("category"): item.get("obsrValue") for item in items}
    return {"values": values, "base_date": base_date, "base_time": base_time}


def fetch_sky_code(nx: int = SEOUL_NX, ny: int = SEOUL_NY) -> Optional[int]:
    """초단기예보에서 가장 이른 시각의 하늘상태(SKY) 코드를 가져온다."""
    try:
        items, _, _ = _try_slots(FCST_PATH, fcst_base_times(), nx, ny)
    except (requests.RequestException, KmaError):
        return None

    sky_items = [item for item in items if item.get("category") == "SKY"]
    if not sky_items:
        return None
    nearest = min(sky_items, key=lambda item: (item.get("fcstDate", ""), item.get("fcstTime", "")))
    return _to_int(nearest.get("fcstValue"))


def describe_condition(pty_code: Optional[int], sky_code: Optional[int]) -> str:
    """강수형태(PTY)가 있으면 우선, 없으면 하늘상태(SKY)로 날씨 상태를 만든다."""
    if pty_code is not None:
        precipitation = PTY_CODES.get(pty_code)
        if precipitation:
            return precipitation
    if sky_code is not None:
        sky = SKY_CODES.get(sky_code)
        if sky:
            return sky
    if pty_code == 0:
        return "강수 없음"
    return "관측 대기"
