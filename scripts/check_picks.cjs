#!/usr/bin/env node
"use strict";
/* Run the unchanged picks model against the saved 2026 week 15 slate. */

const fs = require("fs");
const path = require("path");
const { create } = require("../model.js");
const Playoffs = require("../playoffs.js");

const root = path.join(__dirname, "..");
const season = 2026;
const week = 15;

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

function extractObject(source, name) {
  const marker = `const ${name} = `;
  const start = source.indexOf(marker);
  if (start < 0) throw new Error(`app.js is missing ${name}`);
  let i = start + marker.length;
  if (source[i] !== "{") throw new Error(`${name} is not an object`);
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

const app = fs.readFileSync(path.join(root, "app.js"), "utf8");
const stadiums = extractObject(app, "STADIUMS");
const teamNames = extractObject(app, "TEAM_NAMES");
const games = read("games.csv");
const teams = read("teams.csv");
const stats = {};
stats[season] = read(`stats_team_week_${season}.csv`);
stats[season - 1] = read(`stats_team_week_${season - 1}.csv`);
const injuries = {};
injuries[season] = read(`injuries_${season}.csv`);

const model = create({ games, stats, injuries, stadiums, teamNames, teams });
if (!Playoffs.seasonShape(season).spots) {
  console.error("Playoff engine failed to load");
  process.exit(1);
}
const slate = games.filter(g => +g.season === season && +g.week === week && g.game_type === "REG");
if (slate.length !== 16) {
  console.error(`Expected 16 games, found ${slate.length}`);
  process.exit(1);
}

const picks = [];
for (const game of slate) {
  const prediction = model.predict({ game_id: game.game_id });
  if (!prediction || !Number.isFinite(prediction.spread)) {
    console.error(`No model line for ${game.away_team} @ ${game.home_team}`);
    process.exit(1);
  }
  picks.push({ game, prediction });
}

const suggested = picks.filter(item => item.prediction.tier !== "none");
if (!suggested.length) {
  console.error("The model returned a line for every game but no suggested pick");
  process.exit(1);
}

const finished = games.filter(g => +g.season === season && g.game_type === "REG" && g.home_score !== "" && +g.week < week);
const record = model.predict({ game_id: finished[0].game_id });
if (!record || !record.result) {
  console.error("A completed earlier game did not grade against the spread");
  process.exit(1);
}

for (const item of suggested.slice(0, 8)) {
  const p = item.prediction;
  const side = p.pick ? `${teamNames[p.pick.team] || p.pick.team} ${p.pick.line}` : "no pick";
  console.log(`${item.game.away_team} @ ${item.game.home_team}: ${p.tier} ${side} (edge ${Math.abs(p.edge).toFixed(1)})`);
}
console.log(`${suggested.length} suggested picks on the ${slate.length}-game week ${week} slate`);
