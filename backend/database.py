"""SQLite 적재 허브.

`backend/weather_logs.db` 를 자동 생성하고, 기상 로그를
파라미터 바인딩으로 안전하게 적재/조회한다.
"""

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator, List, Optional, Tuple

KST = timezone(timedelta(hours=9))

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "weather_logs.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS weather_logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    temperature REAL    NOT NULL,
    condition   TEXT    NOT NULL,
    timestamp   TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_weather_logs_timestamp
    ON weather_logs (timestamp DESC);
"""


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    """커밋/롤백과 close 를 보장하는 커넥션 컨텍스트."""
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA foreign_keys=ON")
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db() -> Path:
    """DB 파일과 테이블을 없으면 생성한다."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with get_connection() as connection:
        connection.executescript(SCHEMA)
    return DB_PATH


def _now_iso() -> str:
    """KST 기준 ISO8601 문자열 (기상청 발표 시각과 동일 기준)."""
    return datetime.now(KST).isoformat(timespec="seconds")


def insert_log(temperature: float, condition: str, timestamp: Optional[str] = None) -> dict:
    """기상 로그 1건을 적재하고 저장된 행을 돌려준다."""
    recorded_at = timestamp or _now_iso()
    with get_connection() as connection:
        cursor = connection.execute(
            "INSERT INTO weather_logs (temperature, condition, timestamp) VALUES (?, ?, ?)",
            (float(temperature), str(condition), recorded_at),
        )
        new_id = cursor.lastrowid
    return {
        "id": new_id,
        "temperature": float(temperature),
        "condition": str(condition),
        "timestamp": recorded_at,
    }


def list_logs(limit: int = 50, offset: int = 0) -> List[dict]:
    """최신 로그부터 조회한다."""
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT id, temperature, condition, timestamp"
            " FROM weather_logs ORDER BY id DESC LIMIT ? OFFSET ?",
            (int(limit), int(offset)),
        ).fetchall()
    return [dict(row) for row in rows]


def get_log(log_id: int) -> Optional[dict]:
    """단일 로그를 조회한다. 없으면 None."""
    with get_connection() as connection:
        row = connection.execute(
            "SELECT id, temperature, condition, timestamp FROM weather_logs WHERE id = ?",
            (int(log_id),),
        ).fetchone()
    return dict(row) if row else None


def delete_log(log_id: int) -> int:
    """단일 로그를 삭제하고 삭제된 행 수를 돌려준다."""
    with get_connection() as connection:
        cursor = connection.execute(
            "DELETE FROM weather_logs WHERE id = ?",
            (int(log_id),),
        )
        return cursor.rowcount


def find_by_timestamp(timestamp: str) -> Optional[dict]:
    """같은 관측 시각의 로그가 이미 있는지 확인한다."""
    with get_connection() as connection:
        row = connection.execute(
            "SELECT id, temperature, condition, timestamp"
            " FROM weather_logs WHERE timestamp = ? ORDER BY id DESC LIMIT 1",
            (str(timestamp),),
        ).fetchone()
    return dict(row) if row else None


def insert_log_if_new(
    temperature: float,
    condition: str,
    timestamp: Optional[str] = None,
) -> Tuple[dict, bool]:
    """같은 관측 시각이 없을 때만 적재한다.

    기상청 초단기실황은 1시간 단위로 갱신되는데 대시보드는 1분마다 폴링하므로,
    관측 시각을 기준으로 중복 적재를 막아 테이블이 같은 값으로 불어나지 않게 한다.

    Returns:
        (저장된 행, 이번 호출로 새로 적재되었는지)
    """
    recorded_at = timestamp or _now_iso()
    existing = find_by_timestamp(recorded_at)
    if existing is not None:
        return existing, False
    return insert_log(temperature, condition, recorded_at), True


def latest_log() -> Optional[dict]:
    """가장 최근 적재 로그."""
    rows = list_logs(limit=1)
    return rows[0] if rows else None


def count_logs() -> int:
    with get_connection() as connection:
        row = connection.execute("SELECT COUNT(*) AS total FROM weather_logs").fetchone()
    return int(row["total"])
