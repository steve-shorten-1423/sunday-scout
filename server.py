"""Serve Sunday Scout locally and proxy its allowlisted public nflverse CSVs."""

from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import sys
import tempfile
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen
import webbrowser


ROOT = Path(__file__).resolve().parent
ODDS_PATH = ROOT / "data" / "odds.json"
# The published GitHub Pages snapshot. The local runtime copy has no data folder
# and no Oddize key, so the Odds Board reads the same file the public site uses.
PUBLIC_ODDS_URL = "https://steve-shorten-1423.github.io/sunday-scout/data/odds.json"
ODDS_TIMEOUT = 15
ODDS_CACHE_TTL = 300
ODDS_MAX_BYTES = 2_000_000
ODDS_DISK_CACHE = Path(tempfile.gettempdir()) / "sunday-scout-odds-cache.json"
EMPTY_ODDS = {
    "fetched_at": None,
    "source": "oddize",
    "status": "unavailable",
    "reason": "missing_file",
    "books": [],
    "events": [],
}
SCHEDULE_URL = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
TEAMS_URL = "https://raw.githubusercontent.com/nflverse/nflverse-pbp/master/teams_colors_logos.csv"
STATS_URL = "https://github.com/nflverse/nflverse-data/releases/download/stats_team/stats_team_week_{season}.csv"
INJURIES_URL = "https://github.com/nflverse/nflverse-data/releases/download/injuries/injuries_{season}.csv"
WEATHER_CACHE = {}
ODDS_CACHE = {"expires": 0.0, "content": None}
ODDS_CACHE_LOCK = threading.Lock()


