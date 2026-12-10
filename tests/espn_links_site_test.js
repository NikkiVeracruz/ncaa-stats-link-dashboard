// Runs the real site/app.js against a tiny stand-in for the browser page (no network).
"use strict";
const fs = require("fs"), vm = require("vm"), path = require("path"), assert = require("assert");
function el(tag) {
  return {tag, children: [], dataset: {}, className: "", textContent: "", value: "", _href: "",
    append(...c) { this.children.push(...c); }, replaceChildren(...c) { this.children = c; },
    addEventListener() {}, querySelectorAll() { return []; },
    set href(v) { this._href = v; }, get href() { return this._href; }};
}
const ctx = {document: {getElementById: () => el("x"), createElement: el},
  fetch: () => Promise.reject(new Error("offline")), setInterval() {}, URL, Intl, Date, console};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "site", "app.js"), "utf8"), ctx);

const L = {
  game_page: "https://www.espn.com/mens-college-basketball/game/_/gameId/1/a-b",
  box_score: "https://www.espn.com/mens-college-basketball/boxscore/_/gameId/1",
  play_by_play: "https://www.espn.com/mens-college-basketball/playbyplay/_/gameId/1"};
const same = (a, b) => assert.strictEqual(JSON.stringify(a), JSON.stringify(b));
const labels = (g) => ctx.espnChoices(g).map((x) => x[0]);

// Before the game: only the game page.
same(labels({state: "pre", espn_links: L}), ["ESPN game page"]);
// Live: box score, play-by-play, then the live page.
same(labels({state: "in", espn_links: L}), ["ESPN box score", "ESPN play-by-play", "ESPN live game page"]);
// Finished: box score and play-by-play only.
same(labels({state: "post", espn_links: L}), ["ESPN box score", "ESPN play-by-play"]);
// Finished or cancelled with nothing but a game page: fall back to it.
same(labels({state: "post", espn_links: {game_page: L.game_page}}), ["ESPN game page"]);
// Started but ESPN has not published a box score yet: show what exists.
same(labels({state: "in", espn_links: {game_page: L.game_page}}), ["ESPN live game page"]);
// Older saved games with no ESPN links, or missing pieces, show nothing and do not fail.
same(labels({state: "post"}), []);
same(labels({state: "pre", espn_links: {}}), []);
same(labels({state: "pre", espn_links: {box_score: L.box_score}}), []);

// The card itself: ESPN links come first, are real links, and open safely.
function find(n, tag, out = []) { if (n.tag === tag) out.push(n); (n.children || []).forEach((c) => find(c, tag, out)); return out; }
const game = {date_et: "2026-12-10", state: "post", completed: true, status_text: "Final", sports: ["MBB"],
  home_team: "Home", away_team: "Away", home_score: 70, away_score: 60, espn_links: L, reports: [],
  schools: {home: {name: "Home U", website: "https://example.edu", schedule_shortcut: null}, away: null},
  scoreboards: {MBB: "https://stats.ncaa.org/contests/scoreboards?division=1&sport_code=MBB"}};
const anchors = find(ctx.gameCard(game), "a");
same(anchors.slice(0, 2).map((a) => a.textContent), ["ESPN box score", "ESPN play-by-play"]);
assert.strictEqual(anchors[0].href, L.box_score);
assert.strictEqual(anchors[0].rel, "noopener noreferrer");
assert.strictEqual(anchors[0].target, "_blank");
// A bad address is dropped by the page too (defence in depth).
const bad = Object.assign({}, game, {espn_links: {box_score: "http://www.espn.com/x", play_by_play: "javascript:alert(1)"}});
same(find(ctx.gameCard(bad), "a").map((a) => a.textContent).filter((t) => t.startsWith("ESPN")), []);
console.log("site ESPN link tests passed");
