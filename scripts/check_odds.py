#!/usr/bin/env python3
"""Verify Oddize normalization against realistic fixture payloads."""

from pathlib import Path
import json
import os
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import fetch_odds  # noqa: E402


GAMES = [
    {
        "game_id": "2026_16_LA_SEA",
        "season": "2026",
        "week": "16",
        "game_type": "REG",
        "gameday": "2026-12-25",
        "away_team": "LA",
        "home_team": "SEA",
        "away_score": "",
        "home_score": "",
    },
    {
        "game_id": "2026_16_WAS_MIN",
        "season": "2026",
        "week": "16",
        "game_type": "REG",
        "gameday": "2026-12-26",
        "away_team": "WAS",
        "home_team": "MIN",
        "away_score": "",
        "home_score": "",
    },
    {
        "game_id": "2026_17_WAS_JAX",
        "season": "2026",
        "week": "17",
        "game_type": "REG",
        "gameday": "2027-01-02",
        "away_team": "WAS",
        "home_team": "JAX",
        "away_score": "",
        "home_score": "",
    },
]


def fail(message):
    raise SystemExit(message)


def price(book, offer, team, line, odds, open_line, open_odds, ts, book_name=None):
    row = {
        "book": book,
        "book_name": book_name or book,
        "offer_type": offer,
        "market": {"s": "spread", "t": "total", "ml": "moneyline"}[offer],
        "team": team,
        "american_odds": odds,
        "open_american_odds": open_odds,
        "ts": ts,
        "timestamp": "2026-12-24T18:00:00Z",
    }
    if offer != "ml":
        row["line"] = line
        row["open_line"] = open_line
    else:
        row["line"] = None
        row["open_line"] = None
    return row