def parse_odds_bytes(content):
    payload = json.loads(content.decode("utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("events"), list):
        raise ValueError("Odds snapshot is missing an events list")
    return payload


def read_odds_file(path):
    if not path.is_file():
        return None
    try:
        content = path.read_bytes()
        parse_odds_bytes(content)
        return content
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return None


def write_odds_disk_cache(content):
    try:
        ODDS_DISK_CACHE.write_bytes(content)
    except OSError:
        pass


def fetch_public_odds():
    request = Request(
        PUBLIC_ODDS_URL,
        headers={"User-Agent": "SundayScout-local/1.0", "Accept": "application/json"},
    )
    with urlopen(request, timeout=ODDS_TIMEOUT) as response:
        content = response.read(ODDS_MAX_BYTES + 1)
    if len(content) > ODDS_MAX_BYTES:
        raise ValueError("Public odds snapshot is too large")
    parse_odds_bytes(content)
    return content


def cached_odds_bytes(*, allow_stale=False):
    now = time.time()
    with ODDS_CACHE_LOCK:
        content = ODDS_CACHE["content"]
        expires = ODDS_CACHE["expires"]
    if content and (allow_stale or expires > now):
        return content
    return None


def store_odds_cache(content):
    with ODDS_CACHE_LOCK:
        ODDS_CACHE["content"] = content
        ODDS_CACHE["expires"] = time.time() + ODDS_CACHE_TTL
    write_odds_disk_cache(content)


def load_odds_bytes():
    """Return the Odds Board snapshot for the local server.

    Prefer the live public GitHub Pages feed so a runtime-only install with no
    data/ folder still matches the published site. Cache successful downloads,
    and if the network is down fall back to the last good copy or a local file.
    """
    fresh = cached_odds_bytes()
    if fresh:
        return fresh
    try:
        content = fetch_public_odds()
        store_odds_cache(content)
        return content
    except (HTTPError, URLError, TimeoutError, OSError, ValueError, UnicodeDecodeError, json.JSONDecodeError):
        stale = cached_odds_bytes(allow_stale=True)
        if stale:
            return stale
        disk = read_odds_file(ODDS_DISK_CACHE)
        if disk:
            return disk
        local = read_odds_file(ODDS_PATH)
        if local:
            return local
        return json.dumps(EMPTY_ODDS).encode("utf-8")


class SundayScoutHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def send_odds(self):
        content = load_odds_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        parsed = urlsplit(self.path)
        if parsed.path in {"/api/odds", "/data/odds.json"}:
            return self.send_odds()
        if parsed.path == "/api/weather":
            params = parse_qs(parsed.query)
            try:
                latitude = float(params.get("lat", [""])[0])
                longitude = float(params.get("lon", [""])[0])
                date = params.get("date", [""])[0]
                hour = int(params.get("hour", [""])[0])
                from datetime import date as date_type
                date_type.fromisoformat(date)
                if not (-90 <= latitude <= 90 and -180 <= longitude <= 180 and 0 <= hour <= 23):
                    raise ValueError
            except (TypeError, ValueError):
                return self.send_error(400, "A valid location, date, and kickoff hour are required")

            from datetime import datetime, timezone
            cache_key = (round(latitude, 3), round(longitude, 3), date, hour)
            cached = WEATHER_CACHE.get(cache_key)
            if cached and (cached[0] is None or cached[0] > datetime.now(timezone.utc).timestamp()):
                content = cached[1]
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
                return

            historical = date < datetime.now().date().isoformat()
            base = "https://archive-api.open-meteo.com/v1/archive" if historical else "https://api.open-meteo.com/v1/forecast"
            query = urlencode({"latitude": latitude, "longitude": longitude, "start_date": date, "end_date": date,
                               "hourly": "temperature_2m,weather_code,wind_speed_10m,precipitation", "timezone": "auto",
                               "temperature_unit": "fahrenheit", "wind_speed_unit": "mph"})
            try:
                request = Request(f"{base}?{query}", headers={"User-Agent": "SundayScout-local/1.0"})
                with urlopen(request, timeout=20) as response:
                    import json
                    payload = json.loads(response.read())
                times = payload.get("hourly", {}).get("time", [])
                temps = payload.get("hourly", {}).get("temperature_2m", [])
                codes = payload.get("hourly", {}).get("weather_code", [])
                winds = payload.get("hourly", {}).get("wind_speed_10m", [])
                precips = payload.get("hourly", {}).get("precipitation", [])
                if not times or not temps or not codes:
                    raise ValueError("Weather data is not available for this game time")
                index = min(range(len(times)), key=lambda i: abs(int(times[i][11:13]) - hour))
                wind = winds[index] if index < len(winds) else None
                precip = precips[index] if index < len(precips) else None
                result = json.dumps({"temperature": temps[index], "code": codes[index], "wind": wind, "precip": precip, "time": times[index], "historical": historical}).encode("utf-8")
                expiry = None if historical else datetime.now(timezone.utc).timestamp() + 900
                WEATHER_CACHE[cache_key] = (expiry, result)
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(result)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(result)
            except (HTTPError, URLError, TimeoutError, OSError, ValueError, KeyError, IndexError) as error:
                self.send_error(502, f"Could not reach public game-time weather: {error}")
            return
        if parsed.path not in {"/api/schedule", "/api/teams", "/api/stats", "/api/injuries"}:
            return super().do_GET()

        if parsed.path == "/api/schedule":
            source_url = SCHEDULE_URL
            label = "schedule"
        elif parsed.path == "/api/teams":
            source_url = TEAMS_URL
            label = "team logos"
        else:
            params = parse_qs(parsed.query)
            raw_season = params.get("season", [""])[0]
            if not raw_season.isdigit() or not 1999 <= int(raw_season) <= 2100:
                return self.send_error(400, "A valid season is required")
            season = int(raw_season)
            if parsed.path == "/api/stats":
                source_url = STATS_URL.format(season=season)
                label = "team stats"
            else:
                if season < 2009:
                    return self.send_error(400, "Injury reports are available from 2009 onward")
                source_url = INJURIES_URL.format(season=season)
                label = "injury reports"

        try:
            request = Request(source_url, headers={"User-Agent": "SundayScout-local/1.0"})
            with urlopen(request, timeout=30) as response:
                content = response.read()
        except HTTPError as error:
            self.send_error(error.code, f"The public {label} source returned HTTP {error.code}")
            return
        except (URLError, TimeoutError, OSError) as error:
            self.send_error(502, f"Could not reach the public {label} source: {error}")
            return

        self.send_response(200)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)


if __name__ == "__main__":
    address = ("127.0.0.1", 8000)
    try:
        server = ThreadingHTTPServer(address, SundayScoutHandler)
    except OSError as error:
        print(f"Sunday Scout could not start on port {address[1]}: {error}")
        print("Another program may already be using that port.")
        sys.exit(1)
    print(f"Sunday Scout is running at http://{address[0]}:{address[1]}")
    print("Press Ctrl+C to stop the local server.")
    # The Windows launcher opens the browser itself (once the server answers) and passes --no-browser.
    if "--no-browser" not in sys.argv[1:]:
        threading.Timer(0.8, webbrowser.open, args=(f"http://{address[0]}:{address[1]}",)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nSunday Scout has stopped.")
    finally:
        server.server_close()
