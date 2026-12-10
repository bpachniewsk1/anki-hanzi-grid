# Hanzi Grid, an Anki add-on.
# Copyright (C) 2026 bpachniewsk1
# SPDX-License-Identifier: AGPL-3.0-or-later

"""The Share snapshot: one self-contained web page (no Anki needed, works
offline and on a phone) showing the words you know, for a tandem partner
or a teacher:

- a few numbers (mature words, text coverage, your goal);
- "New this week: use these with me", the words you started in the last
  7 days, with pinyin and meaning, so your partner can use them with you;
- "Ask me about", your words by everyday topic;
- every word of the levels you study, coloured by how well you know it
  (tap one for its pinyin and meaning), with a 简 繁 switch.

build() returns the page as a string; Python saves it where you choose.
No user interface code, so it can be tested outside Anki.
"""

from __future__ import annotations

import json
import re
from html import escape

from . import grid_data, insights

WEEK_MS = grid_data.WEEK_MS
STATUS_NAMES = {
    grid_data.UNSEEN: "Not learned yet",
    grid_data.LEARNING: "Learning",
    grid_data.YOUNG: "Young",
    grid_data.MATURE: "Mature",
    grid_data.WELL_KNOWN: "Well known",
    grid_data.MASTERED: "Mastered",
}

CSS = """
:root { color-scheme: light dark; --fg: #111827; --muted: #6b7280; --line: #e5e7eb; --soft: #f3f4f6; --bg: #ffffff; }
@media (prefers-color-scheme: dark) {
  :root { --fg: #f3f4f6; --muted: #9ca3af; --line: #374151; --soft: #1f2937; --bg: #111827; }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--fg); font: 15px/1.45 -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, sans-serif; }
main { max-width: 860px; margin: 0 auto; padding: 24px 16px 48px; }
header { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
h1 { font-size: 26px; margin: 0; letter-spacing: -.02em; }
.date { color: var(--muted); font-size: 13px; margin-top: 2px; }
h2 { font-size: 17px; margin: 30px 0 4px; }
.lead { color: var(--muted); font-size: 13px; margin: 0 0 10px; }
.seg { display: inline-flex; padding: 2px; gap: 2px; border-radius: 8px; background: var(--soft); }
.seg button { border: 0; background: none; color: var(--muted); font: inherit; padding: 4px 12px; border-radius: 6px; cursor: pointer; }
.seg button.on { background: var(--bg); color: var(--fg); box-shadow: 0 1px 2px rgba(0,0,0,.15); }
.stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 10px; margin-top: 20px; }
.stat { border: 1px solid var(--line); border-radius: 12px; padding: 12px 14px; }
.stat .k { font-size: 12px; color: var(--muted); }
.stat .v { font-size: 26px; font-weight: 650; letter-spacing: -.02em; }
.stat .v small { font-size: 14px; color: var(--muted); font-weight: 500; }
.stat .s { font-size: 12px; color: var(--muted); }
.new { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 8px; }
.new div { border: 1px solid var(--line); border-radius: 10px; padding: 8px 10px; }
.new b { font-size: 22px; font-weight: 600; font-family: var(--hz-font); }
.new span { color: var(--muted); margin-left: 6px; }
.new p { margin: 2px 0 0; font-size: 13px; }
details.topic { border: 1px solid var(--line); border-radius: 10px; margin: 6px 0; }
details.topic summary { padding: 8px 12px; cursor: pointer; font-weight: 500; }
details.topic summary span { color: var(--muted); font-weight: normal; }
details.topic .words { padding: 0 12px 10px; display: flex; flex-wrap: wrap; gap: 4px; }
.legend { display: flex; flex-wrap: wrap; gap: 4px 14px; font-size: 12px; color: var(--muted); margin: 6px 0; }
.legend i { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 5px; vertical-align: -1px; }
.level { margin-top: 18px; }
.level h3 { font-size: 15px; margin: 0 0 2px; }
.level .n { font-size: 12px; color: var(--muted); margin-bottom: 6px; }
.grid { display: flex; flex-wrap: wrap; gap: 4px; }
.tile { font-family: var(--hz-font); font-size: 18px; padding: 2px 8px; border-radius: 6px; cursor: pointer; min-width: 1.9em; text-align: center; }
body:not(.all) .tile.s0 { display: none; }
.toggle { font-size: 13px; color: var(--muted); display: inline-flex; gap: 6px; align-items: center; cursor: pointer; }
#tip { position: fixed; display: none; z-index: 10; max-width: 280px; background: var(--bg); color: var(--fg); border: 1px solid var(--line);
  border-radius: 10px; padding: 8px 12px; box-shadow: 0 6px 24px rgba(0,0,0,.18); font-size: 14px; }
#tip .hz { font-family: var(--hz-font); font-size: 26px; margin-right: 8px; }
#tip .py { color: var(--muted); }
#tip .ft { color: var(--muted); font-size: 12px; margin-top: 4px; }
footer { margin-top: 40px; color: var(--muted); font-size: 12px; }
body { --hz-font: "PingFang SC", "Noto Sans CJK SC", "Microsoft YaHei", sans-serif; }
body[data-script="trad"] { --hz-font: "PingFang TC", "Noto Sans CJK TC", "Microsoft JhengHei", sans-serif; }
"""

