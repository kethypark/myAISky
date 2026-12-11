from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import requests
from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel


BASE_DIR = Path(__file__).resolve().parent
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"


class WeatherResponse(BaseModel):
    current_temperature_c: Optional[float] = None
    condition: str
    humidity_percent: Optional[int] = None
    wind_speed_kmh: Optional[float] = None
    observed_at: str
    latitude: float
    longitude: float
    source: str
    status: str


def describe_weather_code(code: Optional[int]) -> str:
    descriptions = {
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
    return descriptions.get(code, "관측 대기")


def fetch_current_weather(latitude: float, longitude: float) -> WeatherResponse:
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


@asynccontextmanager
async def lifespan(_: FastAPI):
    print("myAISky is ready. Start with: uvicorn app:app --reload")
    yield


app = FastAPI(
    title="myAISky",
    description="AI Weather & Agent Monitoring Dashboard",
    lifespan=lifespan,
)
app.mount("/images", StaticFiles(directory=BASE_DIR / "images"), name="images")


@app.get("/", response_class=HTMLResponse)
async def dashboard() -> str:
    return DASHBOARD_HTML


@app.get("/api/weather", response_model=WeatherResponse)
def weather(
    latitude: float = Query(default=37.5665, ge=-90, le=90),
    longitude: float = Query(default=126.9780, ge=-180, le=180),
) -> WeatherResponse:
    return fetch_current_weather(latitude, longitude)


DASHBOARD_HTML = r"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="theme-color" content="#f8f5ee">
  <title>myAISky | Weather & Agent Monitoring</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=DM+Mono:wght@400;500&family=Manrope:wght@400;500;600;700;800&family=Noto+Sans+KR:wght@400;500;600;700&display=swap" rel="stylesheet">
  <style>
    :root {
      color-scheme: light;
      --ink: #202b2d;
      --muted: #74807d;
      --line: rgba(32, 43, 45, .12);
      --cream: rgba(248, 245, 238, .94);
      --teal: #287c73;
      --lime: #d6e5a5;
      --coral: #d47c60;
      --charcoal: #20292b;
      font-family: "Manrope", "Noto Sans KR", sans-serif;
    }
    * { box-sizing: border-box; }
    body {
      min-width: 320px;
      min-height: 100vh;
      margin: 0;
      color: var(--ink);
      background-image: linear-gradient(115deg, rgba(14, 38, 48, .26), rgba(31, 54, 57, .08)), url("/images/sky.jpg");
      background-size: cover;
      background-position: center;
      background-attachment: fixed;
    }
    button { font: inherit; }
    .page { width: min(1200px, calc(100% - 48px)); margin: 0 auto; padding: 38px 0 42px; }
    .dashboard {
      overflow: hidden;
      border: 1px solid rgba(255,255,255,.62);
      border-radius: 18px;
      background: var(--cream);
      box-shadow: 0 24px 80px rgba(18, 38, 42, .24);
      backdrop-filter: blur(12px);
      animation: arrive .7s ease-out both;
    }
    .topbar { display: flex; justify-content: space-between; align-items: center; gap: 20px; padding: 30px 34px 26px; border-bottom: 1px solid var(--line); }
    .brand { display: flex; align-items: center; gap: 15px; }
    .brand-mark { display: grid; width: 48px; height: 48px; place-items: center; border-radius: 15px; background: #dce8d9; color: var(--teal); }
    .brand-mark svg { width: 27px; height: 27px; }
    .brand h1 { margin: 0; font-size: 23px; line-height: 1.15; font-weight: 800; letter-spacing: 0; }
    .brand p { margin: 5px 0 0; color: var(--muted); font-size: 12px; letter-spacing: .02em; }
    .active-badge { display: inline-flex; align-items: center; gap: 9px; padding: 10px 13px; border: 1px solid rgba(40,124,115,.19); border-radius: 999px; background: rgba(226,239,222,.78); color: #356a58; font-family: "DM Mono", monospace; font-size: 11px; white-space: nowrap; }
    .active-badge::before { width: 7px; height: 7px; border-radius: 50%; background: #63a36f; content: ""; box-shadow: 0 0 0 4px rgba(99,163,111,.13); }
    main { padding: 25px 34px 30px; }
    .section-heading { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; margin-bottom: 13px; }
    .eyebrow { margin: 0; color: var(--muted); font-family: "DM Mono", monospace; font-size: 10px; text-transform: uppercase; letter-spacing: .13em; }
    .updated { color: var(--muted); font-family: "DM Mono", monospace; font-size: 10px; }
    .stats { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-bottom: 20px; }
    .stat { min-height: 112px; padding: 17px 18px 15px; border: 1px solid var(--line); border-radius: 10px; background: rgba(255,255,255,.57); }
    .stat-label { display: flex; align-items: center; justify-content: space-between; color: var(--muted); font-size: 11px; }
    .stat-index { color: #a0aaa4; font-family: "DM Mono", monospace; font-size: 10px; }
    .stat-value { display: flex; align-items: baseline; gap: 5px; margin-top: 16px; font-size: 27px; line-height: 1; font-weight: 700; }
    .stat-value small { color: var(--muted); font-size: 12px; font-weight: 500; }
    .main-grid { display: grid; grid-template-columns: minmax(0, 1.38fr) minmax(300px, .92fr); gap: 16px; align-items: stretch; }
    .weather-panel { min-width: 0; padding: 21px 22px 18px; border: 1px solid var(--line); border-radius: 11px; background: rgba(255,255,255,.53); }
    .weather-top { display: flex; justify-content: space-between; align-items: flex-start; gap: 14px; }
    .weather-title { margin: 4px 0 0; font-size: 16px; font-weight: 700; }
    .location { color: var(--muted); font-size: 11px; }
    .condition { display: inline-flex; align-items: center; gap: 7px; padding: 7px 10px; border-radius: 7px; background: #e9eee2; color: #526e57; font-size: 11px; }
    .condition::before { width: 7px; height: 7px; border-radius: 50%; background: #83a86c; content: ""; }
    .temperature-row { display: flex; align-items: end; gap: 18px; margin-top: 18px; }
    .temperature { font-size: 57px; line-height: .96; letter-spacing: 0; font-weight: 600; }
    .temperature sup { margin-left: 2px; font-size: 22px; font-weight: 500; }
    .weather-note { max-width: 190px; padding-bottom: 4px; color: var(--muted); font-size: 11px; line-height: 1.65; }
    .chart-wrap { height: 152px; margin-top: 16px; border-top: 1px solid var(--line); }
    #trendChart { display: block; width: 100%; height: 100%; }
    .chart-caption { display: flex; justify-content: space-between; color: var(--muted); font-family: "DM Mono", monospace; font-size: 9px; }
    .logs { display: flex; min-height: 335px; flex-direction: column; overflow: hidden; border-radius: 11px; background: var(--charcoal); color: #eff2e9; }
    .logs-head { display: flex; justify-content: space-between; align-items: center; padding: 20px 19px 15px; border-bottom: 1px solid rgba(255,255,255,.1); }
    .logs-head h2 { margin: 0; font-size: 13px; font-weight: 600; }
    .live-label { display: inline-flex; align-items: center; gap: 7px; color: #b6d59c; font-family: "DM Mono", monospace; font-size: 9px; text-transform: uppercase; letter-spacing: .08em; }
    .live-label::before { width: 6px; height: 6px; border-radius: 50%; background: #99c879; content: ""; }
    .log-list { display: grid; align-content: start; gap: 0; padding: 4px 19px 16px; }
    .log-entry { display: grid; grid-template-columns: 58px 1fr; gap: 10px; padding: 12px 0; border-bottom: 1px solid rgba(255,255,255,.075); font-size: 10px; line-height: 1.55; }
    .log-time { color: #91a19a; font-family: "DM Mono", monospace; }
    .log-message { color: #d1d9d0; }
    .log-message strong { color: #c5dc9c; font-weight: 500; }
    .log-footer { margin-top: auto; padding: 11px 19px; color: #94a49d; background: rgba(0,0,0,.13); font-family: "DM Mono", monospace; font-size: 9px; }
    .control-panel { display: flex; align-items: center; justify-content: space-between; gap: 18px; margin-top: 16px; padding: 17px 19px; border: 1px solid var(--line); border-radius: 11px; background: rgba(235,232,218,.65); }
    .control-copy h2 { margin: 0; font-size: 12px; font-weight: 700; }
    .control-copy p { margin: 4px 0 0; color: var(--muted); font-size: 10px; }
    .control-actions { display: flex; gap: 8px; }
    .action { min-height: 37px; padding: 0 13px; border: 1px solid rgba(32,43,45,.18); border-radius: 7px; background: rgba(255,255,255,.54); color: var(--ink); cursor: pointer; font-size: 10px; font-weight: 600; transition: background .18s ease, transform .18s ease; }
    .action:hover { transform: translateY(-1px); background: white; }
    .action.primary { border-color: var(--teal); background: var(--teal); color: white; }
    .action:disabled { cursor: wait; opacity: .65; }
    .footer { display: flex; justify-content: space-between; gap: 12px; padding: 14px 34px; border-top: 1px solid var(--line); color: var(--muted); font-family: "DM Mono", monospace; font-size: 9px; }
    .footer a { color: #527d72; text-decoration: none; }
    @keyframes arrive { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; transform: translateY(0); } }
    @media (max-width: 780px) {
      .page { width: min(100% - 24px, 620px); padding: 12px 0 20px; }
      .topbar { padding: 22px 20px; }
      main { padding: 20px; }
      .stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .main-grid { grid-template-columns: 1fr; }
      .logs { min-height: 285px; }
      .footer { padding-right: 20px; padding-left: 20px; }
    }
    @media (max-width: 480px) {
      .topbar { align-items: flex-start; }
      .brand { gap: 10px; }
      .brand-mark { width: 40px; height: 40px; border-radius: 12px; }
      .brand h1 { font-size: 20px; }
      .brand p { max-width: 185px; font-size: 10px; }
      .active-badge { gap: 7px; padding: 8px 9px; font-size: 9px; }
      main { padding: 17px 14px 20px; }
      .stat { min-height: 100px; padding: 14px; }
      .stat-value { font-size: 24px; }
      .weather-panel { padding: 18px 16px 15px; }
      .temperature { font-size: 49px; }
      .control-panel { align-items: flex-start; flex-direction: column; }
      .control-actions { width: 100%; }
      .action { flex: 1; padding: 0 8px; }
      .footer { flex-direction: column; gap: 5px; padding: 12px 14px; }
    }
    @media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation-duration: .01ms !important; transition-duration: .01ms !important; } }
  </style>
</head>
<body>
  <div class="page">
    <div class="dashboard">
      <header class="topbar">
        <div class="brand">
          <div class="brand-mark" aria-hidden="true"><svg viewBox="0 0 28 28" fill="none"><path d="M4 17.5c2.2-5.8 5-8.7 8.4-8.7 2.4 0 4.2 1.6 5.3 4.7 1-1.6 2.2-2.4 3.6-2.4 1.4 0 2.4.8 2.9 2.3M3.5 21h20" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/><circle cx="19.4" cy="6.4" r="2.3" fill="#d47c60"/></svg></div>
          <div><h1>myAISky</h1><p>AI Weather &amp; Agent Monitoring Dashboard</p></div>
        </div>
        <div class="active-badge">24/7 Sandbox Active</div>
      </header>
      <main>
        <div class="section-heading"><p class="eyebrow">System overview / Seoul</p><span class="updated" id="lastUpdated">SYNC --:--</span></div>
        <section class="stats" aria-label="현재 기상 통계">
          <article class="stat"><div class="stat-label">현재 기온 <span class="stat-index">01</span></div><div class="stat-value"><span id="statTemp">--</span><small>°C</small></div></article>
          <article class="stat"><div class="stat-label">습도 <span class="stat-index">02</span></div><div class="stat-value"><span id="statHumidity">--</span><small>%</small></div></article>
          <article class="stat"><div class="stat-label">풍속 <span class="stat-index">03</span></div><div class="stat-value"><span id="statWind">--</span><small>km/h</small></div></article>
          <article class="stat"><div class="stat-label">데이터 소스 <span class="stat-index">04</span></div><div class="stat-value" style="font-size:18px"><span id="statSource">연결 중</span></div></article>
        </section>
        <section class="main-grid">
          <article class="weather-panel">
            <div class="weather-top">
              <div><p class="eyebrow">Live weather analysis</p><h2 class="weather-title">실시간 기상 데이터 분석</h2><span class="location">서울 · 대한민국 / 37.57°N, 126.98°E</span></div>
              <span class="condition" id="condition">관측 대기</span>
            </div>
            <div class="temperature-row"><div class="temperature"><span id="mainTemp">--</span><sup>°</sup></div><p class="weather-note" id="weatherNote">최신 관측 데이터를 불러오고 있습니다.</p></div>
            <div class="chart-wrap"><canvas id="trendChart" aria-label="최근 온도 추세"></canvas></div>
            <div class="chart-caption"><span>6H TEMPERATURE TREND</span><span id="chartRange">LIVE OBSERVATION</span></div>
          </article>
          <aside class="logs" aria-label="AI 에이전트 실시간 로그">
            <div class="logs-head"><h2>AI 에이전트 실시간 로그</h2><span class="live-label">Live stream</span></div>
            <div class="log-list" id="logList" aria-live="polite">
              <div class="log-entry"><span class="log-time">--:--:--</span><span class="log-message">대시보드 런타임 초기화 중</span></div>
            </div>
            <div class="log-footer">AGENT NODE / SEOUL-01 &nbsp;·&nbsp; <span id="agentState">INITIALIZING</span></div>
          </aside>
        </section>
        <section class="control-panel">
          <div class="control-copy"><h2>Manual Control Panel</h2><p>데이터 동기화 및 현재 상태 리포트 생성</p></div>
          <div class="control-actions"><button class="action" id="syncButton" type="button">데이터 동기화</button><button class="action primary" id="reportButton" type="button">리포트 생성</button></div>
        </section>
      </main>
      <footer class="footer"><span>MYAISKY / WEATHER INTELLIGENCE</span><span>API <a href="/api/weather">/api/weather</a> &nbsp;·&nbsp; RUN uvicorn app:app --reload</span></footer>
    </div>
  </div>
  <script>
    const history = [];
    const logList = document.getElementById('logList');
    const syncButton = document.getElementById('syncButton');

    function addLog(message, detail = '') {
      const now = new Date();
      const entry = document.createElement('div');
      entry.className = 'log-entry';
      const time = document.createElement('span');
      time.className = 'log-time';
      time.textContent = now.toLocaleTimeString('ko-KR', { hour12: false });
      const text = document.createElement('span');
      text.className = 'log-message';
      text.textContent = message + (detail ? ' · ' + detail : '');
      entry.append(time, text);
      logList.prepend(entry);
      while (logList.children.length > 6) logList.lastElementChild.remove();
    }

    function drawTrend(value) {
      const canvas = document.getElementById('trendChart');
      const bounds = canvas.getBoundingClientRect();
      const ratio = window.devicePixelRatio || 1;
      canvas.width = Math.max(1, Math.floor(bounds.width * ratio));
      canvas.height = Math.max(1, Math.floor(bounds.height * ratio));
      const ctx = canvas.getContext('2d');
      ctx.scale(ratio, ratio);
      const width = bounds.width;
      const height = bounds.height;
      const points = history.slice(-12);
      while (points.length < 5) points.unshift(value == null ? 0 : value);
      const numbers = points.filter(Number.isFinite);
      const low = Math.min(...numbers) - 2;
      const high = Math.max(...numbers) + 2;
      const coords = points.map((point, index) => ({
        x: 4 + index * (width - 8) / Math.max(1, points.length - 1),
        y: height - 12 - ((point - low) / Math.max(1, high - low)) * (height - 28)
      }));
      ctx.strokeStyle = 'rgba(32,43,45,.09)';
      ctx.lineWidth = 1;
      for (let row = 1; row <= 3; row++) {
        const y = row * height / 4;
        ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(width, y); ctx.stroke();
      }
      if (numbers.length < 2) return;
      const gradient = ctx.createLinearGradient(0, 0, 0, height);
      gradient.addColorStop(0, 'rgba(40,124,115,.22)');
      gradient.addColorStop(1, 'rgba(40,124,115,0)');
      ctx.beginPath();
      coords.forEach((point, index) => index ? ctx.lineTo(point.x, point.y) : ctx.moveTo(point.x, point.y));
      ctx.lineTo(coords[coords.length - 1].x, height);
      ctx.lineTo(coords[0].x, height);
      ctx.closePath(); ctx.fillStyle = gradient; ctx.fill();
      ctx.beginPath();
      coords.forEach((point, index) => index ? ctx.lineTo(point.x, point.y) : ctx.moveTo(point.x, point.y));
      ctx.strokeStyle = '#287c73'; ctx.lineWidth = 2; ctx.lineJoin = 'round'; ctx.stroke();
      const latest = coords[coords.length - 1];
      ctx.beginPath(); ctx.arc(latest.x, latest.y, 3.5, 0, Math.PI * 2); ctx.fillStyle = '#d47c60'; ctx.fill();
    }

    async function syncWeather() {
      syncButton.disabled = true;
      syncButton.textContent = '동기화 중';
      try {
        const response = await fetch('/api/weather');
        const data = await response.json();
        document.getElementById('statTemp').textContent = data.current_temperature_c ?? '--';
        document.getElementById('mainTemp').textContent = data.current_temperature_c ?? '--';
        document.getElementById('statHumidity').textContent = data.humidity_percent ?? '--';
        document.getElementById('statWind').textContent = data.wind_speed_kmh ?? '--';
        document.getElementById('statSource').textContent = data.status === 'live' ? data.source : '대기 중';
        document.getElementById('condition').textContent = data.condition;
        document.getElementById('weatherNote').textContent = data.status === 'live'
          ? '기상 관측망에서 데이터를 수신했습니다. 정기 동기화가 활성화되어 있습니다.'
          : '기상 서버에 연결할 수 없습니다. 잠시 후 다시 동기화합니다.';
        document.getElementById('lastUpdated').textContent = 'SYNC ' + new Date().toLocaleTimeString('ko-KR', { hour12: false, hour: '2-digit', minute: '2-digit' });
        document.getElementById('agentState').textContent = data.status === 'live' ? 'NOMINAL' : 'RETRYING';
        if (data.current_temperature_c != null) history.push(data.current_temperature_c);
        drawTrend(data.current_temperature_c);
        addLog(data.status === 'live' ? '기상 데이터 동기화 완료' : '기상 API 연결 재시도 대기', data.condition);
      } catch (error) {
        document.getElementById('statSource').textContent = '오프라인';
        document.getElementById('agentState').textContent = 'OFFLINE';
        addLog('API 응답을 확인할 수 없습니다', '다음 주기에 재시도');
      } finally {
        syncButton.disabled = false;
        syncButton.textContent = '데이터 동기화';
      }
    }

    syncButton.addEventListener('click', syncWeather);
    document.getElementById('reportButton').addEventListener('click', async () => {
      const response = await fetch('/api/weather');
      const report = { project: 'myAISky', generated_at: new Date().toISOString(), weather: await response.json() };
      const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' }));
      const link = document.createElement('a');
      link.href = url; link.download = 'myAISky-weather-report.json'; link.click();
      URL.revokeObjectURL(url);
      addLog('상태 리포트 생성 완료', 'JSON export');
    });
    window.addEventListener('resize', () => drawTrend(history.at(-1)));
    syncWeather();
    window.setInterval(syncWeather, 60000);
  </script>
</body>
</html>"""


if __name__ == "__main__":
    print("Run the dashboard with: uvicorn app:app --reload")