"""10분 주기 기상 수집 스케줄러 (24시간 자율 운영).

APScheduler BackgroundScheduler 로 10분마다 기상청을 조회해
weather_logs 에 적재한다. 작업 안에서 예외가 새어나가면 스케줄러가
해당 job 을 죽이므로, 모든 예외를 잡아 실행 이력에만 기록한다.
"""

import threading
from datetime import datetime
from typing import List, Optional

from apscheduler.schedulers.background import BackgroundScheduler

from . import database
from .kma import KST, SEOUL_NX, SEOUL_NY
from .weather import fetch_current_weather

INTERVAL_MINUTES = 10
JOB_ID = "collect_weather"
HISTORY_LIMIT = 50

_scheduler: Optional[BackgroundScheduler] = None
_lock = threading.Lock()
_history: List[dict] = []


def _record(entry: dict) -> None:
    with _lock:
        _history.append(entry)
        del _history[:-HISTORY_LIMIT]


def collect_once() -> dict:
    """기상청에서 신선한 값을 받아 DB 에 적재한다. 예외를 던지지 않는다."""
    started = datetime.now(KST)
    entry = {"ran_at": started.isoformat(timespec="seconds")}
    try:
        # use_cache=False: 스케줄러는 캐시가 아니라 실제 갱신값을 받아야 한다.
        current = fetch_current_weather(SEOUL_NX, SEOUL_NY, use_cache=False)
        entry["status"] = current.status
        entry["temperature"] = current.current_temperature_c
        entry["condition"] = current.condition

        if current.current_temperature_c is None:
            entry["result"] = "skipped"
            entry["detail"] = (current.detail or "기온 없음")[:200]
        else:
            row, created = database.insert_log_if_new(
                temperature=current.current_temperature_c,
                condition=current.condition,
                timestamp=current.observed_at,
            )
            entry["result"] = "inserted" if created else "duplicate"
            entry["log_id"] = row["id"]
    except Exception as exc:  # 스케줄러는 절대 죽지 않아야 한다
        entry["result"] = "error"
        entry["detail"] = f"{type(exc).__name__}: {exc}"[:200]

    entry["elapsed_ms"] = round((datetime.now(KST) - started).total_seconds() * 1000, 1)
    _record(entry)
    return entry


def start() -> BackgroundScheduler:
    """스케줄러를 기동한다 (이미 돌고 있으면 그대로 돌려준다)."""
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        return _scheduler

    _scheduler = BackgroundScheduler(
        timezone=KST,
        job_defaults={
            "coalesce": True,       # 밀린 실행은 하나로 합친다
            "max_instances": 1,     # 동시 실행 금지
            "misfire_grace_time": 300,
        },
    )
    _scheduler.add_job(
        collect_once,
        trigger="interval",
        minutes=INTERVAL_MINUTES,
        id=JOB_ID,
        next_run_time=datetime.now(KST),  # 기동 즉시 1회 수집
        replace_existing=True,
    )
    _scheduler.start()
    return _scheduler


def shutdown(wait: bool = False) -> None:
    """스케줄러를 정지한다."""
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        _scheduler.shutdown(wait=wait)
    _scheduler = None


def status() -> dict:
    """스케줄러 생존 여부와 실행 이력 (ops 점검용)."""
    running = _scheduler is not None and _scheduler.running
    job = _scheduler.get_job(JOB_ID) if running else None
    next_run = getattr(job, "next_run_time", None)

    with _lock:
        history = list(_history)

    results: dict = {}
    for item in history:
        key = item.get("result", "unknown")
        results[key] = results.get(key, 0) + 1

    return {
        "running": running,
        "interval_minutes": INTERVAL_MINUTES,
        "next_run_at": next_run.isoformat(timespec="seconds") if next_run else None,
        "runs_total": len(history),
        "results": results,
        "last_run": history[-1] if history else None,
        "recent": history[-5:],
    }
