"""자가 치유 동작 검증 스크립트.

실제 기상청 API 를 부르지 않고 requests.get 을 가로채
403 / 타임아웃 / 파싱오류를 인위적으로 만들어 폴백 단계를 확인한다.

실행: python scripts/test_healing.py
"""

import io
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# requests 를 가로채므로 실제 키는 필요 없다. 다만 get_api_key() 가
# 빈 키를 거부하므로 더미 값을 넣어 둔다 (실제 .env 는 건드리지 않는다).
os.environ["KMA_API_KEY"] = "TEST_DUMMY_KEY"

if hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

import requests

from backend import cache, database, scheduler, weather
from backend.kma import KST

PASSED = 0
FAILED = 0


def check(label, condition, detail=""):
    global PASSED, FAILED
    if condition:
        PASSED += 1
        print("  [PASS] " + label)
    else:
        FAILED += 1
        print("  [FAIL] " + label + "  " + str(detail))


# --------------------------------------------------------------------------- #
# requests.get 가로채기
# --------------------------------------------------------------------------- #
class FakeResponse:
    def __init__(self, payload, status_code=200, text=None):
        self._payload = payload
        self.status_code = status_code
        self.text = text if text is not None else json.dumps(payload or {})

    def json(self):
        if self._payload is None:
            raise ValueError("not json")
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError("HTTP " + str(self.status_code))


CALLS = {"count": 0}
_real_get = requests.get


def install(handler):
    def fake_get(url, **kwargs):
        CALLS["count"] += 1
        return handler(url, **kwargs)

    requests.get = fake_get


def restore():
    requests.get = _real_get


def ncst_ok(url, **kwargs):
    """정상 기상청 응답 (실황 + 예보)."""
    base_date = datetime.now(KST).strftime("%Y%m%d")
    if "getUltraSrtNcst" in url:
        items = [
            {"category": "T1H", "obsrValue": "5.4"},
            {"category": "REH", "obsrValue": "71"},
            {"category": "WSD", "obsrValue": "2.2"},
            {"category": "RN1", "obsrValue": "0"},
            {"category": "PTY", "obsrValue": "0"},
        ]
    else:
        items = [
            {"category": "SKY", "fcstDate": base_date, "fcstTime": "1200", "fcstValue": "3"}
        ]
    return FakeResponse(
        {
            "response": {
                "header": {"resultCode": "00", "resultMsg": "NORMAL_SERVICE"},
                "body": {"items": {"item": items}},
            }
        }
    )


def forbidden_403(url, **kwargs):
    """인증키 오류 (실제 data.go.kr 응답 형태)."""
    return FakeResponse(
        {
            "OpenAPI_ServiceResponse": {
                "cmmMsgHeader": {
                    "errMsg": "SERVICE_KEY_IS_NOT_REGISTERED_ERROR",
                    "returnAuthMsg": "등록되지 않은 서비스키",
                    "returnReasonCode": "30",
                }
            }
        },
        status_code=403,
    )


def timeout(url, **kwargs):
    raise requests.ConnectTimeout("연결 타임아웃")


def garbage(url, **kwargs):
    return FakeResponse(None, status_code=200, text="<html>503 Service Unavailable</html>")


def broken_schema(url, **kwargs):
    """스키마가 깨진 응답."""
    return FakeResponse({"response": {"header": {"resultCode": "00"}, "body": {}}})


def _age_cache(nx, ny, seconds):
    """캐시 항목을 인위적으로 늙힌다."""
    entry = cache._store.get((nx, ny))
    if entry is None:
        raise AssertionError("캐시가 비어 있어 늙힐 수 없음 - 선행 조회가 실패했습니다")
    cache._store[(nx, ny)] = (datetime.now(KST) - timedelta(seconds=seconds), entry[1])


