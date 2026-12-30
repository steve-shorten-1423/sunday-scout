# Sunday Scout

A free NFL weekly matchup dashboard: week view, matchup details, injury reports, a picks model, and an Odds Board of upcoming sportsbook lines. Matchup stats come from public nflverse files. Live odds come from Oddize and need the `ODDIZE_API_KEY` GitHub Actions secret; the published site reads a saved `data/odds.json` snapshot and does not expose that key.

The public site is [https://steve-shorten-1423.github.io/sunday-scout/](https://steve-shorten-1423.github.io/sunday-scout/). Open that link on a phone or a computer.

## Data refresh

GitHub Pages cannot run `server.py`, so the site reads CSV files in [`data/`](data/). A GitHub Actions workflow, [Refresh NFL data](.github/workflows/refresh-data.yml), downloads them from nflverse **every 6 hours** (`0 */6 * * *`) and can also be started by hand from the Actions tab (**Run workflow**). After a refresh it publishes the site again. Pushes to `main` publish as well ([Deploy GitHub Pages](.github/workflows/pages.yml)), after downloading a fresh snapshot.

The schedule file is kept whole (head-to-head uses every season). Team stats and injury reports are limited to the eight seasons in the on-page season menu, plus the prior season the picks model reads. That is what [`scripts/refresh_data.py`](scripts/refresh_data.py) saves.

After the nflverse download, [`scripts/fetch_odds.py`](scripts/fetch_odds.py) calls Oddize (`GET /api/v1/odds/latest`) and writes [`data/odds.json`](data/odds.json) with spreads, totals, and moneylines from DraftKings, FanDuel, BetMGM, Caesars, Bet365, Circa, Pinnacle, BetRivers, theScore Bet, and Bovada, plus a consensus opening line. If the key is missing or Oddize errors, the workflow keeps the previous snapshot or writes an empty file and still publishes.

Game-time weather is requested in the browser from [Open-Meteo](https://open-meteo.com/) (forecast and historical APIs). Both send `Access-Control-Allow-Origin: *`, so the public site does not proxy weather. Open-Meteo is for personal, non-commercial use; the page footer links to it.

While the page is open it reloads the schedule every five minutes. On the public site that schedule changes when the refresh workflow publishes, not every five minutes.

## Use it on this PC

Double-click [Start Sunday Scout.bat](<Start Sunday Scout.bat>). It starts the local server and opens the dashboard. Leave the console window open; press Ctrl+C there to stop it.

`server.py` serves the same `index.html`, `app.js`, `model.js`, and `styles.css` and proxies the nflverse files (and weather) the browser cannot always read directly. The proxy only allows the schedule, team logos, team stats, injury reports, and Open-Meteo. For the Odds Board it downloads the published snapshot at [data/odds.json](https://steve-shorten-1423.github.io/sunday-scout/data/odds.json) (15-second timeout, five-minute cache). That needs no Oddize key on this PC. If the download fails, it reuses the last good copy, then a local `data/odds.json` if one is present, then an empty snapshot. On `localhost` or `127.0.0.1`, the page uses that proxy when it answers, and otherwise reads `data/`. It needs only Python's standard library and an internet connection.

If PowerShell says `py` is not recognized, run Python using its installed path:

```powershell
& "$env:LocalAppData\Python\pythoncore-3.14-64\python.exe" server.py
```

## One-time GitHub Pages switch

Publishing uses GitHub Actions. This token cannot turn Pages on for the repository. After this branch is merged into `main`:

1. Open **Settings → Pages** for this repository ([direct link](https://github.com/steve-shorten-1423/sunday-scout/settings/pages)).
2. Under **Build and deployment**, set **Source** to **GitHub Actions**.
3. If that choice is missing, confirm `.github/workflows/pages.yml` is on `main`, reload the settings page, and choose it again.
4. If the first **Deploy GitHub Pages** run failed before this switch, open **Actions → Deploy GitHub Pages** and use **Re-run jobs**, or run the workflow from the **Run workflow** button.

Optional, so each refresh is also saved into `data/` on `main`: **Settings → Actions → General → Workflow permissions → Read and write permissions → Save**. The site still publishes if this stays read-only; the warning is on the refresh job. A push from Actions does not start another workflow, so this cannot loop.

## Sources

- Schedule: [nflverse games data](https://github.com/nflverse/nfldata/blob/master/data/games.csv)
- Team logos, names, and colors: [nflverse team graphics](https://github.com/nflverse/nflverse-pbp/blob/master/teams_colors_logos.csv)
- Team statistics and injury reports: [nflverse data releases](https://github.com/nflverse/nflverse-data/releases)
- Update timing: [nflverse data schedule](https://nflreadr.nflverse.com/articles/nflverse_data_schedule.html)
- Injury fields: [nflverse injury dictionary](https://nflreadr.nflverse.com/articles/dictionary_injuries.html)
- Game-time weather: [Open-Meteo](https://open-meteo.com/)
- Live spreads, totals, and moneylines: [Oddize](https://oddize.com/)

Stats, ranks, and records use games played before the selected week. Spreads and totals on matchup cards come from the nflverse schedule; the Odds Board shows sportsbook lines from Oddize, which can differ. The picks view is a second opinion from that public data, not a recommendation to bet.
