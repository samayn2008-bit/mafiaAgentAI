from concurrent.futures import ThreadPoolExecutor
from app.services.gemini_rate_limit import LIMIT, WINDOW_SECONDS, reserve


def test_shared_rolling_limit_and_window_reset(tmp_path):
    db = tmp_path / 'requests.sqlite'
    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(lambda _: reserve(db, now=1000.0), range(30)))
    assert results.count(0.0) == LIMIT
    assert all(delay == WINDOW_SECONDS for delay in results if delay)
    assert reserve(db, now=1000 + WINDOW_SECONDS - 0.1) > 0
    assert reserve(db, now=1000 + WINDOW_SECONDS) == 0