# --------------------------------------------------------------------------- #
# 테스트
# --------------------------------------------------------------------------- #
def test_normal():
    print("\n[1] 정상 경로 -> status=live, 캐시 적재")
    cache.clear()
    install(ncst_ok)
    r = weather.fetch_current_weather(55, 127)
    check("status == live", r.status == "live", "got " + str(r.status))
    check("기온 파싱 5.4", r.current_temperature_c == 5.4, str(r.current_temperature_c))
    check("SKY=3 -> 구름많음", r.condition == "구름많음", str(r.condition))
    check("풍속 m/s -> km/h 환산 (2.2 -> 7.9)", r.wind_speed_kmh == 7.9, str(r.wind_speed_kmh))
    check("캐시에 저장됨", cache.get(55, 127) is not None)
    check("from_cache == False", r.from_cache is False)


def test_quota_saving_cache():
    print("\n[2] 신선한 캐시 -> 기상청 재호출 없음 (쿼터 보호)")
    cache.clear()
    install(ncst_ok)
    weather.fetch_current_weather(55, 127)
    first = CALLS["count"]
    r = None
    for _ in range(5):
        r = weather.fetch_current_weather(55, 127)
    added = CALLS["count"] - first
    check("추가 HTTP 호출 0건", added == 0, str(added) + "건 발생")
    check("캐시 응답이지만 status=live", r.status == "live", str(r.status))
    check("from_cache == True", r.from_cache is True)
    check("cache_age_seconds 설정", r.cache_age_seconds is not None)


def test_403_serves_cache():
    print("\n[3] 403 인증 오류 -> 마지막 정상값으로 복구 (status=cached)")
    cache.clear()
    install(ncst_ok)
    weather.fetch_current_weather(55, 127)
    _age_cache(55, 127, 1800)  # 30분 전 값으로 만들어 '신선' 범위를 벗어나게 한다
    install(forbidden_403)
    r = weather.fetch_current_weather(55, 127)
    check("status == cached", r.status == "cached", str(r.status))
    check("기온 유지 5.4", r.current_temperature_c == 5.4, str(r.current_temperature_c))
    check("403 사유가 detail 에 노출", "등록되지 않은 서비스키" in (r.detail or ""), r.detail)
    check("캐시 나이 안내 포함", "분 전" in (r.detail or ""), r.detail)
    check("from_cache == True", r.from_cache is True)


def test_403_without_cache():
    print("\n[4] 403 + 캐시 없음 -> Open-Meteo 대체 (status=fallback)")
    cache.clear()

    def mixed(url, **kwargs):
        if "open-meteo" in url:
            return FakeResponse(
                {
                    "current": {
                        "time": "2026-12-11T12:00",
                        "temperature_2m": 6.1,
                        "relative_humidity_2m": 70,
                        "weather_code": 3,
                        "wind_speed_10m": 5.0,
                        "precipitation": 0.0,
                    }
                }
            )
        return forbidden_403(url, **kwargs)

    install(mixed)
    r = weather.fetch_current_weather(55, 127)
    check("status == fallback", r.status == "fallback", str(r.status))
    check("대체 소스 표기", "Open-Meteo" in r.source, r.source)
    check("기상청 실패 사유 보존", "기상청" in (r.detail or ""), r.detail)


def test_timeout_and_garbage():
    print("\n[5] 타임아웃 / 비JSON / 깨진 스키마 -> 예외 안 터짐")
    for name, handler in [
        ("타임아웃", timeout),
        ("HTML 응답", garbage),
        ("깨진 스키마", broken_schema),
    ]:
        cache.clear()
        install(handler)
        try:
            r = weather.fetch_current_weather(55, 127)
            ok = r.status in ("fallback", "unavailable")
            check(name + " -> 예외 없이 " + str(r.status), ok, str(r.status))
        except Exception as exc:
            check(name + " -> 예외 없이 처리", False, type(exc).__name__ + ": " + str(exc))