def fixture_payload():
    rams_odds = []
    # Consensus open: LA +3.5 / SEA -3.5. Circa is missing. Pinnacle opened earlier at +3.
    books = [
        ("dk", "DraftKings", 3.5, -3.5, 47.5, 145, -165, 3.5, -3.5, 48.0, 150, -170, 1_766_500_100),
        ("fd", "FanDuel", 3.5, -3.5, 47.5, 148, -168, 3.5, -3.5, 48.0, 150, -170, 1_766_500_110),
        ("mgm", "BetMGM", 3.0, -3.0, 47.0, 140, -160, 3.5, -3.5, 48.0, 155, -175, 1_766_500_120),
        ("czr", "Caesars", 3.5, -3.5, 48.0, 142, -162, 3.5, -3.5, 48.0, 150, -170, 1_766_500_130),
        ("b365", "Bet365", 4.0, -4.0, 47.5, 150, -170, 3.5, -3.5, 48.0, 148, -168, 1_766_500_140),
        ("pin", "Pinnacle", 3.5, -3.5, 47.5, 146, -164, 3.0, -3.0, 47.5, 140, -160, 1_766_400_000),
        ("briv", "BetRivers", 3.5, -3.5, 47.5, 144, -166, 3.5, -3.5, 48.0, 150, -170, 1_766_500_150),
        ("espn", "theScore Bet", 3.5, -3.5, 47.5, 141, -161, 3.5, -3.5, 48.0, 150, -170, 1_766_500_160),
        ("bov", "Bovada", 3.5, -3.5, 47.0, 140, -160, 3.5, -3.5, 48.0, 145, -165, 1_766_500_170),
    ]
    for book, name, away_line, home_line, total, away_ml, home_ml, away_open, home_open, total_open, away_ml_open, home_ml_open, ts in books:
        rams_odds.extend(
            [
                price(book, "s", "LAR", away_line, "-110", away_open, "-110", ts, name),
                price(book, "s", "SEA", home_line, "-110", home_open, "-110", ts, name),
                price(book, "t", "Over", total, "-108", total_open, "-110", ts, name),
                price(book, "t", "Under", total, "-112", total_open, "-110", ts, name),
                price(book, "ml", "LAR", None, f"{away_ml:+d}", None, f"{away_ml_open:+d}", ts, name),
                price(book, "ml", "SEA", None, str(home_ml), None, str(home_ml_open), ts, name),
            ]
        )
    # Older DraftKings spread that should lose to the newer observation.
    rams_odds.append(price("dk", "s", "LAR", 3.0, "-105", 3.5, "-110", 1_766_400_050, "DraftKings"))

    commanders_odds = [
        price("dk", "s", "WSH", 7.0, "-110", 6.5, "-110", 1_766_510_000, "DraftKings"),
        price("dk", "s", "MIN", -7.0, "-110", -6.5, "-110", 1_766_510_000, "DraftKings"),
        price("fd", "s", "WAS", 7.0, "-108", 6.5, "-110", 1_766_510_010, "FanDuel"),
        price("fd", "s", "MIN", -7.0, "-112", -6.5, "-110", 1_766_510_010, "FanDuel"),
        price("dk", "t", "Over", 42.5, "-110", 43.0, "-110", 1_766_510_000, "DraftKings"),
        price("dk", "t", "Under", 42.5, "-110", 43.0, "-110", 1_766_510_000, "DraftKings"),
        price("dk", "ml", "WSH", None, "+260", None, "+240", 1_766_510_000, "DraftKings"),
        price("dk", "ml", "MIN", None, "-325", None, "-298", 1_766_510_000, "DraftKings"),
        # Unknown book should be ignored.
        price("blys", "s", "WSH", 7.5, "-110", 6.5, "-110", 1_766_510_020, "Bally's"),
    ]

    jags_odds = [
        price("pin", "s", "WSH", 3.0, "+100", 2.5, "-105", 1_766_800_000, "Pinnacle"),
        price("pin", "s", "JAC", -3.0, "-120", -2.5, "-115", 1_766_800_000, "Pinnacle"),
        price("circa", "ml", "WAS", None, "+130", None, "+125", 1_766_800_010, "Circa"),
        price("circa", "ml", "JAC", None, "-150", None, "-145", 1_766_800_010, "Circa"),
    ]

    return {
        "sport": "nfl",
        "count": 3,
        "events": [
            {
                "event_id": "nfl-la-sea",
                "sport": "nfl",
                "team1": "LAR",
                "team2": "SEA",
                "start_date": "2026-12-25T20:15:00Z",
                "odds": rams_odds,
            },
            {
                "event_id": "nfl-was-min",
                "sport": "nfl",
                "team1": "WSH",
                "team2": "MIN",
                "start_date": "2026-12-27T01:00:00Z",
                "odds": commanders_odds,
            },
            {
                "event_id": "nfl-was-jax",
                "sport": "nfl",
                "team1": "WAS",
                "team2": "JAC",
                "start_date": "2027-01-03T01:20:00Z",
                "odds": jags_odds,
            },
        ],
    }


def check_aliases():
    cases = {
        "LAR": "LA",
        "LA": "LA",
        "JAC": "JAX",
        "JAX": "JAX",
        "WSH": "WAS",
        "WAS": "WAS",
        "OAK": "LV",
        "LV": "LV",
        "STL": "LA",
        "SD": "LAC",
        "RAV": "BAL",
        "BLT": "BAL",
        "CLT": "IND",
        "OTI": "TEN",
        "CRD": "ARI",
        "RAI": "LV",
        "HTX": "HOU",
        "RAM": "LA",
        "SDG": "LAC",
    }
    for raw, expected in cases.items():
        got = fetch_odds.normalize_team(raw)
        if got != expected:
            fail(f"Team alias {raw} normalized to {got}, expected {expected}")


