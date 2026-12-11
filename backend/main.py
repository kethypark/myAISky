"""myAISky 백엔드 엔트리포인트.

실행: uvicorn backend.main:app --reload  (또는 프로젝트 루트의 run.bat)

기상청 단기예보 조회서비스에서 서울(nx=55, ny=127) 실시간 기상을 받아
SQLite(weather_logs.db)에 적재하고 대시보드로 렌더링한다.
"""

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import List

from fastapi import FastAPI, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import cache, database, scheduler
from .kma import SEOUL_NX, SEOUL_NY
from .schemas import DeleteResult, WeatherLog, WeatherLogCreate, WeatherResponse
from .weather import fetch_current_weather

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"
STATIC_DIR = FRONTEND_DIR / "static"
TEMPLATES_DIR = FRONTEND_DIR / "templates"


def _load_dotenv() -> None:
    """프로젝트 루트 .env 를 환경변수로 읽어들인다 (python-dotenv 없으면 직접 파싱)."""
    env_path = PROJECT_ROOT / ".env"
    try:
        from dotenv import load_dotenv

        load_dotenv(env_path)
        return
    except ImportError:
        pass

    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


ENABLE_SCHEDULER = (os.getenv("MYAISKY_SCHEDULER", "1").strip() != "0")


@asynccontextmanager
async def lifespan(_: FastAPI):
    db_path = database.init_db()
    key_set = bool((os.getenv("KMA_API_KEY") or "").strip())
    print(f"[myAISky] SQLite ready    -> {db_path}")
    print(f"[myAISky] KMA_API_KEY     -> {'loaded' if key_set else 'MISSING (.env 확인)'}")
    print(f"[myAISky] Seoul grid      -> nx={SEOUL_NX}, ny={SEOUL_NY}")

    if ENABLE_SCHEDULER:
        scheduler.start()
        print(f"[myAISky] Scheduler      -> every {scheduler.INTERVAL_MINUTES} min")
    else:
        print("[myAISky] Scheduler      -> disabled (MYAISKY_SCHEDULER=0)")

    print("[myAISky] Dashboard      -> http://127.0.0.1:8000")
    try:
        yield
    finally:
        scheduler.shutdown()
        print("[myAISky] Scheduler      -> stopped")


app = FastAPI(
    title="myAISky",
    description="기상청 실시간 기상 데이터 + SQLite 적재 대시보드",
    version="1.1.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
# 기존 /images/... 경로 호환용 마운트
app.mount("/images", StaticFiles(directory=str(STATIC_DIR / "images")), name="images")


# --------------------------------------------------------------------------- #
# 대시보드
# --------------------------------------------------------------------------- #
@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    """frontend/templates/index.html 을 렌더링한다."""
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "title": "myAISky | Weather & Agent Monitoring",
            "grid_nx": SEOUL_NX,
            "grid_ny": SEOUL_NY,
        },
    )


@app.get("/health")
async def health() -> dict:
    """24시간 운영 점검용 종합 상태."""
    sched = scheduler.status()
    latest = database.latest_log()
    return {
        "status": "ok",
        "logs": database.count_logs(),
        "latest_log": latest,
        "kma_key_loaded": bool((os.getenv("KMA_API_KEY") or "").strip()),
        "scheduler": {
            "running": sched["running"],
            "interval_minutes": sched["interval_minutes"],
            "next_run_at": sched["next_run_at"],
            "runs_total": sched["runs_total"],
            "results": sched["results"],
        },
        "cache": {"entries": cache.stats()["entries"]},
    }


@app.get("/api/ops/scheduler")
async def ops_scheduler() -> dict:
    """스케줄러 생존 여부와 최근 실행 이력."""
    return scheduler.status()


@app.get("/api/ops/cache")
async def ops_cache() -> dict:
    """캐시 현황."""
    return cache.stats()


@app.post("/api/ops/collect-now", status_code=status.HTTP_202_ACCEPTED)
async def ops_collect_now() -> dict:
    """스케줄러 주기를 기다리지 않고 즉시 1회 수집한다."""
    return scheduler.collect_once()


# --------------------------------------------------------------------------- #
# 기상 API — 기상청 실시간 조회 + SQLite 자동 적재
# --------------------------------------------------------------------------- #
@app.get("/api/weather", response_model=WeatherResponse)
def weather(
    nx: int = Query(default=SEOUL_NX, ge=1, le=200, description="기상청 격자 X (서울 55)"),
    ny: int = Query(default=SEOUL_NY, ge=1, le=200, description="기상청 격자 Y (서울 127)"),
    store: bool = Query(default=True, description="조회 결과를 weather_logs 에 적재할지"),
) -> WeatherResponse:
    """기상청 실시간 기상을 조회하고, 새 관측이면 SQLite 에 적재한다."""
    current = fetch_current_weather(nx, ny)

    if store and current.current_temperature_c is not None:
        row, created = database.insert_log_if_new(
            temperature=current.current_temperature_c,
            condition=current.condition,
            timestamp=current.observed_at,
        )
        current.stored = created
        current.stored_log_id = row["id"]

    return current


@app.post("/api/weather/collect", response_model=WeatherLog, status_code=status.HTTP_201_CREATED)
def collect_weather(
    nx: int = Query(default=SEOUL_NX, ge=1, le=200),
    ny: int = Query(default=SEOUL_NY, ge=1, le=200),
) -> dict:
    """현재 기상을 수집해 SQLite 에 적재한다 (중복 관측 시각은 기존 행 반환)."""
    current = fetch_current_weather(nx, ny)
    if current.current_temperature_c is None:
        raise HTTPException(
            status_code=503,
            detail=current.detail or "기상 API 에서 기온을 받지 못해 적재를 건너뛰었습니다.",
        )
    row, _ = database.insert_log_if_new(
        temperature=current.current_temperature_c,
        condition=current.condition,
        timestamp=current.observed_at,
    )
    return row


# --------------------------------------------------------------------------- #
# SQLite 적재 허브 API
# --------------------------------------------------------------------------- #
@app.post("/api/logs", response_model=WeatherLog, status_code=status.HTTP_201_CREATED)
def create_log(payload: WeatherLogCreate) -> dict:
    """기상 데이터 1건을 weather_logs 테이블에 적재한다."""
    return database.insert_log(
        temperature=payload.temperature,
        condition=payload.condition,
        timestamp=payload.timestamp,
    )


@app.get("/api/logs", response_model=List[WeatherLog])
def read_logs(
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> List[dict]:
    """최신 적재 로그를 조회한다."""
    return database.list_logs(limit=limit, offset=offset)


@app.get("/api/logs/{log_id}", response_model=WeatherLog)
def read_log(log_id: int) -> dict:
    row = database.get_log(log_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"log {log_id} not found")
    return row


@app.delete("/api/logs/{log_id}", response_model=DeleteResult)
def remove_log(log_id: int) -> dict:
    deleted = database.delete_log(log_id)
    if deleted == 0:
        raise HTTPException(status_code=404, detail=f"log {log_id} not found")
    return {"deleted": deleted}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000, reload=True)
