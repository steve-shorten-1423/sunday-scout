#!/usr/bin/env python3
"""Download the public nflverse files Sunday Scout reads into data/.

The page's season menu shows the eight newest seasons in the schedule. Team
stats also include the season before that, because the picks model uses it.
The schedule file itself stays complete: head-to-head looks through every
season, and the file is only a couple of megabytes. Injury reports start in
2009, which is already inside this window.

Uses only the Python standard library so GitHub Actions and a home PC can run it.
"""

from hashlib import sha256
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import csv
import io
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SEASON_WINDOW = 8  # app.js fillSelectors() keeps the eight newest seasons
INJURY_MIN_SEASON = 2009

SCHEDULE_URL = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
TEAMS_URL = "https://raw.githubusercontent.com/nflverse/nflverse-pbp/master/teams_colors_logos.csv"
STATS_URL = "https://github.com/nflverse/nflverse-data/releases/download/stats_team/stats_team_week_{season}.csv"
INJURIES_URL = "https://github.com/nflverse/nflverse-data/releases/download/injuries/injuries_{season}.csv"


def fetch(url):
    request = Request(url, headers={"User-Agent": "SundayScout-refresh/1.0"})
    try:
        with urlopen(request, timeout=90) as response:
            return response.read()
    except HTTPError as error:
        raise SystemExit(f"Download failed ({error.code}) for {url}") from error
    except (URLError, TimeoutError, OSError) as error:
        raise SystemExit(f"Could not download {url}: {error}") from error


def require_header(blob, url, column):
    line = blob.split(b"\n", 1)[0].decode("utf-8-sig").strip()
    headers = [part.strip() for part in next(csv.reader(io.StringIO(line)))]
    if column not in headers:
        raise SystemExit(f"Unexpected columns from {url}: {line[:160]}")
    return blob


def seasons_in(blob):
    text = blob.decode("utf-8-sig")
    seasons = set()
    for row in csv.DictReader(io.StringIO(text)):
        raw = (row.get("season") or "").strip()
        if raw.isdigit():
            seasons.add(int(raw))
    return seasons


def main():
    DATA.mkdir(exist_ok=True)
    games = require_header(fetch(SCHEDULE_URL), SCHEDULE_URL, "game_id")
    teams = require_header(fetch(TEAMS_URL), TEAMS_URL, "team_abbr")
    seasons = sorted(seasons_in(games))
    if not seasons:
        raise SystemExit("Schedule did not contain any seasons")
    selectable = seasons[-SEASON_WINDOW:]
    stats_seasons = sorted(set(selectable) | {selectable[0] - 1})
    injury_seasons = [season for season in selectable if season >= INJURY_MIN_SEASON]

    files = {"games.csv": games, "teams.csv": teams}
    for season in stats_seasons:
        url = STATS_URL.format(season=season)
        name = f"stats_team_week_{season}.csv"
        files[name] = require_header(fetch(url), url, "passing_yards")
        print(f"stats {season}: {len(files[name]):,} bytes", flush=True)
    for season in injury_seasons:
        url = INJURIES_URL.format(season=season)
        name = f"injuries_{season}.csv"
        files[name] = require_header(fetch(url), url, "report_status")
        print(f"injuries {season}: {len(files[name]):,} bytes", flush=True)

    for name, blob in files.items():
        (DATA / name).write_bytes(blob)

    manifest = {
        "selectable_seasons": selectable,
        "stats_seasons": stats_seasons,
        "injury_seasons": injury_seasons,
        "sources": {
            "schedule": SCHEDULE_URL,
            "teams": TEAMS_URL,
            "stats": STATS_URL,
            "injuries": INJURIES_URL,
        },
        "files": {
            name: {"bytes": len(blob), "sha256": sha256(blob).hexdigest()}
            for name, blob in sorted(files.items())
        },
    }
    manifest_path = DATA / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    keep = set(files) | {"manifest.json", "odds.json"}
    for path in DATA.iterdir():
        if path.is_file() and path.name not in keep:
            path.unlink()
            print(f"removed {path.name}")

    total = sum(len(blob) for blob in files.values()) + manifest_path.stat().st_size
    print(f"selectable seasons: {selectable[0]}–{selectable[-1]}")
    print(f"wrote {len(files)} data files, {total:,} bytes in {DATA}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
