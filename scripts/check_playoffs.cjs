#!/usr/bin/env node
"use strict";
/* Unit checks for point-in-time playoff standings, tiebreakers, and 2026 Week 16 CIN @ IND. */

const fs = require("fs");
const path = require("path");
const Playoffs = require("../playoffs.js");
const { create } = require("../model.js");

const root = path.join(__dirname, "..");

function csvParse(text) {
  const rows = [];
  let row = [];
  let field = "";
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') { field += '"'; i++; }
      else if (c === '"') quoted = false;
      else field += c;
    } else if (c === '"') quoted = true;
    else if (c === ",") { row.push(field); field = ""; }
    else if (c === "\n") { row.push(field); rows.push(row); row = []; field = ""; }
    else if (c !== "\r") field += c;
  }
  if (field || row.length) { row.push(field); rows.push(row); }
  const headers = (rows.shift() || []).map(h => h.replace(/^\uFEFF/, "").trim());
  return rows.filter(r => r.length > 1).map(r => Object.fromEntries(headers.map((h, i) => [h, r[i] ?? ""])));
}

function read(name) {
  return csvParse(fs.readFileSync(path.join(root, "data", name), "utf8"));
}

function assert(cond, message) {
  if (!cond) {
    console.error("FAIL:", message);
    process.exit(1);
  }
}

function extractObject(source, name) {
  const marker = `const ${name} = `;
  const start = source.indexOf(marker);
  if (start < 0) throw new Error(`app.js is missing ${name}`);
  let i = start + marker.length;
  let depth = 0;
  for (let j = i; j < source.length; j++) {
    if (source[j] === "{") depth++;
    else if (source[j] === "}") {
      depth--;
      if (depth === 0) return Function(`"use strict"; return (${source.slice(i, j + 1)});`)();
    }
  }
  throw new Error(`Could not read ${name}`);
}

const games = read("games.csv");
const teams = read("teams.csv");
const engine = Playoffs.create({ games, teams });

assert(Playoffs.seasonShape(2018).spots === 6, "2018 should have 6 playoff spots");
assert(Playoffs.seasonShape(2019).spots === 6, "2019 should have 6 playoff spots");
assert(Playoffs.seasonShape(2020).spots === 7, "2020 should have 7 playoff spots");
assert(Playoffs.seasonShape(2021).spots === 7 && Playoffs.seasonShape(2021).weeks === 18, "2021+ is the 17-game / 18-week era");
assert(Playoffs.seasonShape(2026).stakesWeek === 15, "motivation window starts Week 15 in 18-week seasons");
assert(Playoffs.seasonShape(2019).stakesWeek === 14, "motivation window starts Week 14 in 17-week seasons");

function seeds(season, week, conf) {
  return engine.snapshot(season, week).conferences[conf].order.slice(0, engine.snapshot(season, week).shape.spots).map(t => t.team);
}

assert(seeds(2018, 18, "AFC").join() === "KC,NE,HOU,BAL,LAC,IND", `2018 AFC seeds ${seeds(2018, 18, "AFC")}`);
assert(seeds(2018, 18, "NFC").join() === "NO,LA,CHI,DAL,SEA,PHI", `2018 NFC seeds ${seeds(2018, 18, "NFC")}`);
assert(seeds(2020, 18, "NFC").join() === "GB,NO,SEA,WAS,TB,LA,CHI", `2020 NFC seeds ${seeds(2020, 18, "NFC")}`);
assert(seeds(2024, 19, "AFC").join() === "KC,BUF,BAL,HOU,LAC,PIT,DEN", `2024 AFC seeds ${seeds(2024, 19, "AFC")}`);
assert(seeds(2024, 19, "NFC").join() === "DET,PHI,TB,LA,MIN,WAS,GB", `2024 NFC seeds ${seeds(2024, 19, "NFC")}`);

const rams = engine.team(2024, 19, "LA");
const seahawks = engine.team(2024, 19, "SEA");
assert(rams.divRank === 1 && rams.seed === 4, "2024 Rams should win the NFC West on the strength-of-victory tiebreaker");
assert(seahawks.seed === 8 && seahawks.eliminated, "2024 Seahawks should finish 8th and eliminated after the regular season");

