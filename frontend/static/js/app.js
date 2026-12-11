const history = [];
const logList = document.getElementById('logList');
const syncButton = document.getElementById('syncButton');
const storeButton = document.getElementById('storeButton');
const logCount = document.getElementById('logCount');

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

const SYNC_LOG = {
  live: '기상청 실황 동기화 완료',
  cached: '기상청 장애 · 마지막 정상값으로 자가 복구',
  fallback: '기상청 응답 지연 · 대체 데이터원 사용',
  unavailable: '기상 API 연결 재시도 대기'
};

const WEATHER_NOTE = {
  live: '기상청 초단기실황에서 데이터를 수신했습니다. 1분 주기 동기화가 활성화되어 있습니다.',
  cached: '기상청 연결이 끊겨 마지막 정상 관측값을 유지하고 있습니다. 복구되면 자동 갱신됩니다.',
  fallback: '기상청 응답을 받지 못해 대체 데이터원으로 표시 중입니다.',
  unavailable: '기상 서버에 연결할 수 없습니다. 잠시 후 다시 동기화합니다.'
};

const AGENT_STATE = { live: 'NOMINAL', cached: 'SELF-HEALED', fallback: 'DEGRADED', unavailable: 'RETRYING' };

function setStat(id, value, unit = '') {
  const node = document.getElementById(id);
  const missing = value == null || value === '';
  node.textContent = missing ? '--' : value + unit;
  node.classList.toggle('is-pending', missing);
}

function formatBaseTime(data) {
  if (!data.base_time) {
    return data.observed_at ? data.observed_at.slice(11, 16) : '--:--';
  }
  const hhmm = String(data.base_time).padStart(4, '0');
  return `${hhmm.slice(0, 2)}:${hhmm.slice(2, 4)}`;
}

function render(data) {
  const status = data.status || 'unavailable';

  setStat('statTemp', data.current_temperature_c);
  setStat('statHumidity', data.humidity_percent);
  setStat('statWind', data.wind_speed_kmh);
  setStat('statRain', data.precipitation_mm);
  document.getElementById('mainTemp').textContent = data.current_temperature_c ?? '--';

  const condition = document.getElementById('condition');
  condition.textContent = data.condition;
  condition.classList.toggle('is-stale', status !== 'live');

  const sourceLabel = data.source ?? '연결 중';
  document.getElementById('statSource').textContent = data.from_cache
    ? sourceLabel + ' (캐시)'
    : sourceLabel;
  document.getElementById('baseTime').textContent = formatBaseTime(data);
  document.getElementById('storeState').textContent = data.stored
    ? `적재 #${data.stored_log_id}`
    : (data.stored_log_id ? `최신 #${data.stored_log_id}` : '대기');

  document.getElementById('weatherNote').textContent = data.detail && status !== 'live'
    ? WEATHER_NOTE[status] + ' (' + data.detail.slice(0, 80) + ')'
    : WEATHER_NOTE[status];
  document.getElementById('lastUpdated').textContent = 'SYNC ' + new Date().toLocaleTimeString('ko-KR', { hour12: false, hour: '2-digit', minute: '2-digit' });
  document.getElementById('agentState').textContent = AGENT_STATE[status] ?? 'RETRYING';
}

async function syncWeather() {
  syncButton.disabled = true;
  syncButton.textContent = '동기화 중';
  try {
    const response = await fetch('/api/weather');
    const data = await response.json();
    render(data);
    if (data.current_temperature_c != null) history.push(data.current_temperature_c);
    drawTrend(data.current_temperature_c);
    addLog(SYNC_LOG[data.status] ?? '기상 데이터 동기화', data.condition);
    if (data.stored) {
      addLog('SQLite 자동 적재', `#${data.stored_log_id} ${data.current_temperature_c}°C`);
    }
    await refreshLogCount();
  } catch (error) {
    document.getElementById('statSource').textContent = '오프라인';
    document.getElementById('agentState').textContent = 'OFFLINE';
    addLog('API 응답을 확인할 수 없습니다', '다음 주기에 재시도');
  } finally {
    syncButton.disabled = false;
    syncButton.textContent = '데이터 동기화';
  }
}

async function refreshLogCount() {
  try {
    const response = await fetch('/health');
    const data = await response.json();
    logCount.textContent = data.logs ?? '--';
  } catch (error) {
    logCount.textContent = '--';
  }
}

async function storeWeather() {
  storeButton.disabled = true;
  storeButton.textContent = '적재 중';
  try {
    const response = await fetch('/api/weather/collect', { method: 'POST' });
    if (!response.ok) {
      const detail = await response.json().catch(() => ({}));
      throw new Error(detail.detail || 'SQLite 적재 실패');
    }
    const row = await response.json();
    addLog('SQLite 적재 완료', `#${row.id} ${row.temperature}°C / ${row.condition}`);
    await refreshLogCount();
  } catch (error) {
    addLog('SQLite 적재 실패', error.message);
  } finally {
    storeButton.disabled = false;
    storeButton.textContent = 'DB 적재';
  }
}

storeButton.addEventListener('click', storeWeather);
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
refreshLogCount();
window.setInterval(syncWeather, 60000);