def test_all_down():
    print("\n[6] 전면 장애 (기상청 + 대체 + 캐시 전무) -> status=unavailable")
    cache.clear()
    install(timeout)
    r = weather.fetch_current_weather(55, 127)
    check("status == unavailable", r.status == "unavailable", str(r.status))
    check("기온은 None", r.current_temperature_c is None)
    check("사유 기록됨", bool(r.detail))
    check("condition 기본값", r.condition == "데이터 연결 대기", r.condition)


def test_stale_cache_expiry():
    print("\n[7] 3시간 초과 캐시 -> 사용하지 않음")
    cache.clear()
    install(ncst_ok)
    weather.fetch_current_weather(55, 127)
    _age_cache(55, 127, cache.MAX_STALE_SECONDS + 60)
    check("만료 캐시는 get() 에서 제외", cache.get(55, 127) is None)
    install(timeout)
    r = weather.fetch_current_weather(55, 127)
    check("오래된 값 대신 unavailable", r.status == "unavailable", str(r.status))


def test_scheduler_job():
    print("\n[8] 스케줄러 작업 -> DB 적재 + 예외 격리")
    database.init_db()
    cache.clear()

    install(ncst_ok)
    before = database.count_logs()
    entry = scheduler.collect_once()
    after = database.count_logs()
    check("실행 결과 기록", entry.get("result") in ("inserted", "duplicate"), str(entry))
    check("DB 행수 비감소", after >= before, str(before) + " -> " + str(after))

    count_before_dup = database.count_logs()
    dup = scheduler.collect_once()
    check(
        "같은 발표시각 중복 적재 방지",
        dup.get("result") == "duplicate" or database.count_logs() == count_before_dup,
        str(dup),
    )

    # (a) 기상청 장애 + 캐시 있음 -> 캐시로 복구해 계속 적재한다.
    #     use_cache=False 는 '신선 캐시 단축'만 끄고, 장애 시 캐시 구조는 유지된다.
    install(timeout)
    healed = scheduler.collect_once()
    check(
        "장애 시 캐시로 복구 (예외 미전파)",
        healed.get("result") in ("inserted", "duplicate"),
        str(healed),
    )
    check("복구 응답은 status=cached", healed.get("status") == "cached", str(healed.get("status")))

    # (b) 기상청 장애 + 캐시 없음 -> 적재를 건너뛰되 예외는 안 던진다.
    cache.clear()
    install(timeout)
    err = scheduler.collect_once()
    check("캐시도 없으면 skipped/error", err.get("result") in ("skipped", "error"), str(err))
    check("실패 사유 기록", bool(err.get("detail")), str(err))
    check("실행 이력 누적", scheduler.status()["runs_total"] >= 4)
    check("elapsed_ms 기록", "elapsed_ms" in err)


def test_scheduler_lifecycle():
    print("\n[9] 스케줄러 기동/정지 + 10분 주기 설정")
    install(ncst_ok)
    scheduler.start()
    st = scheduler.status()
    check("running == True", st["running"] is True)
    check("주기 10분", st["interval_minutes"] == 10, str(st["interval_minutes"]))
    check("다음 실행 시각 존재", st["next_run_at"] is not None)
    check("중복 기동 안전 (같은 인스턴스)", scheduler.start() is not None)
    scheduler.shutdown(wait=True)
    check("정지 후 running == False", scheduler.status()["running"] is False)


def main():
    print("=" * 64)
    print(" myAISky 자가 치유 / 스케줄러 검증")
    print("=" * 64)
    try:
        test_normal()
        test_quota_saving_cache()
        test_403_serves_cache()
        test_403_without_cache()
        test_timeout_and_garbage()
        test_all_down()
        test_stale_cache_expiry()
        test_scheduler_job()
        test_scheduler_lifecycle()
    finally:
        restore()
        cache.clear()

    print("\n" + "=" * 64)
    print(" 통과 " + str(PASSED) + " / 실패 " + str(FAILED))
    print(" 가로챈 HTTP 호출 " + str(CALLS["count"]) + "건 (실제 기상청 호출 0건)")
    print("=" * 64)
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
