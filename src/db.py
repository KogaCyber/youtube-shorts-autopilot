import sqlite3
import hashlib
from datetime import date, datetime
from pathlib import Path


def get_db(db_path: str = "data/shorts.db") -> sqlite3.Connection:
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    _migrate(conn)
    return conn


def _migrate(conn: sqlite3.Connection):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS videos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            language TEXT NOT NULL,
            topic TEXT,
            script_text TEXT,
            script_hash TEXT,
            title TEXT,
            description TEXT,
            tags TEXT,
            audio_path TEXT,
            subtitle_path TEXT,
            video_path TEXT,
            final_path TEXT,
            youtube_id TEXT,
            youtube_url TEXT,
            status TEXT DEFAULT 'draft',
            error_msg TEXT,
            created_at TEXT DEFAULT (datetime('now')),
            uploaded_at TEXT
        );

        CREATE TABLE IF NOT EXISTS pexels_cache (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            query TEXT NOT NULL,
            video_url TEXT NOT NULL,
            local_path TEXT,
            width INTEGER,
            height INTEGER,
            duration REAL,
            downloaded_at TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS daily_quota (
            date TEXT PRIMARY KEY,
            uploads_count INTEGER DEFAULT 0
        );

        CREATE INDEX IF NOT EXISTS idx_videos_status ON videos(status);
        CREATE INDEX IF NOT EXISTS idx_videos_hash ON videos(script_hash);
        CREATE INDEX IF NOT EXISTS idx_pexels_query ON pexels_cache(query);
    """)
    conn.commit()


def script_hash(text: str) -> str:
    return hashlib.sha256(text.strip().lower().encode()).hexdigest()[:16]


def script_exists(conn: sqlite3.Connection, text: str) -> bool:
    h = script_hash(text)
    row = conn.execute("SELECT 1 FROM videos WHERE script_hash = ?", (h,)).fetchone()
    return row is not None


def create_video(conn: sqlite3.Connection, language: str, topic: str, script_text: str,
                 title: str, description: str, tags: list[str]) -> int:
    cur = conn.execute(
        """INSERT INTO videos (language, topic, script_text, script_hash, title, description, tags)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (language, topic, script_text, script_hash(script_text), title, description, ",".join(tags))
    )
    conn.commit()
    return cur.lastrowid


def update_status(conn: sqlite3.Connection, video_id: int, status: str, **kwargs):
    sets = ["status = ?"]
    vals = [status]
    for k, v in kwargs.items():
        sets.append(f"{k} = ?")
        vals.append(v)
    vals.append(video_id)
    conn.execute(f"UPDATE videos SET {', '.join(sets)} WHERE id = ?", vals)
    conn.commit()


def get_pending_uploads(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM videos WHERE status = 'rendered' ORDER BY created_at").fetchall()
    return [dict(r) for r in rows]


def check_quota(conn: sqlite3.Connection, d: date | None = None) -> int:
    d = d or date.today()
    row = conn.execute("SELECT uploads_count FROM daily_quota WHERE date = ?", (d.isoformat(),)).fetchone()
    used = row["uploads_count"] if row else 0
    return max(0, 6 - used)


def increment_quota(conn: sqlite3.Connection, d: date | None = None):
    d = d or date.today()
    conn.execute(
        """INSERT INTO daily_quota (date, uploads_count) VALUES (?, 1)
           ON CONFLICT(date) DO UPDATE SET uploads_count = uploads_count + 1""",
        (d.isoformat(),)
    )
    conn.commit()


def cache_pexels(conn: sqlite3.Connection, query: str, video_url: str, local_path: str,
                 width: int = 0, height: int = 0, duration: float = 0):
    conn.execute(
        "INSERT INTO pexels_cache (query, video_url, local_path, width, height, duration) VALUES (?, ?, ?, ?, ?, ?)",
        (query, video_url, local_path, width, height, duration)
    )
    conn.commit()


def get_cached_pexels(conn: sqlite3.Connection, query: str, orientation: str = "portrait") -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM pexels_cache WHERE query = ? ORDER BY downloaded_at DESC",
        (query,)
    ).fetchall()
    return [dict(r) for r in rows]
