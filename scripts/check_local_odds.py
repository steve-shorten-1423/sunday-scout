#!/usr/bin/env python3
"""Verify the local server serves the public Odds Board snapshot."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen
import json
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import server  # noqa: E402


FIXTURE = {
    "fetched_at": "2026-12-30T21:17:04Z",
    "source": "oddize",
    "status": "ok",
    "books": [{"code": "dk", "name": "DraftKings", "short": "DK"}],
    "events": [
        {
            "event_id": "202612310CIN",
            "away_team": "BAL",
            "home_team": "CIN",
            "week": 17,
            "season": 2026,
            "gameday": "2026-12-31",
        }
    ],
}
LOCAL_FIXTURE = {
    "fetched_at": "2026-12-01T00:00:00Z",
    "source": "oddize",
    "status": "ok",
    "books": [],
    "events": [{"event_id": "local-only", "away_team": "KC", "home_team": "BUF"}],
}


def fail(message):
    raise SystemExit(message)


class OddsFeedHandler(BaseHTTPRequestHandler):
    payload = json.dumps(FIXTURE).encode("utf-8")
    status = 200
    delay = 0
    hits = 0

    def log_message(self, format, *args):
        return

    def do_GET(self):
        type(self).hits += 1
        if self.delay:
            time.sleep(self.delay)
        body = self.payload
        self.send_response(self.status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def reset_server_state(odds_path, disk_cache, public_url, timeout=2, ttl=300):
    server.ODDS_PATH = Path(odds_path)
    server.ODDS_DISK_CACHE = Path(disk_cache)
    server.PUBLIC_ODDS_URL = public_url
    server.ODDS_TIMEOUT = timeout
    server.ODDS_CACHE_TTL = ttl
    with server.ODDS_CACHE_LOCK:
        server.ODDS_CACHE["content"] = None
        server.ODDS_CACHE["expires"] = 0.0
    OddsFeedHandler.hits = 0
    OddsFeedHandler.status = 200
    OddsFeedHandler.delay = 0
    OddsFeedHandler.payload = json.dumps(FIXTURE).encode("utf-8")


def start_feed():
    feed = ThreadingHTTPServer(("127.0.0.1", 0), OddsFeedHandler)
    thread = threading.Thread(target=feed.serve_forever, daemon=True)
    thread.start()
    host, port = feed.server_address
    return feed, f"http://{host}:{port}/odds.json"


def start_app():
    app = ThreadingHTTPServer(("127.0.0.1", 0), server.SundayScoutHandler)
    thread = threading.Thread(target=app.serve_forever, daemon=True)
    thread.start()
    host, port = app.server_address
    return app, f"http://{host}:{port}"


def get_json(url):
    with urlopen(url, timeout=5) as response:
        if response.status != 200:
            fail(f"{url} returned HTTP {response.status}")
        return json.loads(response.read().decode("utf-8"))


def stop(httpd):
    httpd.shutdown()
    httpd.server_close()


def check_missing_local_file_uses_public_feed():
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        feed, feed_url = start_feed()
        reset_server_state(tmp_path / "missing" / "odds.json", tmp_path / "cache.json", feed_url)
        app, base = start_app()
        try:
            payload = get_json(f"{base}/api/odds")
            if payload.get("events", [{}])[0].get("event_id") != "202612310CIN":
                fail(f"Missing local odds.json should use the public feed, got {payload}")
            again = get_json(f"{base}/data/odds.json")
            if again.get("fetched_at") != FIXTURE["fetched_at"]:
                fail("/data/odds.json should return the same public snapshot")
            if OddsFeedHandler.hits != 1:
                fail(f"Successful public odds should be cached, feed hits={OddsFeedHandler.hits}")
        finally:
            stop(app)
            stop(feed)


def check_cache_expires_and_refetches():
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        feed, feed_url = start_feed()
        reset_server_state(
            tmp_path / "missing-odds.json",
            tmp_path / "cache.json",
            feed_url,
            ttl=0.2,
        )
        try:
            first = json.loads(server.load_odds_bytes().decode("utf-8"))
            time.sleep(0.3)
            second = json.loads(server.load_odds_bytes().decode("utf-8"))
            if first["events"][0]["event_id"] != "202612310CIN" or second["events"][0]["event_id"] != "202612310CIN":
                fail("Cache refresh lost the public odds events")
            if OddsFeedHandler.hits != 2:
                fail(f"Expired odds cache should refetch the public feed, hits={OddsFeedHandler.hits}")
        finally:
            stop(feed)


def check_offline_falls_back_to_disk_then_local_then_empty():
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        missing = tmp_path / "no-data" / "odds.json"
        cache_path = tmp_path / "cache.json"
        local_path = tmp_path / "odds.json"
        reset_server_state(missing, cache_path, "http://127.0.0.1:1/odds.json", timeout=1)

        cache_path.write_text(json.dumps(FIXTURE), encoding="utf-8")
        payload = json.loads(server.load_odds_bytes().decode("utf-8"))
        if payload.get("events", [{}])[0].get("event_id") != "202612310CIN":
            fail(f"Offline fallback should reuse the disk cache, got {payload}")

        cache_path.unlink()
        local_path.write_text(json.dumps(LOCAL_FIXTURE), encoding="utf-8")
        reset_server_state(local_path, cache_path, "http://127.0.0.1:1/odds.json", timeout=1)
        payload = json.loads(server.load_odds_bytes().decode("utf-8"))
        if payload.get("events", [{}])[0].get("event_id") != "local-only":
            fail(f"Offline fallback should use local data/odds.json, got {payload}")

        reset_server_state(missing, cache_path, "http://127.0.0.1:1/odds.json", timeout=1)
        payload = json.loads(server.load_odds_bytes().decode("utf-8"))
        if payload.get("status") != "unavailable" or payload.get("events") != []:
            fail(f"Offline with no cache should return the empty snapshot, got {payload}")


def check_invalid_public_payload_falls_back():
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        feed, feed_url = start_feed()
        local_path = tmp_path / "odds.json"
        local_path.write_text(json.dumps(LOCAL_FIXTURE), encoding="utf-8")
        reset_server_state(local_path, tmp_path / "cache.json", feed_url)
        OddsFeedHandler.payload = b'{"status":"ok"}'
        try:
            payload = json.loads(server.load_odds_bytes().decode("utf-8"))
            if payload.get("events", [{}])[0].get("event_id") != "local-only":
                fail(f"Invalid public odds JSON should fall back to the local file, got {payload}")
        finally:
            stop(feed)


def check_timeout_falls_back():
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        feed, feed_url = start_feed()
        cache_path = tmp_path / "cache.json"
        cache_path.write_text(json.dumps(FIXTURE), encoding="utf-8")
        reset_server_state(tmp_path / "missing.json", cache_path, feed_url, timeout=0.3)
        OddsFeedHandler.delay = 2
        started = time.time()
        try:
            payload = json.loads(server.load_odds_bytes().decode("utf-8"))
        finally:
            stop(feed)
        elapsed = time.time() - started
        if elapsed > 1.5:
            fail(f"Odds download timeout was not enforced ({elapsed:.2f}s)")
        if payload.get("events", [{}])[0].get("event_id") != "202612310CIN":
            fail(f"Timed-out public odds should fall back to cache, got {payload}")


def check_stale_memory_cache_used_when_refresh_fails():
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        feed, feed_url = start_feed()
        reset_server_state(tmp_path / "missing.json", tmp_path / "cache.json", feed_url, ttl=0.1)
        try:
            first = json.loads(server.load_odds_bytes().decode("utf-8"))
        finally:
            stop(feed)
        time.sleep(0.15)
        server.PUBLIC_ODDS_URL = "http://127.0.0.1:1/odds.json"
        server.ODDS_TIMEOUT = 1
        payload = json.loads(server.load_odds_bytes().decode("utf-8"))
        if first["events"][0]["event_id"] != payload["events"][0]["event_id"]:
            fail("A failed refresh should keep serving the last good in-memory odds")


def main():
    source = (ROOT / "server.py").read_text(encoding="utf-8")
    if "https://steve-shorten-1423.github.io/sunday-scout/data/odds.json" not in source:
        fail("server.py is missing the public Odds Board feed URL")
    if "ODDIZE_API_KEY" in source:
        fail("server.py should not require an Oddize API key")
    check_missing_local_file_uses_public_feed()
    check_cache_expires_and_refetches()
    check_offline_falls_back_to_disk_then_local_then_empty()
    check_invalid_public_payload_falls_back()
    check_timeout_falls_back()
    check_stale_memory_cache_used_when_refresh_fails()
    print("Local odds feed checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