SCRIPT = """
const tip = document.getElementById("tip");
function hideTip() { tip.style.display = "none"; }
document.addEventListener("click", (event) => {
  const scriptButton = event.target.closest("[data-script]");
  if (scriptButton && scriptButton.tagName === "BUTTON") {
    setScript(scriptButton.dataset.script);
    for (const b of document.querySelectorAll("button[data-script]")) b.classList.toggle("on", b === scriptButton);
    return;
  }
  const tile = event.target.closest("[data-w]");
  if (!tile) return hideTip();
  const [text, pinyin, meaning, status, level] = window.hgWords[tile.dataset.w];
  const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;");
  tip.innerHTML = `<div><span class='hz'>${esc(text)}</span><span class='py'>${esc(pinyin)}</span></div>` +
    `<div>${esc(meaning)}</div><div class='ft'>${esc(window.hgNames[status])}${level ? " · " + esc(level) : ""}</div>`;
  tip.style.display = "block";
  const box = tile.getBoundingClientRect();
  tip.style.left = Math.max(8, Math.min(box.left, window.innerWidth - tip.offsetWidth - 8)) + "px";
  let top = box.bottom + 6;
  if (top + tip.offsetHeight > window.innerHeight) top = box.top - tip.offsetHeight - 6;
  tip.style.top = top + "px";
});
document.addEventListener("scroll", hideTip, true);
document.getElementById("showall").addEventListener("change", (event) => {
  document.body.classList.toggle("all", event.target.checked);
});
"""


