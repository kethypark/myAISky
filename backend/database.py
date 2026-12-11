"""SQLite 적재 허브.

`backend/weather_logs.db` 를 자동 생성하고, 기상 로그를
파라미터 바인딩으로 안전하게 적재/조회한다.
"""

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, List, Optional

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


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def insert_log(temperature: float, condition: str, timestamp: Optional[str] = None) -> dict:
    """기상 로그 1건을 적재하고 저장된 행을 돌려준다."""
    recorded_at = timestamp or _utc_now()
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


def count_logs() -> int:
    with get_connection() as connection:
        row = connection.execute("SELECT COUNT(*) AS total FROM weather_logs").fetchone()
    return int(row["total"])