def check_normalization():
    snapshot = fetch_odds.normalize_payload(fixture_payload(), GAMES, fetched_at="2026-12-25T12:00:00Z")
    if snapshot["status"] != "ok":
        fail("Normalized snapshot should have status ok")
    if [book["code"] for book in snapshot["books"]] != fetch_odds.BOOK_CODES:
        fail("Books metadata is not in the required Odds Board order")
    if len(snapshot["events"]) != 3:
        fail(f"Expected 3 normalized events, found {len(snapshot['events'])}")

    by_id = {event["event_id"]: event for event in snapshot["events"]}
    rams = by_id["nfl-la-sea"]
    if rams["away_team"] != "LA" or rams["home_team"] != "SEA":
        fail(f"LAR/SEA did not normalize to LA/SEA: {rams['away_team']}/{rams['home_team']}")
    if rams.get("game_id") != "2026_16_LA_SEA" or rams.get("week") != 16 or rams.get("season") != 2026:
        fail(f"Rams game was not matched to games.csv: {rams}")
    if "circa" in rams["books"]:
        fail("Missing Circa prices should omit the book rather than inventing a line")
    dk = rams["books"]["dk"]
    if dk["spread"]["away"]["line"] != 3.5 or dk["spread"]["home"]["line"] != -3.5:
        fail(f"Latest DraftKings spread was not kept: {dk['spread']}")
    if dk["spread"]["away"]["odds"] != -110:
        fail("American odds strings were not parsed to integers")
    if dk["total"]["over"]["line"] != 47.5 or dk["moneyline"]["away"]["odds"] != 145:
        fail("Totals or moneylines were not normalized")
    if rams["books"]["b365"]["spread"]["away"]["line"] != 4:
        fail("Bet365 +4 spread should be stored as 4")

    opening = rams["opening"]
    if opening["spread"]["away"]["line"] != 3.5 or opening["spread"]["home"]["line"] != -3.5:
        fail(f"Consensus opening spread should be LA +3.5, got {opening['spread']}")
    if opening["spread"]["method"] != "consensus":
        fail("Opening spread should be marked as consensus when most books agree")
    if opening["total"]["over"]["line"] != 48:
        fail(f"Consensus opening total should be 48, got {opening['total']}")
    if opening["moneyline"]["away"]["odds"] != 150:
        fail(f"Consensus opening moneyline should be +150, got {opening['moneyline']}")

    commanders = by_id["nfl-was-min"]
    if commanders["away_team"] != "WAS" or commanders.get("game_id") != "2026_16_WAS_MIN":
        fail(f"WSH did not match WAS in games.csv: {commanders}")
    if "blys" in commanders["books"]:
        fail("Books outside the top 10 should be dropped")
    if set(commanders["books"]) != {"dk", "fd"}:
        fail(f"Commanders books should be only dk and fd, got {sorted(commanders['books'])}")

    jags = by_id["nfl-was-jax"]
    if jags["home_team"] != "JAX" or jags.get("week") != 17:
        fail(f"JAC did not normalize/match to JAX week 17: {jags}")
    if jags["books"]["pin"]["spread"]["home"]["line"] != -3:
        fail("Pinnacle JAX spread was not stored")
    if "spread" in (jags["books"].get("circa") or {}):
        fail("Circa should only have a moneyline in this fixture")


def check_missing_key_and_errors():
    with tempfile.TemporaryDirectory() as tmp:
        missing = Path(tmp) / "odds.json"
        payload = fetch_odds.refresh(api_key="", path=missing)
        if payload["status"] != "unavailable" or payload["events"] != []:
            fail("Missing API key should write a valid empty snapshot")
        saved = json.loads(missing.read_text(encoding="utf-8"))
        if saved["events"] != [] or saved["status"] != "unavailable":
            fail("Empty snapshot on disk is invalid")

        existing = {
            "fetched_at": "2026-12-24T00:00:00Z",
            "source": "oddize",
            "status": "ok",
            "books": fetch_odds.BOOKS,
            "events": [{"event_id": "keep-me", "away_team": "GB", "home_team": "CHI", "books": {}, "opening": {}}],
        }
        missing.write_text(json.dumps(existing), encoding="utf-8")
        kept = fetch_odds.refresh(api_key="", path=missing)
        if kept["events"][0]["event_id"] != "keep-me":
            fail("Missing API key should preserve an existing odds.json")

        original = fetch_odds.fetch_latest

        def boom(_key, timeout=30):
            raise fetch_odds.HTTPError("https://oddize.com", 401, "nope", hdrs=None, fp=None)

        fetch_odds.fetch_latest = boom
        try:
            kept = fetch_odds.refresh(api_key="test-key-should-not-print", path=missing)
        finally:
            fetch_odds.fetch_latest = original
        if kept["events"][0]["event_id"] != "keep-me":
            fail("HTTP 401 should preserve an existing odds.json")

        def boom_net(_key, timeout=30):
            raise fetch_odds.URLError("timed out")

        fetch_odds.fetch_latest = boom_net
        try:
            kept = fetch_odds.refresh(api_key="test-key-should-not-print", path=missing)
        finally:
            fetch_odds.fetch_latest = original
        if kept["events"][0]["event_id"] != "keep-me":
            fail("Network errors should preserve an existing odds.json")