class Tiles:
    """Word tiles that point into one table of words (pinyin, meaning,
    status, level), which the page's script turns into the tap box. Much
    smaller than putting the box into every tile."""

    def __init__(self):
        self.rows = []
        self.index = {}

    def tile(self, entry: grid_data.Entry) -> str:
        key = entry.word.text
        if key not in self.index:
            self.index[key] = len(self.rows)
            self.rows.append([entry.word.text, entry.word.pinyin, entry.word.meaning, entry.status, entry.label])
        return f"<span class='tile s{entry.status}' data-w='{self.index[key]}'>{escape(key)}</span>"

    def json(self) -> str:
        return json.dumps(self.rows, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def colour_css(colours: dict) -> str:
    """Tile colours from the look's {status: colour}."""
    rules = [".s0 { background: var(--soft); color: var(--muted); }"]
    for status in range(1, 6):
        text = "#1f2937" if status <= 2 else "#ffffff"
        rules.append(f".s{status} {{ background: {colours[status]}; color: {text}; }}")
    return "\n".join(rules)


def build(grid: grid_data.Grid, config: dict, now_ms: int, goal: dict | None, colours: dict,
          convert_js: str, traditional_json: str) -> str:
    """The snapshot page. `goal` is __init__.goal_forecast()'s result,
    `colours` the look's status colours, `convert_js` and
    `traditional_json` the simplified -> traditional converter and its
    table."""
    words = [e for e in grid.entries if e.card_id]
    tiles = Tiles()
    tile = tiles.tile
    freq = insights.load_frequency()
    studied = [e for e in words if e.status > grid_data.UNSEEN]
    mature = [e for e in words if e.status >= grid_data.MATURE]
    today = insights.date_text(now_ms)
    first = min((e.studied_at for e in studied if e.studied_at), default=None)

    stats = []
    if goal:
        stats.append(
            f"<div class='stat'><div class='k'>{goal['label']} words mature</div>"
            f"<div class='v'>{goal['mature']:,} <small>/ {goal['total']:,}</small></div>"
            f"<div class='s'>{escape(('Goal: ' + goal['when']) if goal['when'] and goal['when'] != 'Reached' else 'Goal reached' if goal['when'] else '')}</div></div>"
        )
    stats.append(
        f"<div class='stat'><div class='k'>Words studied</div><div class='v'>{len(studied):,}</div>"
        f"<div class='s'>{len(mature):,} of them known well</div></div>"
    )
    stats.append(
        f"<div class='stat'><div class='k'>Everyday text I know</div>"
        f"<div class='v'>{insights.coverage(words, grid_data.MATURE):.0f}%</div>"
        "<div class='s'>of the words in everyday Chinese</div></div>"
    )
    if first:
        stats.append(
            f"<div class='stat'><div class='k'>Learning since</div><div class='v'>{insights.date_text(first, year=False)}</div>"
            f"<div class='s'>{insights.date_text(first)}</div></div>"
        )

    # New this week: started in the last 7 days, most common first.
    new = sorted(
        (e for e in studied if e.studied_at and e.studied_at >= now_ms - WEEK_MS),
        key=lambda e: -freq.get(e.word.text, 0),
    )[:40]
    new_html = "".join(
        f"<div><b>{escape(e.word.text)}</b><span>{escape(e.word.pinyin)}</span><p>{escape(e.word.meaning)}</p></div>"
        for e in new
    ) or "<p class='lead'>No new words this week.</p>"

    topic_html = "".join(
        f"<details class='topic'><summary>{escape(name)} <span>· {len(items)} words</span></summary>"
        f"<div class='words'>{''.join(tile(e) for e in items[:60])}</div></details>"
        for name, items in insights.topics(words)
    )

    # The levels you study, up to one above your goal, every word; above
    # that only the words you've studied, together.
    goal_level = int(config.get("goal_level", 3) or 0) or 3
    levels = []
    beyond = []
    for label, items in grid.words:
        items = [e for e in items if e.card_id]
        match = re.search(r"\d+", label)
        number = int(match.group()) if match else 99
        known = sum(1 for e in items if e.status > grid_data.UNSEEN)
        if not items:
            continue
        if number > goal_level + 1:
            beyond.extend(e for e in items if e.status > grid_data.UNSEEN)
            continue
        levels.append(
            f"<section class='level'><h3>{escape(label)}</h3>"
            f"<div class='n'>{known:,} of {len(items):,} words studied · "
            f"{sum(1 for e in items if e.status >= grid_data.MATURE):,} known well</div>"
            f"<div class='grid'>{''.join(tile(e) for e in items)}</div></section>"
        )

    if beyond:
        levels.append(
            f"<section class='level'><h3>Other words I've studied</h3>"
            f"<div class='n'>{len(beyond):,} words from higher levels</div>"
            f"<div class='grid'>{''.join(tile(e) for e in beyond)}</div></section>"
        )
    legend = "".join(
        f"<span><i class='s{status}'></i>{name}</span>" for status, name in STATUS_NAMES.items() if status
    )
    script = config.get("script", "simp")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>My Chinese words · {escape(today)}</title>
<style>{CSS}{colour_css(colours)}</style></head>
<body data-script="{escape(script)}"><main>
<header><div><h1>My Chinese words</h1><div class="date">{escape(today)} · made with Hanzi Grid</div></div>
<div class="seg noconv"><button data-script="simp" class="{'on' if script != 'trad' else ''}">简</button><button data-script="trad" class="{'on' if script == 'trad' else ''}">繁</button></div></header>
<div class="stats">{''.join(stats)}</div>
<h2>New this week: use these with me</h2>
<p class="lead">Words I started learning in the last 7 days. Using them in conversation helps me remember them.</p>
<div class="new">{new_html}</div>
<h2>Ask me about</h2>
<p class="lead">The words I know, by topic. Tap a word for its pinyin and meaning.</p>
{topic_html or "<p class='lead'>Not enough words yet.</p>"}
<h2>All my words</h2>
<p class="lead">By HSK level, coloured by how well I know each one.</p>
<div class="legend">{legend}</div>
<label class="toggle"><input type="checkbox" id="showall"> Also show the words I haven't learned yet</label>
{''.join(levels)}
<footer>Hanzi Grid snapshot of {escape(today)}. Words and levels from the HSK 3.1 syllabus; meanings from my Anki deck.</footer>
</main><div id="tip"></div>
<script>window.hgScript = {traditional_json};
window.hgWords = {tiles.json()};
window.hgNames = {json.dumps({k: v for k, v in STATUS_NAMES.items()})};</script>
<script>{convert_js}{SCRIPT}</script>
</body></html>"""
