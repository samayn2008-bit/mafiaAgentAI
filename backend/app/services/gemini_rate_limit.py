"""Coordinate Gemini request attempts across local backend processes and restarts."""
import asyncio
from pathlib import Path
import sqlite3
import time

# Leave one request of headroom and keep a small boundary margin.
LIMIT = 14
WINDOW_SECONDS = 61.0
DB_PATH = Path(__file__).resolve().parents[2] / 'data' / 'private' / 'gemini-rate-limit.sqlite3'


def reserve(path=DB_PATH, now=None):
    """Atomically reserve one request or return the seconds until a slot opens."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path, timeout=5, isolation_level=None) as db:
        db.execute('CREATE TABLE IF NOT EXISTS requests (sent_at REAL NOT NULL)')
        db.execute('BEGIN IMMEDIATE')
        current = time.time() if now is None else now
        db.execute('DELETE FROM requests WHERE sent_at <= ?', (current - WINDOW_SECONDS,))
        count, earliest = db.execute('SELECT COUNT(*), MIN(sent_at) FROM requests').fetchone()
        if count >= LIMIT:
            db.execute('COMMIT')
            return max(0.01, earliest + WINDOW_SECONDS - current)
        db.execute('INSERT INTO requests (sent_at) VALUES (?)', (current,))
        db.execute('COMMIT')
        return 0.0


async def acquire():
    while True:
        delay = reserve()
        if not delay:
            return
        await asyncio.sleep(delay)