def check_oddize_schedule_aliases():
    games = [
        {
            "game_id": "2026_17_BAL_CIN",
            "season": "2026",
            "week": "17",
            "game_type": "REG",
            "gameday": "2026-12-31",
            "away_team": "BAL",
            "home_team": "CIN",
            "away_score": "",
            "home_score": "",
        },
        {
            "game_id": "2026_17_IND_CLE",
            "season": "2026",
            "week": "17",
            "game_type": "REG",
            "gameday": "2027-01-03",
            "away_team": "IND",
            "home_team": "CLE",
            "away_score": "",
            "home_score": "",
        },
        {
            "game_id": "2026_17_HOU_GB",
            "season": "2026",
            "week": "17",
            "game_type": "REG",
            "gameday": "2027-01-04",
            "away_team": "HOU",
            "home_team": "GB",
            "away_score": "",
            "home_score": "",
        },
        {
            "game_id": "2026_17_LV_ARI",
            "season": "2026",
            "week": "17",
            "game_type": "REG",
            "gameday": "2027-01-03",
            "away_team": "LV",
            "home_team": "ARI",
            "away_score": "",
            "home_score": "",
        },
        {
            "game_id": "2026_17_PIT_TEN",
            "season": "2026",
            "week": "17",
            "game_type": "REG",
            "gameday": "2027-01-03",
            "away_team": "PIT",
            "home_team": "TEN",
            "away_score": "",
            "home_score": "",
        },
    ]
    payload = {
        "events": [
            {
                "event_id": "202612310CIN",
                "team1": "RAV",
                "team2": "CIN",
                "start_date": "2026-12-31T20:15:00-05:00",
                "odds": [
                    price("dk", "s", "RAV", 10.5, "-110", 7.0, "-115", 1_767_200_000, "DraftKings"),
                    price("dk", "s", "CIN", -10.5, "-110", -7.0, "-104", 1_767_200_000, "DraftKings"),
                ],
            },
            {
                "event_id": "202701030CLE",
                "team1": "CLT",
                "team2": "CLE",
                "start_date": "2027-01-03T13:00:00-05:00",
                "odds": [price("dk", "ml", "CLT", None, "+120", None, "+110", 1_767_300_000, "DraftKings")],
            },
            {
                "event_id": "202701040GNB",
                "team1": "HTX",
                "team2": "GB",
                "start_date": "2027-01-04T20:15:00-05:00",
                "odds": [price("dk", "ml", "HTX", None, "+105", None, "+100", 1_767_400_000, "DraftKings")],
            },
            {
                "event_id": "202701030CRD",
                "team1": "RAI",
                "team2": "CRD",
                "start_date": "2027-01-03T16:05:00-05:00",
                "odds": [price("dk", "ml", "RAI", None, "+140", None, "+130", 1_767_350_000, "DraftKings")],
            },
            {
                "event_id": "202701030OTI",
                "team1": "PIT",
                "team2": "OTI",
                "start_date": "2027-01-03T13:00:00-05:00",
                "odds": [price("dk", "ml", "OTI", None, "+150", None, "+145", 1_767_310_000, "DraftKings")],
            },
        ]
    }
    snapshot = fetch_odds.normalize_payload(payload, games, fetched_at="2026-12-30T18:35:33Z")
    by_id = {event["event_id"]: event for event in snapshot["events"]}
    bengals = by_id["202612310CIN"]
    if bengals.get("away_team") != "BAL" or bengals.get("home_team") != "CIN":
        fail(f"RAV/CIN did not normalize to BAL/CIN: {bengals}")
    if bengals.get("game_id") != "2026_17_BAL_CIN" or bengals.get("week") != 17 or bengals.get("season") != 2026:
        fail(f"Thursday night Ravens-Bengals game was not matched to week 17: {bengals}")
    if bengals.get("gameday") != "2026-12-31":
        fail(f"Thursday night kickoff should stay on the Eastern date, got {bengals.get('gameday')}")
    if bengals["books"]["dk"]["spread"]["away"]["line"] != 10.5:
        fail("Ravens spread prices were dropped after aliasing RAV to BAL")

    expected = {
        "202701030CLE": ("IND", "CLE", "2026_17_IND_CLE"),
        "202701040GNB": ("HOU", "GB", "2026_17_HOU_GB"),
        "202701030CRD": ("LV", "ARI", "2026_17_LV_ARI"),
        "202701030OTI": ("PIT", "TEN", "2026_17_PIT_TEN"),
    }
    for event_id, (away, home, game_id) in expected.items():
        event = by_id[event_id]
        if event.get("away_team") != away or event.get("home_team") != home or event.get("game_id") != game_id:
            fail(f"{event_id} did not match the nflverse schedule: {event}")
        if event.get("week") != 17:
            fail(f"{event_id} should be week 17 after alias matching, got {event.get('week')}")


