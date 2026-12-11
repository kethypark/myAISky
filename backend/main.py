"""myAISky 백엔드 엔트리포인트.

실행: uvicorn backend.main:app --reload  (또는 프로젝트 루트의 run.bat)
"""

from contextlib import asynccontextmanager
from pathlib import Path
from typing import List

from fastapi import FastAPI, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import database
from .schemas import DeleteResult, WeatherLog, WeatherLogCreate, WeatherResponse
from .weather import fetch_current_weather

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"
STATIC_DIR = FRONTEND_DIR / "static"
TEMPLATES_DIR = FRONTEND_DIR / "templates"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


@asynccontextmanager
async def lifespan(_: FastAPI):
    db_path = database.init_db()
    print(f"[myAISky] SQLite ready -> {db_path}")
    print("[myAISky] Dashboard on http://127.0.0.1:8000")
    yield


app = FastAPI(
    title="myAISky",
    description="AI Weather & Agent Monitoring Dashboard",
    version="1.0.0",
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
        {"title": "myAISky | Weather & Agent Monitoring"},
    )


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "logs": database.count_logs()}


# --------------------------------------------------------------------------- #
# 기상 API
# --------------------------------------------------------------------------- #
@app.get("/api/weather", response_model=WeatherResponse)
def weather(
    latitude: float = Query(default=37.5665, ge=-90, le=90),
    longitude: float = Query(default=126.9780, ge=-180, le=180),
) -> WeatherResponse:
    return fetch_current_weather(latitude, longitude)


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


@app.post("/api/weather/collect", response_model=WeatherLog, status_code=status.HTTP_201_CREATED)
def collect_weather(
    latitude: float = Query(default=37.5665, ge=-90, le=90),
    longitude: float = Query(default=126.9780, ge=-180, le=180),
) -> dict:
    """현재 기상을 수집해 그대로 SQLite 에 적재한다."""
    current = fetch_current_weather(latitude, longitude)
    if current.current_temperature_c is None:
        raise HTTPException(
            status_code=503,
            detail="기상 API 에서 기온을 받지 못해 적재를 건너뛰었습니다.",
        )
    return database.insert_log(
        temperature=current.current_temperature_c,
        condition=current.condition,
        timestamp=current.observed_at,
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000, reload=True)
