#!/usr/bin/env python3
"""Fail if the saved data/ snapshot cannot drive the current NFL week."""

from pathlib import Path
import csv
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
APP = ROOT / "app.js"
# The 2026 regular season's week 15 is the week this site was published for.
SEASON = 2026
WEEK = 15


def read_csv(name):
    path = DATA / name
    if not path.is_file():
        raise SystemExit(f"Missing {path}")
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def main():
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    selectable = manifest["selectable_seasons"]
    if SEASON not in selectable:
        raise SystemExit(f"{SEASON} is not in the saved season list {selectable}")
    if len(selectable) != 8:
        raise SystemExit(f"Expected 8 seasons in the picker, found {selectable}")
    if manifest["stats_seasons"] != sorted(set(selectable) | {min(selectable) - 1}):
        raise SystemExit(f"Stats seasons do not match the picker: {manifest['stats_seasons']}")

    for season in manifest["stats_seasons"]:
        rows = read_csv(f"stats_team_week_{season}.csv")
        needed = ("passing_yards", "rushing_yards", "passing_epa", "rushing_epa", "attempts", "sacks_suffered", "carries", "opponent_team")
        if not rows or any(col not in rows[0] for col in needed):
            raise SystemExit(f"Team stats for {season} are empty or missing yardage/EPA columns")
    for season in manifest["injury_seasons"]:
        rows = read_csv(f"injuries_{season}.csv")
        if not rows or "report_status" not in rows[0]:
            raise SystemExit(f"Injury report for {season} is empty or missing report_status")

    games = read_csv("games.csv")
    week = [g for g in games if g["season"] == str(SEASON) and g["week"] == str(WEEK) and g["game_type"] == "REG"]
    if len(week) != 16:
        raise SystemExit(f"Expected 16 regular-season games in {SEASON} week {WEEK}, found {len(week)}")
    if not any(g.get("spread_line") for g in week):
        raise SystemExit(f"No spread lines on {SEASON} week {WEEK}")
    if not all(g.get("home_team") and g.get("away_team") and g.get("gameday") for g in week):
        raise SystemExit("A week 15 game is missing teams or a date")

    prior = [g for g in games if g["season"] == str(SEASON) and g["game_type"] == "REG" and int(g["week"]) < WEEK and g.get("home_score")]
    if len(prior) < 100:
        raise SystemExit(f"Expected completed games before week {WEEK}, found {len(prior)}")

    stats = read_csv(f"stats_team_week_{SEASON}.csv")
    if not any(row["season"] == str(SEASON) and int(row["week"]) < WEEK for row in stats):
        raise SystemExit("2026 team stats do not include weeks before the current week")

    injuries = read_csv(f"injuries_{SEASON}.csv")
    current = [row for row in injuries if row["season"] == str(SEASON) and int(row["week"]) <= WEEK]
    if not current:
        raise SystemExit("2026 injury file has no rows at or before week 15")

    teams = read_csv("teams.csv")
    logos = [row for row in teams if str(row.get("team_logo_espn", "")).startswith("https://a.espncdn.com/")]
    if len(logos) < 32:
        raise SystemExit(f"Expected ESPN logos for NFL teams, found {len(logos)}")

    source = APP.read_text(encoding="utf-8")
    if "playoffs.js" not in (ROOT / "index.html").read_text(encoding="utf-8"):
        raise SystemExit("index.html is missing playoffs.js")
    if not (ROOT / "playoffs.js").is_file():
        raise SystemExit("playoffs.js is missing")
    for needle in ("data/games.csv", "API_SOURCES", "api.open-meteo.com", "archive-api.open-meteo.com", "localApi", "Playoff Position"):
        if needle not in source:
            raise SystemExit(f"app.js is missing {needle}")
    if "never bet money you can't afford to lose" not in source:
        raise SystemExit("Picks disclaimer is missing from app.js")

    print(f"{SEASON} week {WEEK}: {len(week)} games, {len(prior)} earlier results, {len(current)} injury rows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
