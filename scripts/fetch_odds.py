#!/usr/bin/env python3
"""Fetch NFL odds from Oddize and write a compact data/odds.json snapshot.

GitHub Pages cannot call Oddize from the browser, so the refresh workflows run
this script and publish the JSON next to the nflverse CSVs. A missing key or an
API error never fails CI: the previous snapshot is kept when it is still valid,
otherwise a valid empty file is written. The API key is never printed.

Uses only the Python standard library.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo
import csv
import json
import os
import sys

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
ODDS_PATH = DATA / "odds.json"
GAMES_PATH = DATA / "games.csv"

ODDIZE_BASE = "https://oddize.com"
ODDS_PATH_URL = "/api/v1/odds/latest"
USER_AGENT = "SundayScout-odds/1.0"
EASTERN = ZoneInfo("America/New_York")

# Display order for the Odds Board. Codes match Oddize GET /api/v1/books.
BOOKS = [
    {"code": "dk", "name": "DraftKings", "short": "DK"},
    {"code": "fd", "name": "FanDuel", "short": "FD"},
    {"code": "mgm", "name": "BetMGM", "short": "MGM"},
    {"code": "czr", "name": "Caesars", "short": "CZR"},
    {"code": "b365", "name": "Bet365", "short": "365"},
    {"code": "circa", "name": "Circa", "short": "CIR"},
    {"code": "pin", "name": "Pinnacle", "short": "PIN"},
    {"code": "briv", "name": "BetRivers", "short": "BR"},
    {"code": "espn", "name": "theScore Bet", "short": "SCR"},
    {"code": "bov", "name": "Bovada", "short": "BOV"},
]
BOOK_CODES = [book["code"] for book in BOOKS]

# Map sportsbook / Oddize abbreviations onto nflverse games.csv codes.
TEAM_ALIASES = {
    "LAR": "LA",
    "STL": "LA",
    "RAM": "LA",
    "LA": "LA",
    "JAC": "JAX",
    "JAX": "JAX",
    "WSH": "WAS",
    "WFT": "WAS",
    "WAS": "WAS",
    "OAK": "LV",
    "LVR": "LV",
    "LV": "LV",
    "SD": "LAC",
    "SDG": "LAC",
    "LAC": "LAC",
    "GNB": "GB",
    "GB": "GB",
    "KAN": "KC",
    "KC": "KC",
    "NOR": "NO",
    "NO": "NO",
    "NWE": "NE",
    "NE": "NE",
    "SFO": "SF",
    "SF": "SF",
    "TAM": "TB",
    "TB": "TB",
    "ARZ": "ARI",
    "ARI": "ARI",
    "CRD": "ARI",
    "BLT": "BAL",
    "RAV": "BAL",
    "BAL": "BAL",
    "CLV": "CLE",
    "CLE": "CLE",
    "HST": "HOU",
    "HTX": "HOU",
    "HOU": "HOU",
    "CLT": "IND",
    "IND": "IND",
    "RAI": "LV",
    "OTI": "TEN",
    "TEN": "TEN",
}


def utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def empty_payload(reason="unavailable"):
    return {
        "fetched_at": utc_now(),
        "source": "oddize",
        "status": "unavailable",
        "reason": reason,
        "books": BOOKS,
        "events": [],
    }


def redact(text, secret):
    message = str(text)
    if secret:
        message = message.replace(secret, "[redacted]")
    return message


def normalize_team(value):
    code = str(value or "").strip().upper()
    if not code:
        return ""
    return TEAM_ALIASES.get(code, code)


def parse_american(value):
    if value is None:
        return None
    text = str(value).strip().replace("−", "-")
    if not text or text.upper() in {"NA", "N/A", "NULL", "NONE", "—", "-"}:
        return None
    if text[0] == "+":
        text = text[1:]
    try:
        number = int(text)
    except ValueError:
        try:
            as_float = float(text)
        except ValueError:
            return None
        if not as_float.is_integer():
            return None
        number = int(as_float)
    return number


def parse_line(value):
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:  # NaN
        return None
    rounded = round(number * 2) / 2 if abs(number * 2 - round(number * 2)) < 1e-9 else round(number, 1)
    if abs(rounded - int(rounded)) < 1e-9:
        return int(rounded)
    return rounded


def parse_ts(value):
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def eastern_date(start_date):
    text = str(start_date or "").strip()
    if not text:
        return None
    try:
        if text.endswith("Z"):
            stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
        else:
            stamp = datetime.fromisoformat(text)
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        return stamp.astimezone(EASTERN).date().isoformat()
    except ValueError:
        if len(text) >= 10 and text[4] == "-" and text[7] == "-":
            return text[:10]
        return None


def load_games(path=GAMES_PATH):
    if not path.is_file():
        return []
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def _game_finished(game):
    home = str(game.get("home_score") or "").strip()
    away = str(game.get("away_score") or "").strip()
    return bool(home) and bool(away) and home.upper() not in {"NA", "N/A"} and away.upper() not in {"NA", "N/A"}


def match_game(away, home, start_date, games):
    away_n = normalize_team(away)
    home_n = normalize_team(home)
    if not away_n or not home_n:
        return None
    candidates = [
        game
        for game in games
        if normalize_team(game.get("away_team")) == away_n and normalize_team(game.get("home_team")) == home_n
    ]
    if not candidates:
        return None
    day = eastern_date(start_date)
    if day:
        dated = [game for game in candidates if str(game.get("gameday") or "") == day]
        if dated:
            unfinished = [game for game in dated if not _game_finished(game)]
            return (unfinished or dated)[-1]
        # Night games can land on the next UTC date; allow a one-day window.
        nearby = []
        for game in candidates:
            gameday = str(game.get("gameday") or "")
            if not gameday:
                continue
            try:
                delta = abs((datetime.fromisoformat(gameday) - datetime.fromisoformat(day)).days)
            except ValueError:
                continue
            if delta <= 1:
                nearby.append(game)
        if nearby:
            unfinished = [game for game in nearby if not _game_finished(game)]
            pool = unfinished or nearby
            pool.sort(key=lambda game: str(game.get("gameday") or ""))
            return pool[0]
    unfinished = [game for game in candidates if not _game_finished(game)]
    if len(unfinished) == 1:
        return unfinished[0]
    if unfinished:
        unfinished.sort(key=lambda game: str(game.get("gameday") or ""))
        return unfinished[0]
    candidates.sort(key=lambda game: str(game.get("gameday") or ""))
    return candidates[-1]


def _side_key(offer_type, team, away, home):
    label = str(team or "").strip()
    if offer_type == "t":
        lowered = label.lower()
        if lowered == "over":
            return "over"
        if lowered == "under":
            return "under"
        return None
    code = normalize_team(label)
    if code and code == away:
        return "away"
    if code and code == home:
        return "home"
    return None


def _keep_latest(current, incoming):
    if current is None:
        return incoming
    current_ts = current.get("ts") or 0
    incoming_ts = incoming.get("ts") or 0
    return incoming if incoming_ts >= current_ts else current


def _price_fields(price, include_line):
    row = {}
    if include_line:
        line = parse_line(price.get("line"))
        if line is not None:
            row["line"] = line
        open_line = parse_line(price.get("open_line"))
        if open_line is not None:
            row["open_line"] = open_line
    odds = parse_american(price.get("american_odds"))
    if odds is not None:
        row["odds"] = odds
    open_odds = parse_american(price.get("open_american_odds"))
    if open_odds is not None:
        row["open_odds"] = open_odds
    ts = parse_ts(price.get("ts"))
    if ts is not None:
        row["ts"] = ts
    return row


def _mode(values):
    cleaned = [value for value in values if value is not None]
    if not cleaned:
        return None, 0
    counts = Counter(cleaned)
    best = max(counts.values())
    winners = [value for value, count in counts.items() if count == best]
    if len(winners) == 1:
        return winners[0], best
    return None, best


def _opening_side(entries, line_key="open_line", odds_key="open_odds"):
    """Pick a consensus opening line/price, falling back to the earliest book."""
    usable = [entry for entry in entries if entry.get(odds_key) is not None or entry.get(line_key) is not None]
    if not usable:
        return None, None
    line_mode, line_count = _mode([entry.get(line_key) for entry in usable])
    method = "consensus" if line_mode is not None and line_count >= 2 else None
    pool = usable
    if line_mode is not None:
        matched = [entry for entry in usable if entry.get(line_key) == line_mode]
        if matched:
            pool = matched
    elif any(entry.get(line_key) is not None for entry in usable):
        pool = sorted(usable, key=lambda entry: (entry.get("ts") is None, entry.get("ts") or 0))
        method = "earliest"
        chosen = pool[0]
        result = {}
        if chosen.get(line_key) is not None:
            result["line"] = chosen[line_key]
        if chosen.get(odds_key) is not None:
            result["odds"] = chosen[odds_key]
        return result or None, method

    odds_mode, odds_count = _mode([entry.get(odds_key) for entry in pool])
    if odds_mode is not None and odds_count >= 2:
        method = method or "consensus"
        result = {"odds": odds_mode}
        if line_mode is not None:
            result["line"] = line_mode
        elif pool[0].get(line_key) is not None:
            result["line"] = pool[0][line_key]
        return result, method

    earliest = sorted(pool, key=lambda entry: (entry.get("ts") is None, entry.get("ts") or 0))[0]
    method = method or "earliest"
    result = {}
    if earliest.get(line_key) is not None:
        result["line"] = earliest[line_key]
    elif line_mode is not None:
        result["line"] = line_mode
    if earliest.get(odds_key) is not None:
        result["odds"] = earliest[odds_key]
    elif odds_mode is not None:
        result["odds"] = odds_mode
    return (result or None), method


def opening_summary(book_markets):
    spread_away, spread_home, total_over, total_under, ml_away, ml_home = [], [], [], [], [], []
    for markets in book_markets.values():
        spread = markets.get("spread") or {}
        total = markets.get("total") or {}
        moneyline = markets.get("moneyline") or {}
        if spread.get("away"):
            spread_away.append(spread["away"])
        if spread.get("home"):
            spread_home.append(spread["home"])
        if total.get("over"):
            total_over.append(total["over"])
        if total.get("under"):
            total_under.append(total["under"])
        if moneyline.get("away"):
            ml_away.append(moneyline["away"])
        if moneyline.get("home"):
            ml_home.append(moneyline["home"])

    opening = {}
    away_spread, away_method = _opening_side(spread_away)
    home_spread, home_method = _opening_side(spread_home)
    if away_spread or home_spread:
        opening["spread"] = {}
        if away_spread:
            opening["spread"]["away"] = away_spread
        if home_spread:
            opening["spread"]["home"] = home_spread
        opening["spread"]["method"] = away_method or home_method or "earliest"

    over_total, over_method = _opening_side(total_over)
    under_total, under_method = _opening_side(total_under)
    if over_total or under_total:
        opening["total"] = {}
        if over_total:
            opening["total"]["over"] = over_total
        if under_total:
            opening["total"]["under"] = under_total
        opening["total"]["method"] = over_method or under_method or "earliest"

    away_ml, away_ml_method = _opening_side(ml_away, line_key="open_line", odds_key="open_odds")
    home_ml, home_ml_method = _opening_side(ml_home, line_key="open_line", odds_key="open_odds")
    if away_ml or home_ml:
        opening["moneyline"] = {}
        if away_ml:
            opening["moneyline"]["away"] = {k: v for k, v in away_ml.items() if k != "line"}
        if home_ml:
            opening["moneyline"]["home"] = {k: v for k, v in home_ml.items() if k != "line"}
        opening["moneyline"]["method"] = away_ml_method or home_ml_method or "earliest"
    return opening


def _ensure_spread_pair(spread):
    away = spread.get("away") or {}
    home = spread.get("home") or {}
    if away.get("line") is not None and home.get("line") is None:
        home = dict(home)
        home["line"] = parse_line(-float(away["line"]))
        spread["home"] = home
    elif home.get("line") is not None and away.get("line") is None:
        away = dict(away)
        away["line"] = parse_line(-float(home["line"]))
        spread["away"] = away
    if away.get("open_line") is not None and home.get("open_line") is None:
        home = dict(spread.get("home") or {})
        home["open_line"] = parse_line(-float(away["open_line"]))
        spread["home"] = home
    elif home.get("open_line") is not None and away.get("open_line") is None:
        away = dict(spread.get("away") or {})
        away["open_line"] = parse_line(-float(home["open_line"]))
        spread["away"] = away
    return spread


def normalize_event(event, games):
    away = normalize_team(event.get("team1"))
    home = normalize_team(event.get("team2"))
    if not away or not home:
        return None
    matched = match_game(away, home, event.get("start_date"), games)
    books = {}
    for price in event.get("odds") or []:
        book = str(price.get("book") or "").strip().lower()
        if book not in BOOK_CODES:
            continue
        offer = str(price.get("offer_type") or "").strip().lower()
        market_name = {"s": "spread", "t": "total", "ml": "moneyline"}.get(offer)
        if not market_name:
            continue
        side = _side_key(offer, price.get("team"), away, home)
        if not side:
            continue
        include_line = offer in {"s", "t"}
        fields = _price_fields(price, include_line)
        if not fields:
            continue
        book_row = books.setdefault(book, {})
        market = book_row.setdefault(market_name, {})
        market[side] = _keep_latest(market.get(side), fields)

    cleaned_books = {}
    for code in BOOK_CODES:
        markets = books.get(code)
        if not markets:
            continue
        if "spread" in markets:
            markets["spread"] = _ensure_spread_pair(markets["spread"])
        # Drop helper timestamps from the published snapshot.
        compact = {}
        for market_name, sides in markets.items():
            compact_sides = {}
            for side, values in sides.items():
                compact_sides[side] = {key: value for key, value in values.items() if key != "ts"}
            if compact_sides:
                compact[market_name] = compact_sides
        if compact:
            cleaned_books[code] = compact

    # Rebuild opening inputs with timestamps still present.
    opening_books = {}
    for code, markets in books.items():
        opening_books[code] = markets

    payload = {
        "event_id": event.get("event_id"),
        "away_team": away,
        "home_team": home,
        "start_date": event.get("start_date"),
        "books": cleaned_books,
        "opening": opening_summary(opening_books),
    }
    day = eastern_date(event.get("start_date"))
    if day:
        payload["gameday"] = day
    if matched:
        payload["game_id"] = matched.get("game_id")
        try:
            payload["season"] = int(matched.get("season"))
        except (TypeError, ValueError):
            pass
        try:
            payload["week"] = int(matched.get("week"))
        except (TypeError, ValueError):
            pass
        if matched.get("gameday"):
            payload["gameday"] = matched.get("gameday")
        payload["away_team"] = normalize_team(matched.get("away_team")) or away
        payload["home_team"] = normalize_team(matched.get("home_team")) or home
    return payload


def normalize_payload(raw, games=None, fetched_at=None):
    games = games if games is not None else load_games()
    events = []
    for event in raw.get("events") or []:
        normalized = normalize_event(event, games)
        if normalized:
            events.append(normalized)
    events.sort(key=lambda item: (item.get("start_date") or "", item.get("away_team") or "", item.get("home_team") or ""))
    return {
        "fetched_at": fetched_at or utc_now(),
        "source": "oddize",
        "status": "ok",
        "books": BOOKS,
        "events": events,
    }


def read_existing(path=ODDS_PATH):
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict) or "events" not in payload:
        return None
    return payload


def write_odds(payload, path=ODDS_PATH):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


def preserve_or_empty(reason, path=ODDS_PATH):
    existing = read_existing(path)
    if existing is not None:
        print(f"Keeping existing {path.name} ({reason}).")
        return existing
    payload = empty_payload(reason)
    write_odds(payload, path)
    print(f"Wrote empty {path.name} ({reason}).")
    return payload


def fetch_latest(api_key, timeout=30):
    query = [("sport", "nfl"), ("limit", "200")]
    query.extend(("offer_types", offer) for offer in ("s", "t", "ml"))
    query.extend(("books", code) for code in BOOK_CODES)
    url = f"{ODDIZE_BASE}{ODDS_PATH_URL}?{urlencode(query)}"
    request = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "X-API-Key": api_key,
        },
    )
    with urlopen(request, timeout=timeout) as response:
        body = response.read()
        status = getattr(response, "status", 200)
    if status != 200:
        raise HTTPError(url, status, f"HTTP {status}", hdrs=None, fp=None)
    payload = json.loads(body.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Oddize response was not a JSON object")
    return payload


def refresh(api_key=None, path=ODDS_PATH, games_path=GAMES_PATH):
    key = (api_key if api_key is not None else os.environ.get("ODDIZE_API_KEY") or "").strip()
    if not key:
        return preserve_or_empty("missing_api_key", path)
    try:
        raw = fetch_latest(key)
        snapshot = normalize_payload(raw, load_games(games_path))
        write_odds(snapshot, path)
        print(f"Wrote {path.name}: {len(snapshot['events'])} events from Oddize.")
        return snapshot
    except HTTPError as error:
        code = getattr(error, "code", None)
        reason = f"http_{code}" if code else "http_error"
        print(f"Oddize request failed ({reason}).")
        return preserve_or_empty(reason, path)
    except (URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as error:
        print(f"Oddize request failed ({redact(error, key)}).")
        return preserve_or_empty("network_error", path)
    except Exception as error:  # Never fail the Pages/refresh workflow.
        print(f"Oddize request failed ({redact(error, key)}).")
        return preserve_or_empty("unexpected_error", path)


def main():
    refresh()
    return 0


if __name__ == "__main__":
    sys.exit(main())