def check_saved_snapshot_matches_schedule():
    games = fetch_odds.load_games()
    payload = json.loads((ROOT / "data" / "odds.json").read_text(encoding="utf-8"))
    unmatched = []
    for event in payload.get("events") or []:
        matched = fetch_odds.match_game(event.get("away_team"), event.get("home_team"), event.get("start_date"), games)
        if not matched:
            unmatched.append(f"{event.get('away_team')}@{event.get('home_team')} {event.get('start_date')}")
            continue
        if matched.get("game_id") == "2026_17_BAL_CIN":
            if fetch_odds.normalize_team(event.get("away_team")) != "BAL" or fetch_odds.normalize_team(event.get("home_team")) != "CIN":
                fail("Saved Bengals Thursday night odds did not normalize to BAL @ CIN")
    if unmatched:
        fail("Saved odds.json events could not be matched to games.csv: " + "; ".join(unmatched))
    for event in payload.get("events") or []:
        home = fetch_odds.normalize_team(event.get("home_team"))
        away = fetch_odds.normalize_team(event.get("away_team"))
        day = str(event.get("gameday") or "")
        if {away, home} == {"BAL", "CIN"} and day == "2026-12-31":
            matched = fetch_odds.match_game(event.get("away_team"), event.get("home_team"), event.get("start_date"), games)
            if not matched or matched.get("game_id") != "2026_17_BAL_CIN":
                fail("Saved Bengals Thursday night odds did not match 2026_17_BAL_CIN")


def check_frontend_aliases():
    source = (ROOT / "app.js").read_text(encoding="utf-8").replace(" ", "")
    missing = []
    for alias, canonical in fetch_odds.TEAM_ALIASES.items():
        if alias == canonical:
            continue
        needle = f"'{alias}':'{canonical}'"
        if needle not in source:
            missing.append(f"{alias}->{canonical}")
    if missing:
        fail("app.js normalizedCode is missing Oddize aliases: " + ", ".join(missing))
    if "functionoddsTeams(" not in source:
        fail("app.js should display Odds Board teams with nflverse codes")


def check_cli_missing_key():
    env = os.environ.copy()
    env.pop("ODDIZE_API_KEY", None)
    # Import-time path points at the repo file; call refresh against a temp file instead.
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "odds.json"
        fetch_odds.refresh(api_key=env.get("ODDIZE_API_KEY", ""), path=path)
        if not path.is_file():
            fail("CLI-equivalent missing key path did not write odds.json")


def main():
    check_aliases()
    check_normalization()
    check_oddize_schedule_aliases()
    check_saved_snapshot_matches_schedule()
    check_frontend_aliases()
    check_missing_key_and_errors()
    check_cli_missing_key()
    print("Oddize normalization checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