const week1 = engine.team(2026, 1, "CIN");
assert(Playoffs.displayLine(week1, 1).text === "—", "Week 1 playoff position should display as an em dash");
const week8 = Playoffs.displayLine(engine.team(2026, 8, "CIN"), 8);
assert(week8.text === "AFC #7" || /^AFC #\d+$/.test(week8.text), `early-season label should be seed only, got ${week8.text}`);
assert(!/Eliminated|Clinched|hunt|Locked|playoffs/i.test(week8.text), "early-season weeks should not show clinch/elimination badges");

const cin = engine.team(2026, 16, "CIN");
const ind = engine.team(2026, 16, "IND");
assert(cin && ind, "CIN and IND standings should exist for 2026 Week 16");
assert(cin.record === "9-5", `CIN should be 9-5 entering Week 16, got ${cin.record}`);
assert(ind.record === "4-10", `IND should be 4-10 entering Week 16, got ${ind.record}`);
assert(cin.gamesRemaining === 3 && ind.gamesRemaining === 3, "Week 16 should leave 3 games remaining");
assert(cin.seed <= 7 && !cin.eliminated, `CIN should still be alive, seed ${cin.seed} status ${cin.status}`);
assert(cin.status === "in_playoffs" || cin.status === "in_hunt" || cin.status === "clinched", `CIN status ${cin.status}`);
assert(ind.eliminated && ind.status === "eliminated", `IND should be eliminated, got ${ind.status}`);
assert(Playoffs.displayLine(cin, 16).text.includes("AFC #"), "CIN Week 16 label should include AFC seed");
assert(Playoffs.displayLine(ind, 16).text.includes("Eliminated"), "IND Week 16 label should say Eliminated");
assert(cin.gamesBehindWildCard <= 0, "CIN should not be behind the last AFC playoff spot");
assert(ind.gamesBehindWildCard > 0, "IND should be behind the last AFC playoff spot");

const hou = engine.team(2026, 16, "HOU");
assert(!hou.eliminated && hou.status === "in_hunt", `HOU 5-9 should still be in the hunt, got ${hou.status}`);

/* Head-to-head division tiebreaker on a tiny synthetic slate. */
const synthTeams = [
  { team_abbr: "CIN", team_conf: "AFC", team_division: "AFC North" },
  { team_abbr: "CLE", team_conf: "AFC", team_division: "AFC North" },
  { team_abbr: "BAL", team_conf: "AFC", team_division: "AFC North" },
  { team_abbr: "PIT", team_conf: "AFC", team_division: "AFC North" }
];
const synthGames = [];
function add(week, away, home, as, hs) {
  synthGames.push({ game_id: `${week}_${away}_${home}`, season: 2026, week, game_type: "REG", away_team: away, home_team: home, away_score: as, home_score: hs });
}
add(1, "CIN", "CLE", 24, 17); // CIN wins H2H
add(2, "CLE", "CIN", 20, 10); // CLE wins return? wait both 1-1 then
// Simpler: CIN and CLE both 1-1 overall? Let's make both 2-1, CIN beat CLE once, split otherwise vs BAL/PIT.
synthGames.length = 0;
add(1, "CIN", "CLE", 21, 17);
add(2, "BAL", "CIN", 14, 24);
add(3, "CIN", "PIT", 10, 27);
add(4, "CLE", "BAL", 28, 10);
add(5, "PIT", "CLE", 13, 20);
add(6, "BAL", "PIT", 30, 10);
const synth = Playoffs.create({ games: synthGames, teams: synthTeams.concat(teams) });
const cinS = synth.team(2026, 7, "CIN");
const cleS = synth.team(2026, 7, "CLE");
assert(cinS.w === 2 && cleS.w === 2, `synthetic records CIN ${cinS.record} CLE ${cleS.record}`);
assert(cinS.divRank === 1, `CIN should win the AFC North on head-to-head, ranks CIN ${cinS.divRank} CLE ${cleS.divRank}`);

const app = fs.readFileSync(path.join(root, "app.js"), "utf8");
const stadiums = extractObject(app, "STADIUMS");
const teamNames = extractObject(app, "TEAM_NAMES");
const stats = { 2026: read("stats_team_week_2026.csv"), 2025: read("stats_team_week_2025.csv") };
const injuries = { 2026: read("injuries_2026.csv") };
const model = create({ games, teams, stats, injuries, stadiums, teamNames });
const pred = model.predict({ game_id: "2026_16_CIN_IND" });
assert(pred, "model should price 2026 Week 16 CIN @ IND");
assert(pred.info.stakes && pred.info.stakes.active, "Week 16 should activate playoff stakes");
assert(pred.info.stakes.kind === "urgent-eliminated", `CIN vs IND should be urgent vs eliminated, got ${pred.info.stakes.kind}`);
assert(pred.comp.stakes < 0, `stakes should move the line toward CIN (away), got ${pred.comp.stakes}`);
assert(Math.abs(pred.comp.stakes + 0.8) < 1e-9, `urgent vs eliminated weight should be 0.8, got ${pred.comp.stakes}`);

const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
assert(html.includes("playoffs.js"), "index.html should load playoffs.js");
assert(app.includes("Playoff Position"), "matchup cards should show Playoff Position");
assert(app.includes("Playoff stakes / motivation"), "picks breakdown should include Playoff stakes");

console.log("Playoff standings checks passed");
console.log(`2026 Week 16 CIN ${Playoffs.displayLine(cin, 16).text} vs IND ${Playoffs.displayLine(ind, 16).text}`);
console.log(`CIN @ IND stakes ${pred.comp.stakes.toFixed(1)} · model spread ${pred.spread.toFixed(1)}`);
