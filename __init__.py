# Hanzi Grid, an Anki add-on.
# Copyright (C) 2026 bpachniewsk1
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Hanzi Grid: one screen showing every Chinese character (or word) in your
collection, grouped by HSK level and coloured by how well you know it.

Open it with Tools > Hanzi Grid. Hover a tile for its pinyin and meaning.
In the Characters view, click a character to see every word that contains
it, grouped by level; in the Words view, click a word to see the answer
side of its card. Shift+click finds the cards in the Browser.

How the add-on is split up
--------------------------
- grid_data.py  reads the collection and works out the groups (no UI).
- __init__.py   (this file) adds the menu item, runs grid_data in the
                background, and shows the result in a window.
- previewer.py  the card preview window (built on Anki's own previewer).
- deck_widget.py the small progress summary on Anki's deck list.
- settings.py   the Settings window (decks, level source, fields …).
- themes.py     the looks: Modern, Seal, Ink, Clear and Classic.
- data/hsk3.1/  the official HSK 3.1 character lists (see SOURCE.md there).
- data/grammar/ the grammar points and notes for the Grammar view.
- data/classifiers/ which measure word each word takes (Measure words view).
- config.json   default settings; you can edit them under
                Tools > Add-ons > Hanzi Grid > Config. config.md is the help
                text Anki shows next to that editor.
"""

from __future__ import annotations

import functools
import json
import os
import re
import time
from html import escape

import aqt
from anki.collection import SearchNode
from aqt import mw
from aqt.operations import QueryOp
from aqt.qt import QAction, QDialog, QFileDialog, QVBoxLayout, qconnect
from aqt.utils import disable_help_button, openLink, restoreGeom, saveGeom, showInfo, showWarning, tooltip
from aqt.webview import AnkiWebView

# A relative import: Anki loaded this folder as a package, so we can import
# our other file from it.
from . import deck_widget, drill, grid_data, insights, share, themes
from .previewer import CharPreviewer
from .settings import SettingsDialog, selected_decks

# Folder with the official HSK 3.1 character and word lists, next to this file.
DATA_FOLDER = os.path.join(os.path.dirname(__file__), "data", "hsk3.1")

# The two ways to give characters a level (config key "levels").
OFFICIAL = "hsk3.1"
FROM_DECK = "deck"

# The four views (config key "view").
CHARS = "chars"
WORDS = "words"
GRAMMAR = "grammar"
MEASURE = "measure"
READING = "reading"
DRILL = "drill"

# The measure-word data (see data/classifiers/SOURCE.md).
CLASSIFIER_FILE = os.path.join(os.path.dirname(__file__), "data", "classifiers", "classifiers.json")

# The grammar notes (see data/grammar/SOURCE.md).
GRAMMAR_FOLDER = os.path.join(os.path.dirname(__file__), "data", "grammar")
WIKI_URL = "https://resources.allsetlearning.com/chinese/grammar/"

WEEK_MS = grid_data.WEEK_MS

# How many "Next up" tiles to show under each level.
NEXT_UP = 12

# Text and colour class for each status, used for the legend and the tiles.
STATUS_NAMES = {
    grid_data.UNSEEN: "Not studied",
    grid_data.LEARNING: "Learning",
    grid_data.YOUNG: "Young",
    grid_data.MATURE: "Mature",
    grid_data.WELL_KNOWN: "Well known",
    grid_data.MASTERED: "Mastered",
}

CSS = """
/* Hanzi font and size, from the Font and Size switches (body data-font,
   data-size; see font_html). Every hanzi rule below uses these two. */
body {
  --hz-font: "PingFang SC", "Noto Sans CJK SC", "Microsoft YaHei", sans-serif;
  --hz-k: 1; --hz-s: 1; --hz: calc(var(--hz-k) * var(--hz-s));
}
body[data-font="song"] { --hz-font: "Songti SC", "STSong", "Noto Serif CJK SC", "Noto Serif SC", "SimSun", serif; }
/* Kai is drawn a little smaller than Hei at the same size. */
body[data-font="kai"] { --hz-font: "Kaiti SC", "STKaiti", "KaiTi", "AR PL UKai CN", serif; --hz-k: 1.08; }
/* Traditional characters: the same three styles in their Taiwan fonts,
   which draw some strokes differently from the mainland ones. */
body[data-script="trad"] { --hz-font: "PingFang TC", "Noto Sans CJK TC", "Microsoft JhengHei", sans-serif; }
body[data-script="trad"][data-font="song"] { --hz-font: "Songti TC", "Noto Serif CJK TC", "Noto Serif TC", "PMingLiU", serif; }
body[data-script="trad"][data-font="kai"] { --hz-font: "Kaiti TC", "BiauKai", "DFKai-SB", "AR PL UKai TW", serif; }
body[data-size="s"] { --hz-s: .8; }
body[data-size="l"] { --hz-s: 1.3; }
body { margin: 1em 1.5em; }
/* The controls, in a quiet neutral style: segmented groups (.seg) of
   options, the current one raised; small muted text elsewhere. */
body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Inter", sans-serif; font-size: 14px; }
.legend { display: flex; flex-wrap: wrap; gap: .2em 1em; font-size: 12px; color: var(--fg-subtle, gray); margin: .6em 0 .2em; }
.legend span { white-space: nowrap; display: inline-flex; align-items: center; }
.legend .tile { display: inline-flex; width: 10px; height: 10px; min-width: 0; font-size: 10px; border-radius: 3px; margin-right: .4em; cursor: default; }
.legend .tile.weak::after { width: 4px; height: 4px; top: -2px; right: -2px; }
h2 { margin: 1.6em 0 .3em; font-size: 15px; font-weight: 600; }
h3 { margin: 1.2em 0 .3em; font-size: 1em; }
.counts { color: var(--fg-subtle, gray); font-size: 12px; margin: .35em 0 .6em; }
.note { color: var(--fg-subtle, gray); font-size: 12px; max-width: 44em; }
.switch, .tools { display: flex; flex-wrap: wrap; align-items: center; gap: .5em; margin: .6em 0 0; }
.switch .right { margin-left: auto; display: flex; flex-wrap: wrap; align-items: center; gap: .5em; }
.seg {
  display: inline-flex; padding: 2px; gap: 2px; border-radius: 8px;
  background: var(--canvas-inset, #f1f2f4); white-space: nowrap;
}
.seg > span {
  padding: .25em .75em; border-radius: 6px; cursor: pointer; color: var(--fg-subtle, #555); font-weight: 500;
}
.seg > span:hover { color: var(--fg, black); }
.seg > span.on {
  background: var(--canvas, white); color: var(--fg, black); cursor: default;
  box-shadow: 0 1px 2px rgba(0, 0, 0, .12), 0 0 0 1px rgba(0, 0, 0, .04);
}
.seg.hzs > span { padding: .25em .55em; }
.seg .f-hei { font-family: "PingFang SC", "Noto Sans CJK SC", sans-serif; }
.seg .f-song { font-family: "Songti SC", "STSong", "Noto Serif CJK SC", serif; }
.seg .f-kai { font-family: "Kaiti SC", "STKaiti", "KaiTi", serif; }
.switch button.settings, .look select, .tools input {
  font: inherit; color: var(--fg, black); background: var(--canvas, white);
  border: 1px solid var(--border-subtle, #e2e4e8); border-radius: 8px; padding: .3em .75em;
}
.switch button.settings { cursor: pointer; font-weight: 500; }
.switch button.settings:hover { background: var(--canvas-inset, #f1f2f4); }
.tools input { width: 12em; }
.tools .label { color: var(--fg-subtle, gray); font-size: 12px; }
details.about { margin: .7em 0 0; font-size: 12px; color: var(--fg-subtle, gray); max-width: 46em; }
details.about summary { cursor: pointer; list-style: none; }
details.about summary::-webkit-details-marker { display: none; }
details.about summary::before { content: "▸ "; }
details.about[open] summary::before { content: "▾ "; }
details.about p { margin: .4em 0 0; }

/* The Words over time chart. */
.card.wide { flex-basis: 100%; max-width: 46.5em; margin-bottom: .4em; }
.chart { width: 100%; height: 150px; display: block; margin-top: 6px; overflow: visible; }
.chart text { font-size: 10px; fill: var(--fg-subtle, gray); }
.chart .axis { stroke: var(--border-subtle, #d4d7dc); }
.chart .grid { stroke: var(--border-subtle, #e2e4e8); stroke-dasharray: 3 3; }
.chart polyline { fill: none; stroke-width: 2; vector-effect: non-scaling-stroke; }
.chart .studied { stroke: #94a3b8; }
.chart .mature { stroke: #16a34a; }
.chart .mature-area { fill: rgba(22, 163, 74, .12); }
.chart .mark { fill: #16a34a; stroke: var(--canvas, white); stroke-width: 2; }
.card .key { float: right; font-weight: normal; }
.card .key i { display: inline-block; width: 10px; height: 3px; margin: 0 4px 2px 10px; vertical-align: middle; }
.card .key .ks { background: #94a3b8; }
.card .key .km { background: #16a34a; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
.chip { font-size: 12px; padding: 2px 9px; border-radius: 999px; background: var(--canvas-inset, #f1f2f4); color: var(--fg-subtle, #555); }
.chip.next { background: rgba(22, 163, 74, .12); color: #15803d; }
details.lvfold > summary { cursor: pointer; list-style: none; display: flex; align-items: baseline; gap: .8em; }
details.lvfold > summary::-webkit-details-marker { display: none; }
details.lvfold > summary h2::before { content: "▸ "; color: var(--fg-subtle, gray); }
details.lvfold[open] > summary h2::before { content: "▾ "; }

/* Stat cards above the levels: goal, forecast, moved up this week. */
.cards { display: flex; flex-wrap: wrap; gap: 12px; margin: 1.2em 0 .4em; }
.card {
  flex: 1 1 13em; max-width: 22em; padding: 14px 16px; border-radius: 12px;
  border: 1px solid var(--border-subtle, #e2e4e8); background: var(--canvas, white);
}
.card .k { font-size: 12px; color: var(--fg-subtle, gray); font-weight: 500; }
.card .v { font-size: 28px; font-weight: 650; letter-spacing: -.02em; margin: 4px 0 2px; line-height: 1.15; }
.card .v small { font-size: 15px; font-weight: 500; color: var(--fg-subtle, gray); letter-spacing: 0; }
.card .sub { font-size: 12px; color: var(--fg-subtle, gray); }
.card .bar { height: 6px; margin-top: 8px; }
.card .bar > div { background: #16a34a; }
.toggle { display: inline-flex; align-items: center; gap: .5em; cursor: pointer; font-size: 12px; color: var(--fg-subtle, gray); user-select: none; }
.toggle input { display: none; }
.toggle .knob {
  width: 30px; height: 17px; border-radius: 9px; background: var(--border-subtle, #d4d7dc); position: relative; transition: background .15s;
}
.toggle .knob::after {
  content: ""; position: absolute; top: 2px; left: 2px; width: 13px; height: 13px; border-radius: 50%;
  background: white; box-shadow: 0 1px 2px rgba(0, 0, 0, .25); transition: transform .15s;
}
.toggle input:checked + .knob { background: #16a34a; }
.toggle input:checked + .knob::after { transform: translateX(13px); }

/* Progress bar: one coloured segment per status, side by side. Whatever
   is left over shows the grey track (= not studied yet). */
.bar {
  display: flex; height: 10px; border-radius: 5px; overflow: hidden;
  background: var(--canvas-inset, #e6e6e6); max-width: 40em;
}
.bar > div { height: 100%; }

.grid, .next { display: flex; flex-wrap: wrap; gap: 3px; }
.next { margin-bottom: .6em; align-items: center; }
.next .label { color: var(--fg-subtle, gray); font-size: .9em; margin-right: .4em; }
.tile {
  position: relative; height: 1.7em; min-width: 1.7em; font-size: calc(22px * var(--hz)); border-radius: 4px;
  display: flex; align-items: center; justify-content: center; cursor: pointer;
  font-family: var(--hz-font);
}
.tile.w { font-size: calc(18px * var(--hz)); padding: 0 .4em; height: 1.9em; }
.tile:hover { outline: 2px solid var(--fg, black); }
.tile.hide { display: none; }
.tile.none { cursor: default; background: none !important; outline: 1px dashed var(--fg-subtle, gray); color: var(--fg-subtle, gray) !important; }

/* Tiles that moved up (to mature, well known or mastered) in the last 7
   days: a green ring, pulsing twice when the grid opens. */
body[data-up="1"] .tile.up { box-shadow: 0 0 0 2px var(--canvas, white), 0 0 0 4px #22c55e; z-index: 1; }
body[data-up="1"] .grid .tile.up { animation: hg-up 1.4s ease-out 2; }
@keyframes hg-up {
  0% { box-shadow: 0 0 0 2px var(--canvas, white), 0 0 0 4px #22c55e, 0 0 0 4px rgba(34, 197, 94, .6); }
  100% { box-shadow: 0 0 0 2px var(--canvas, white), 0 0 0 4px #22c55e, 0 0 0 12px rgba(34, 197, 94, 0); }
}
.counts .upw { color: #16a34a; font-weight: 600; }

/* A red dot on tiles you keep forgetting. */
.tile.weak::after {
  content: ""; position: absolute; top: 2px; right: 2px; width: 6px; height: 6px;
  border-radius: 50%; background: #e0393e;
}

/* The Show filter hides tiles in the grids (not in the Next up rows). */
body[data-show="unseen"] .grid .tile:not(.s0) { display: none; }
body[data-show="progress"] .grid .tile:not(.s1):not(.s2) { display: none; }
body[data-show="mature"] .grid .tile:not(.s3):not(.s4):not(.s5) { display: none; }
body[data-show="weak"] .grid .tile:not(.weak) { display: none; }
body[data-show="up"] .grid .tile:not(.up) { display: none; }

/* The hover box with pinyin and meaning. It's one box for the whole page,
   moved next to whichever tile the mouse is over (see JS below). */
#tip {
  position: fixed; display: none; z-index: 30; max-width: 22em; pointer-events: none;
  padding: .5em .8em; border-radius: 6px; font-size: 14px;
  background: var(--canvas-elevated, white); color: var(--fg, black);
  border: 1px solid var(--border, #bbb); box-shadow: 0 2px 10px rgba(0, 0, 0, .25);
}
.hz { font-size: calc(26px * var(--hz)); font-family: var(--hz-font); }
.hz b { color: #c0392b; }
.py { font-size: 17px; margin-left: .4em; }
.mn { margin-top: .2em; }
.ft { margin-top: .4em; color: var(--fg-subtle, gray); font-size: 12px; }

/* The character panel: the words containing one character, by level. */
#panel {
  position: fixed; inset: 0; z-index: 20; display: none; align-items: flex-start;
  justify-content: center; padding: 3em 1em; background: rgba(0, 0, 0, .45); overflow: auto;
}
#panel .box {
  position: relative; width: 100%; max-width: 60em; max-height: calc(100vh - 6em); overflow: auto;
  padding: 1.2em 1.5em; border-radius: 10px;
  background: var(--canvas, white); color: var(--fg, black); box-shadow: 0 4px 30px rgba(0, 0, 0, .4);
}
#panel .close {
  position: absolute; top: .6em; right: .8em; font: inherit; font-size: 20px; line-height: 1;
  background: none; border: none; color: inherit; cursor: pointer;
}
#panel .pbtn { margin: .6em 0 .2em; }
#panel .pbtn button {
  font: inherit; padding: .2em .8em; margin-right: .4em; cursor: pointer;
  border: 1px solid var(--border-subtle, #ccc); border-radius: 1em; background: none; color: inherit;
}
#panel .mn { font-size: 15px; }

/* The Grammar view: one collapsible block per grammar point. */
.gp { margin: .25em 0; border: 1px solid var(--border-subtle, #ddd); border-radius: 6px; max-width: 52em; }
.gp.hide { display: none; }
.gp summary { padding: .4em .7em; cursor: pointer; display: flex; align-items: center; gap: .6em; }
.gp summary::-webkit-details-marker { display: none; }
.gp summary .tile { font-size: calc(16px * var(--hz)); height: 1.6em; min-width: 1.6em; flex: none; }
.gp summary .tile.w { font-size: calc(14px * var(--hz)); }
.gp summary .none { width: 1.6em; height: 1.6em; flex: none; }
.gp summary .pat { color: var(--fg-subtle, gray); font-size: .9em; margin-left: auto; white-space: nowrap; }
.gp .body { padding: .2em .9em .8em 1.1em; border-top: 1px solid var(--border-subtle, #eee); }
.gp .body p { margin: .5em 0; max-width: 46em; }
.gp table { border-collapse: collapse; margin: .4em 0; }
.gp td { padding: .15em .9em .15em 0; vertical-align: top; }
.gp td.zh { font-size: calc(19px * var(--hz)); font-family: var(--hz-font); white-space: nowrap; }
.gp td.py { color: var(--fg-subtle, gray); white-space: nowrap; }
.gp .links { margin-top: .4em; font-size: .9em; }
.gp .links a { margin-right: 1em; cursor: pointer; color: var(--fg-link, #0a66c2); text-decoration: underline; }
.gp .todo { color: var(--fg-subtle, gray); font-style: italic; }
.gcount { color: var(--fg-subtle, gray); font-size: .9em; margin: .2em 0 .5em; }
.gprog { max-width: 52em; margin-bottom: .5em; }
.gcheck {
  flex: none; width: 1.15em; height: 1.15em; border-radius: 4px; cursor: pointer;
  border: 2px solid var(--fg-subtle, #999); box-sizing: border-box; position: relative;
}
.gcheck:hover { border-color: var(--fg, black); }
.gp.done .gcheck { background: #2f8f57; border-color: #2f8f57; }
.gp.done .gcheck::after {
  content: ""; position: absolute; left: .32em; top: .08em; width: .3em; height: .6em;
  border: solid #fff; border-width: 0 .14em .14em 0; transform: rotate(45deg);
}
.gp.done summary > span:not(.tile):not(.gcheck):not(.pat) { color: var(--fg-subtle, gray); }
body[data-gshow="todo"] .gp.done, body[data-gshow="done"] .gp:not(.done) { display: none; }

/* The Measure words view: one collapsible block per measure word, with
   a tinted heading, and inside it one row per level. */
.mw { margin: .8em 0; border: 1px solid var(--border-subtle, #ddd); border-radius: 8px; overflow: hidden; }
.mw.hide, .lv.hide { display: none; }
.mw summary {
  padding: .55em .9em; cursor: pointer; display: flex; align-items: center; gap: .7em; flex-wrap: wrap;
  background: var(--canvas-inset, #f1f1f1); border-left: 5px solid var(--fg-subtle, #999);
}
.mw[open] summary { border-bottom: 1px solid var(--border-subtle, #ddd); }
.mw summary::-webkit-details-marker { display: none; }
.mw summary .tile { font-size: calc(20px * var(--hz)); height: 1.6em; min-width: 1.6em; flex: none; }
.mw summary .hz { font-size: calc(24px * var(--hz)); font-weight: bold; }
.mw summary .gloss { color: var(--fg-subtle, gray); font-size: .9em; }
.mw summary .pat { color: var(--fg-subtle, gray); font-size: .9em; margin-left: auto; white-space: nowrap; }
.mw .body { padding: .3em .9em .6em; }
.mw .bar { margin-top: .4em; }
.lv { display: flex; align-items: flex-start; gap: .8em; padding: .35em 0; border-top: 1px dashed var(--border-subtle, #e3e3e3); }
.lv .lvl { flex: none; width: 4.2em; padding-top: .45em; font-size: .85em; font-weight: bold; color: var(--fg-subtle, gray); }

/* The Reading view. */
.reading textarea {
  width: 100%; max-width: 60em; box-sizing: border-box; font: inherit; font-size: 16px; padding: .6em .8em;
  border: 1px solid var(--border-subtle, #ccc); border-radius: 6px; background: var(--canvas-elevated, white); color: var(--fg, black);
  font-family: var(--hz-font);
}
.rtext {
  max-width: 60em; font-size: calc(24px * var(--hz)); line-height: 1.9; margin: .6em 0 1em;
  font-family: var(--hz-font);
}
.rtext .rw { cursor: pointer; border-radius: 4px; padding: 0 1px; }
.rtext .rw:hover { outline: 2px solid var(--fg, black); }
.rtext .rw > span { border-radius: 3px; padding: 0 1px; }
.rtext .s0, .rtext .rw > .s0 { border: none; background: var(--canvas-inset, #eee); color: var(--fg-subtle, gray); }
.rtext .nx { border-bottom: 2px dotted #e0393e; color: var(--fg-subtle, gray); }
.nxnote { color: #e0393e; }
.tile sup { font-size: .55em; margin-left: .15em; color: var(--fg-subtle, gray); }

/* Find: matches get a yellow ring, the current one a blue ring. While
   searching, the Next up rows are hidden (their tiles repeat the grid's). */
.hits { margin-left: .6em; font-size: .9em; color: var(--fg-subtle, gray); }
.lsec.hide { display: none; }
body.finding .next { display: none; }
.tile.hit { box-shadow: 0 0 0 3px #f5b301; z-index: 1; }
.tile.cur { box-shadow: 0 0 0 3px #2563eb, 0 0 12px 2px rgba(37, 99, 235, .45); transform: scale(1.15); z-index: 2; }
.gp.hit, .mw.hit { box-shadow: 0 0 0 2px #f5b301; }
.gp.cur, .mw.cur { box-shadow: 0 0 0 3px #2563eb; }

/* Status colours, shared by tiles and progress bars. */
.s0 { border: 1px solid var(--border-subtle, #ccc); color: var(--fg-subtle, gray); }
.s1 { background: #f2c14e; color: #222; }
.s2 { background: #9fd59a; color: #222; }
.s3 { background: #2f8f57; color: #fff; }
.s4 { background: #1b6b80; color: #fff; }
.s5 { background: #17472c; color: #ffd866; }
/* Well known: a gold line along the bottom of the tile, on the way to
   mastered's gold characters. */
.tile.s4 { background: linear-gradient(to top, #ffd866 3px, #1b6b80 3px); }
"""

# Clicks are sent to Python with pycmd(), Anki's bridge from the web page
# back to Python. One listener on the whole page handles every click:
# - buttons carry their command in data-cmd ("settings", "view:words" …);
#   "close" is handled here (it closes the character panel);
# - tiles carry two commands: data-click, and data-shift for Shift+click;
# - the Show pills (data-show) and the Find box only filter in the page.
# Hovering a tile copies its data-tip (HTML built in Python, already
# escaped) into the #tip box and places the box below the tile, or above
# it near the bottom of the window.
# Python opens the character panel by calling showPanel(html).
CONVERT_JS = """
// Simplified -> traditional (the 简 繁 switch). window.hgScript is the
// table from data/traditional (see tools/make_traditional.py): c one
// character, p words the characters alone get wrong (头发 -> 頭髮), a
// every choice for a character (发 -> 發 髮), t traditional -> simplified.
// The page is built in simplified; in traditional mode every text node is
// converted, and its simplified text kept to switch back. Text you type or
// paste (the Reading text) is left alone, see .noconv.
const HG = window.hgScript || {c: {}, p: {}, a: {}, t: {}, n: 1};
const HAN = /[\u3400-\u9fff\uf900-\ufaff]/;
function toTrad(text) {
  let out = "";
  for (let i = 0; i < text.length;) {
    if (!HAN.test(text[i])) { out += text[i++]; continue; }
    let hit = null;
    for (let len = Math.min(HG.n, text.length - i); len >= 2; len--) {
      hit = HG.p[text.substr(i, len)];
      if (hit) { i += len; break; }
    }
    if (!hit) { hit = HG.c[text[i]] || text[i]; i++; }
    out += hit;
  }
  return out;
}
function toSimp(text) {
  let out = "";
  for (const ch of text) out += HG.t[ch] || ch;
  return out;
}
const isTrad = () => document.body.dataset.script === "trad";
const original = new WeakMap();  // text node -> its simplified text
function convertNode(root) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const trad = isTrad();
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const parent = node.parentElement;
    if (!parent || parent.closest(".noconv, script, style, textarea")) continue;
    if (!original.has(node)) {
      if (!trad || !HAN.test(node.data)) continue;
      original.set(node, node.data);
    }
    const simp = original.get(node);
    const want = trad ? toTrad(simp) : simp;
    if (node.data !== want) node.data = want;
  }
}
// Content added later (the character panel, Reading results) too.
new MutationObserver((records) => {
  if (!isTrad()) return;
  for (const record of records) for (const node of record.addedNodes) {
    const root = node.nodeType === 1 ? node : node.parentElement;  // a text node: its element
    if (root && root.isConnected) convertNode(root);
  }
}).observe(document.body, {childList: true, subtree: true});
function setScript(value) {
  document.body.dataset.script = value;
  convertNode(document.body);
}
if (isTrad()) convertNode(document.body);
"""

JS = """
const tip = document.getElementById("tip");
const panel = document.getElementById("panel");
const panelBody = document.getElementById("panel-body");

${CONVERT}

function hideTip() { tip.style.display = "none"; }
document.addEventListener("mouseover", (event) => {
  const tile = event.target.closest("[data-tip]");
  if (!tile) return hideTip();
  tip.innerHTML = tile.dataset.tip;
  if (isTrad()) {
    // A character with several traditional forms: say which ones.
    const simp = (original.get(tile.firstChild) ?? tile.textContent).trim();
    const choices = !tile.classList.contains("w") && simp.length === 1 && HG.a[simp];
    if (choices) tip.insertAdjacentHTML("beforeend", `<div class='ft'>Traditional: ${choices.split(" ").join(" / ")} (depends on the word)</div>`);
  }
  tip.style.display = "block";
  const box = tile.getBoundingClientRect();
  const left = Math.min(box.left, window.innerWidth - tip.offsetWidth - 8);
  let top = box.bottom + 6;
  if (top + tip.offsetHeight > window.innerHeight) top = box.top - tip.offsetHeight - 6;
  tip.style.left = Math.max(8, left) + "px";
  tip.style.top = top + "px";
});
document.addEventListener("scroll", hideTip, true);

function showPanel(html) {
  panelBody.innerHTML = html;
  panel.style.display = "flex";
  panel.querySelector(".box").scrollTop = 0;
}
function closePanel() { panel.style.display = "none"; hideTip(); }

// The "Highlight them" switch for tiles that moved up this week.
document.addEventListener("change", (event) => {
  if (event.target.id !== "uptoggle") return;
  document.body.dataset.up = event.target.checked ? "1" : "0";
  pycmd("highlight_up:" + (event.target.checked ? "1" : "0"));
});

// The 简 繁 switch: convert the page now, let Python save it.
document.addEventListener("click", (event) => {
  const opt = event.target.closest("[data-hzscript]");
  if (!opt) return;
  setScript(opt.dataset.hzscript);
  for (const o of document.querySelectorAll("[data-hzscript]")) o.classList.toggle("on", o === opt);
  pycmd("script:" + opt.dataset.hzscript);
});

// Font and Size switches: change the page now, let Python save it.
document.addEventListener("click", (event) => {
  const opt = event.target.closest("[data-hzfont], [data-hzsize]");
  if (!opt) return;
  const isFont = "hzfont" in opt.dataset;
  const value = isFont ? opt.dataset.hzfont : opt.dataset.hzsize;
  document.body.dataset[isFont ? "font" : "size"] = value;
  for (const o of document.querySelectorAll(isFont ? "[data-hzfont]" : "[data-hzsize]")) o.classList.toggle("on", o === opt);
  pycmd((isFont ? "font:" : "font_size:") + value);
});

// The Look menu: swap the look's CSS now, and let Python save the choice.
const look = document.getElementById("look");
if (look) look.addEventListener("change", () => {
  const style = document.getElementById("hgtheme");
  if (style) style.textContent = window.hgThemes[look.value] || "";
  pycmd("theme:" + look.value);
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && panel.style.display === "flex") closePanel();
});

document.addEventListener("click", (event) => {
  if (event.target === panel) return closePanel();
  const button = event.target.closest("[data-cmd]");
  if (button) {
    if (button.dataset.cmd === "close") return closePanel();
    return pycmd(button.dataset.cmd);
  }
  const pill = event.target.closest(".pill[data-show]");
  if (pill) {
    document.body.dataset.show = pill.dataset.show;
    for (const p of document.querySelectorAll(".pill[data-show]")) p.classList.toggle("on", p === pill);
    return;
  }
  const tile = event.target.closest("[data-click]");
  if (!tile || !tile.dataset.click) return;  // no card (a word your decks lack)
  hideTip();
  pycmd(event.shiftKey ? tile.dataset.shift : tile.dataset.click);
});

// The Find box. Matching tiles (or grammar points) get a yellow ring,
// everything else is hidden, levels with no match are hidden too, and the
// page scrolls to the first match. Enter jumps to the next match, Esc
// clears. In the Characters view, typing a word (学生) also finds its
// characters; in the Grammar view the titles, patterns and key words are
// searched; in the Measure words view a measure word's heading (本, ben,
// "books") matches its whole block.
const find = document.getElementById("find");
const hits = document.getElementById("hits");
let matches = [];
let current = -1;

function showCurrent() {
  for (const m of document.querySelectorAll(".cur")) m.classList.remove("cur");
  if (current < 0 || !matches.length) return;
  const el = matches[current];
  el.classList.add("cur");
  el.scrollIntoView({ block: "center", behavior: "smooth" });
  hits.textContent = `${current + 1} / ${matches.length}`;
}

function runFind() {
  // Compared in simplified, so 學 finds 学 (and the page may show either).
  const query = toSimp(find.value.trim());
  const q = query.toLowerCase();
  const view = document.body.dataset.view;
  document.body.classList.toggle("finding", !!query);
  for (const el of document.querySelectorAll(".hit, .cur")) el.classList.remove("hit", "cur");
  matches = [];
  if (view === "grammar") {
    for (const point of document.querySelectorAll(".gp")) {
      const text = toSimp(point.querySelector("summary").textContent).toLowerCase();
      const match = !q || text.includes(q);
      point.classList.toggle("hide", !match);
      if (q && match) { point.classList.add("hit"); matches.push(point); }
    }
  } else if (view === "measure") {
    for (const block of document.querySelectorAll(".mw")) {
      const head = toSimp(block.querySelector("summary").textContent).toLowerCase();
      const whole = !q || head.includes(q);
      let any = false;
      for (const row of block.querySelectorAll(".lv")) {
        let rowAny = false;
        for (const tile of row.querySelectorAll(".tile")) {
          const match = whole || toSimp(tile.textContent).includes(query);
          tile.classList.toggle("hide", !match);
          if (q && match && !whole) { tile.classList.add("hit"); matches.push(tile); }
          rowAny = rowAny || match;
        }
        row.classList.toggle("hide", !rowAny);
        any = any || rowAny;
      }
      block.classList.toggle("hide", !any);
      if (q && whole) { block.classList.add("hit"); matches.push(block); }
      if (q && any) block.open = true;
    }
  } else {
    for (const tile of document.querySelectorAll(".grid .tile")) {
      const text = toSimp(tile.textContent);
      const match = !query || text.includes(query) || (view === "chars" && query.includes(text));
      tile.classList.toggle("hide", !match);
      if (query && match) { tile.classList.add("hit"); matches.push(tile); }
    }
  }
  // Hide whole levels without a match.
  for (const sec of document.querySelectorAll(".lsec")) {
    sec.classList.toggle("hide", !!query && !sec.querySelector(".hit"));
  }
  for (const m of matches) { const fold = m.closest("details.lvfold"); if (fold) fold.open = true; }
  if (!query) { hits.textContent = ""; current = -1; return; }
  if (!matches.length) { hits.textContent = "No matches"; current = -1; return; }
  current = 0;
  showCurrent();
}

if (find) {
  find.addEventListener("input", runFind);
  find.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && matches.length) {
      event.preventDefault();
      current = (current + (event.shiftKey ? matches.length - 1 : 1)) % matches.length;
      showCurrent();
    } else if (event.key === "Escape") {
      event.stopPropagation();
      find.value = "";
      runFind();
    }
  });
}

// Grammar checkboxes. preventDefault stops the click from also opening
// the point. Python stores the ticked points (see on_bridge_cmd).
function updateGrammarCounts() {
  for (const prog of document.querySelectorAll(".gprog")) {
    const band = prog.dataset.band;
    const sel = band === "all" ? ".gp.done" : `.gp.done[data-band="${CSS.escape(band)}"]`;
    const n = document.querySelectorAll(sel).length;
    prog.querySelector(".gdone-n").textContent = n;
    prog.querySelector(".bar > div").style.width = (100 * n / prog.dataset.total).toFixed(2) + "%";
  }
}
document.addEventListener("click", (event) => {
  const box = event.target.closest(".gcheck");
  if (box) {
    event.preventDefault();
    event.stopPropagation();
    const point = box.closest(".gp");
    const ticked = !point.classList.contains("done");
    point.classList.toggle("done", ticked);
    box.setAttribute("aria-checked", ticked ? "true" : "false");
    updateGrammarCounts();
    pycmd(`gdone:${ticked ? 1 : 0}:${point.dataset.id}`);
    return;
  }
  const pill = event.target.closest("[data-gshow]");
  if (pill) {
    document.body.dataset.gshow = pill.dataset.gshow;
    for (const p of document.querySelectorAll("[data-gshow]")) p.classList.toggle("on", p === pill);
  }
}, true);

// Expand / collapse every grammar point.
document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-open]");
  if (!button) return;
  for (const point of document.querySelectorAll(".gp, .mw")) point.open = button.dataset.open === "1";
});
"""
JS = JS.replace("${CONVERT}", CONVERT_JS)


# The switches at the top of the grid: (value, button text).
VIEW_CHOICES = [
    (CHARS, "Characters"),
    (WORDS, "Words"),
    (MEASURE, "Measure words"),
    (GRAMMAR, "Grammar"),
    (READING, "Reading"),
    (DRILL, "Drill"),
]
MEASURE_CHOICES = [
    ("classifier", "Measure word"),
    ("level", "HSK level"),
]
LEVEL_CHOICES = [
    (OFFICIAL, "Official HSK 3.1 list"),
    (FROM_DECK, "From my deck's words"),
]
SHOW_CHOICES = [
    ("all", "All"),
    ("unseen", "Not studied"),
    ("progress", "In progress"),
    ("mature", "Mature+"),
    ("weak", "Weak"),
    ("up", "Up this week"),
]

# Shown under the switches, so it's always clear where the levels come from.
LEVEL_NOTES = {
    OFFICIAL: (
        "Levels come from the <b>official HSK 3.1 character list</b> (the "
        "2025 HSK syllabus)."
    ),
    FROM_DECK: (
        "These are <b>not official HSK character levels</b>. Each character "
        "gets the lowest HSK level of any word in the chosen decks that contains it. "
        "Hover a character to see that word."
    ),
}
WORD_LEVEL_NOTES = {
    OFFICIAL: (
        "HSK 1–5 levels come from the <b>official HSK 3.1 word list</b>; "
        "official words missing from your decks are shown too, dashed. "
        "Other words use each note's HSK level field, or go under Other."
    ),
    FROM_DECK: (
        "Word levels come from each note's HSK level field. Words without one "
        "are listed under Other."
    ),
}
MEASURE_NOTE = (
    "Which measure word (classifier) each word takes, from <b>CC-CEDICT</b> "
    "(CC BY-SA 4.0). It marks mainly concrete nouns; a word that isn't listed "
    "usually takes 个. The tile in each heading is the measure word itself, "
    "coloured by how well you know it. A word that takes several measure "
    "words (狗: 只 or 条) is listed under each."
)
READING_NOTE = (
    "Paste any Chinese text: every character is coloured by how well you "
    "know it, the words are matched against your decks, and the words you "
    "haven't studied are listed by level. Nothing leaves your computer."
)
GRAMMAR_NOTE = (
    "Grammar points from the <b>Chinese Grammar Wiki</b> (AllSet Learning, "
    "CC BY-NC-SA 4.0), grouped by the HSK levels the wiki aligns its bands to. "
    "Each point links to its article and has a short note with examples "
    "written for Hanzi Grid. The coloured tile shows how well you know the "
    "point's key character or word in your decks; hover it for pinyin and "
    "meaning, click it to find its cards."
)
CLICK_HINTS = {
    CHARS: (
        "Hover a character for its pinyin and meaning. Click it to see every "
        "word that contains it, by level; Shift+click to open the Browser. "
        "A red dot marks characters you keep forgetting."
    ),
    WORDS: (
        "Hover a word for its pinyin and meaning. Click it to see the answer "
        "side of its card; Shift+click to open the Browser. A red dot marks "
        "words you keep forgetting."
    ),
    GRAMMAR: (
        "Click a grammar point to open it. Tick the box on the left once you've "
        "mastered a point; Show → To do lists what's left. Use Find to search "
        "by word or pattern."
    ),
    MEASURE: (
        "Hover a word for its pinyin and meaning. Click it to see the answer "
        "side of its card; Shift+click to open the Browser."
    ),
    READING: (
        "Hover a word in the text for its pinyin and meaning. Click it to see "
        "its card; Shift+click to open the Browser. A dotted underline marks "
        "characters that are in none of your decks."
    ),
    DRILL: (
        "Answer with a click or the keys 1–4; Enter goes on. Words you're "
        "still learning come up most. Nothing is saved to your cards."
    ),
}
DRILL_NOTE = (
    "20 questions for one HSK level: 12 on vocabulary (80% from that level, "
    "20% from lower ones; the words you've started first) and 8 on grammar "
    "(points of that level and below, from the Grammar view). HSK 4 uses "
    "the grammar of the HSK 4–5 band."
)

# A short text to try the Reading view with (written for the add-on).
SAMPLE_TEXT = (
    "我叫小明，今年二十岁，是一名大学生。我每天早上七点起床，先喝一杯咖啡，"
    "然后坐地铁去学校。我的专业是历史，虽然有点儿难，但是我很喜欢。\n"
    "周末的时候，我常常和朋友一起去公园跑步，或者在家看电影。上个月我去了北京，"
    "参观了长城和故宫，还吃了北京烤鸭，味道好极了。明年我想去上海工作，"
    "所以现在要努力学习，多练习听和说。"
)



def percent(part: int, whole: int) -> float:
    return 100 * part / whole if whole else 0


def progress(items, now_ms: int | None = None, show_up: bool = True) -> str:
    """A stacked bar (mastered, well known, mature, young, learning) plus a
    line of numbers, for a list of Tiles or Entries. Well known and
    mastered count as mature too, and mastered as well known.
    """
    now_ms = now_ms if now_ms is not None else int(time.time() * 1000)
    total = len(items)
    counts = {s: 0 for s in STATUS_NAMES}
    up_week = 0
    for item in items:
        counts[item.status] += 1
        if moved_up(item, now_ms):
            up_week += 1
    segments = "".join(
        f"<div class='s{s}' style='width:{percent(counts[s], total):.2f}%' "
        f"title='{STATUS_NAMES[s]}: {counts[s]}'></div>"
        for s in (grid_data.MASTERED, grid_data.WELL_KNOWN, grid_data.MATURE, grid_data.YOUNG, grid_data.LEARNING)
    )
    studied = total - counts[grid_data.UNSEEN]
    mastered = counts[grid_data.MASTERED]
    well_known = counts[grid_data.WELL_KNOWN] + mastered
    mature = counts[grid_data.MATURE] + well_known
    numbers = f"{studied:,} / {total:,} studied · {mature:,} mature"
    if well_known:
        numbers += f" · {well_known:,} well known"
    if mastered:
        numbers += f" · {mastered:,} mastered"
    if up_week and show_up:
        numbers += f" · <span class='upw' title='Became mature, well known or mastered in the last 7 days'>▲ {up_week}</span>"
    return f"<div class='bar'>{segments}</div><div class='counts'>{numbers}</div>"


def snapshot_html(grid: grid_data.Grid, config: dict, now_ms: int) -> str:
    """The Share page (see share.py)."""
    return share.build(
        grid, config, now_ms, goal_forecast(grid, config, now_ms), themes.theme(config)["colours"],
        CONVERT_JS, traditional_json(),
    )


def label_level(label: str) -> int | None:
    """3 for "HSK 3", 7 for "HSK 7–9", None for "Other"."""
    match = re.search(r"\d+", label)
    return int(match.group()) if match else None


def progress_numbers(items) -> str:
    """"634 / 10,882 studied · 300 mature" for a list of tiles or words."""
    studied = sum(1 for i in items if i.status > grid_data.UNSEEN)
    mature = sum(1 for i in items if i.status >= grid_data.MATURE)
    return f"{studied:,} / {len(items):,} studied · {mature:,} mature"


def history_html(grid: grid_data.Grid, now_ms: int) -> str:
    """The Progress card: words studied and mature over time, with your
    milestones and the next one."""
    points = insights.history(grid.entries, now_ms)
    reached, upcoming = insights.milestones(grid.entries, now_ms)
    chart = insights.chart_svg(points, reached)
    if not chart:
        return ""
    chips = "".join(
        f"<span class='chip' title='{insights.date_text(t)}'>{escape(label)} · {insights.date_text(t, year=False)}</span>"
        for t, label in reached[-6:]
    )
    if upcoming:
        name, when = upcoming
        chips += f"<span class='chip next'>Next: {escape(name)}{' · ' + escape(when) if when else ''}</span>"
    return (
        "<div class='card wide'><div class='k'>Words over time "
        "<span class='key'><i class='ks'></i>studied <i class='km'></i>mature</span></div>"
        f"{chart}<div class='chips'>{chips}</div></div>"
    )


def moved_up(item, now_ms: int) -> bool:
    """Did this Tile or Entry become mature, well known or mastered (its
    status now) in the last 7 days?"""
    up_at = getattr(item, "up_at", None)
    return item.status >= grid_data.MATURE and up_at is not None and up_at >= now_ms - WEEK_MS


def up_text(item) -> list[str]:
    """For a hover box: ["▲ mature on 1 Dec"] if it moved up this week."""
    if not moved_up(item, int(time.time() * 1000)):
        return []
    day = time.localtime(item.up_at / 1000)
    return [f"▲ {STATUS_NAMES[item.status].lower()} on {day.tm_mday} {MONTHS[day.tm_mon - 1]}"]


# The goal line above the levels (config "goal_level"): when will every
# word of HSK 1 to goal_level be mature, at your current pace?
PACE_DAYS = 14  # new words per day, averaged over this many days
DEFAULT_MATURE_AFTER = 35  # days from first answer to mature, if unknown
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def goal_forecast(grid: grid_data.Grid, config: dict, now_ms: int) -> dict | None:
    """How many HSK 1–N words are mature, and a forecast of the day all of
    them will be (config "goal_level" N; None when it's 0 or there are no
    such words).

    The forecast: the words you haven't started, at the number of new words
    you started per day over the last 14 days, plus how long a word takes
    you to become mature (the median over the words you started 30 to 150
    days ago, counting those not mature yet as slowest; 35 days if there
    are fewer than 10, or most aren't mature yet). Words in the list that
    your decks lack (dashed tiles) can't be studied and aren't counted.

    Returns {"label", "mature", "total", "when" (text or ""), "why"}.
    """
    goal = int(config.get("goal_level", 3) or 0)
    if goal <= 0:
        return None
    day = 24 * 60 * 60 * 1000
    target = [e for e in grid.entries if e.card_id and e.level is not None and e.level <= goal]
    if not target:
        return None
    label = "HSK 1" if goal == 1 else f"HSK 1–{goal}"
    mature = sum(1 for e in target if e.status >= grid_data.MATURE)
    result = {"label": label, "mature": mature, "total": len(target), "when": "", "why": ""}
    if mature == len(target):
        result.update(when="Reached", why=f"every {label} word is mature")
        return result

    started = sum(1 for e in grid.entries if e.studied_at is not None and e.studied_at >= now_ms - PACE_DAYS * day)
    pace = started / PACE_DAYS
    # Words you started 30 to 150 days ago: how long each took to become
    # mature, or "not yet" (infinite). Counting the ones not mature yet
    # keeps the slow words in, so the median isn't too hopeful.
    delays = sorted(
        (e.matured_at - e.studied_at) / day if e.matured_at is not None else float("inf")
        for e in grid.entries
        if e.studied_at is not None and now_ms - 150 * day <= e.studied_at <= now_ms - 30 * day
    )
    mature_after = delays[len(delays) // 2] if len(delays) >= 10 else float("inf")
    if mature_after == float("inf"):
        mature_after = DEFAULT_MATURE_AFTER
    unstarted = sum(1 for e in target if e.status == grid_data.UNSEEN)
    if unstarted and not pace:
        result["why"] = "start new words to see a forecast"
        return result
    if unstarted:
        last_start = now_ms + unstarted / pace * day
        rate = f"{pace:.0f}" if pace >= 1 else f"{pace:.1f}"
        why = f"{unstarted} to start at {rate} a day · mature in ~{mature_after:.0f} days"
    else:
        last_start = max(e.studied_at or now_ms for e in target if e.status < grid_data.MATURE)
        why = f"all started · mature in ~{mature_after:.0f} days"
    eta = time.localtime(max(last_start + mature_after * day, now_ms + day) / 1000)
    result.update(when=f"{eta.tm_mday} {MONTHS[eta.tm_mon - 1]} {eta.tm_year}", why=why)
    return result


def cards_html(grid: grid_data.Grid, config: dict, items: list, now_ms: int) -> str:
    """The stat cards above the levels: the goal, its forecast, and how many
    tiles moved up this week, with the switch for their green rings."""
    cards = []
    goal = goal_forecast(grid, config, now_ms)
    if goal:
        width = percent(goal["mature"], goal["total"])
        cards.append(
            f"<div class='card'><div class='k'>{goal['label']} words mature</div>"
            f"<div class='v'>{goal['mature']:,} <small>/ {goal['total']:,}</small></div>"
            f"<div class='sub'>{width:.0f}% of the goal</div>"
            f"<div class='bar'><div style='width:{width:.2f}%'></div></div></div>"
        )
        if goal["when"] or goal["why"]:
            cards.append(
                f"<div class='card'><div class='k'>Forecast</div>"
                f"<div class='v'>{escape(goal['when']) or '–'}</div>"
                f"<div class='sub' title='Based on your last {PACE_DAYS} days'>{escape(goal['why'])}</div></div>"
            )
    known = insights.coverage(grid.entries, grid_data.MATURE)
    studied = insights.coverage(grid.entries, grid_data.LEARNING)
    cards.append(
        "<div class='card' title='How much of everyday Chinese text is made of words you know, "
        "weighted by how common each word is (word frequencies from wordfreq)'>"
        "<div class='k'>Everyday text you know</div>"
        f"<div class='v'>{known:.0f}%</div>"
        f"<div class='sub'>of words in everyday Chinese are your mature words · {studied:.0f}% with all you've studied</div></div>"
    )
    up = sum(1 for item in items if moved_up(item, now_ms))
    checked = " checked" if config.get("highlight_up", True) else ""
    cards.append(
        "<div class='card'><div class='k'>Moved up this week</div>"
        f"<div class='v'>{up:,}</div>"
        f"<label class='toggle' title='A green ring on tiles that became mature, well known or mastered in the last 7 days'>"
        f"<input type='checkbox' id='uptoggle'{checked}><span class='knob'></span>Highlight them</label></div>"
    )
    return "<div class='cards'>" + "".join(cards) + "</div>"


def head_html(text: str, pinyin: str, meaning: str, highlight: str = "") -> str:
    """The top of a hover box or panel: word, pinyin, meaning."""
    head = escape(text)
    if highlight and text != highlight:
        # Highlight the character inside the longer word (escape() leaves
        # Chinese characters alone, so replace() still finds it).
        head = head.replace(highlight, f"<b>{highlight}</b>")
    return (
        f"<div><span class='hz'>{head}</span><span class='py'>{escape(pinyin)}</span></div>"
        f"<div class='mn'>{escape(meaning)}</div>"
    )


def tile_hover(tile: grid_data.Tile, grid: grid_data.Grid, config: dict) -> str:
    """The hover box for one character, e.g.

        学生 xué sheng        (the character in red)
        student
        Young · level from 学生 · 3 / 12 words studied
    """
    word = tile.word
    if word is None:
        top = head_html(tile.char, "", "Not in the chosen decks.")
    else:
        top = head_html(word.text, word.pinyin, word.meaning, highlight=tile.char)
    footer = [STATUS_NAMES[tile.status]]
    if config.get("levels", OFFICIAL) == FROM_DECK and tile.level_word:
        footer.append(f"level from {tile.level_word}")
    if tile.words:
        studied = sum(1 for i in tile.words if grid.entries[i].status > grid_data.UNSEEN)
        footer.append(f"{studied} / {len(tile.words)} words studied")
    if tile.lapses >= config.get("weak_lapses", 3):
        footer.append(f"forgotten {tile.lapses}× ({tile.lapsed_word})")
    footer.extend(up_text(tile))
    return top + f"<div class='ft'>{escape(' · '.join(footer))}</div>"


def entry_hover(entry: grid_data.Entry, config: dict) -> str:
    """The hover box for one word."""
    footer = [STATUS_NAMES[entry.status] if entry.card_id else "No card in your decks (or only suspended ones)"]
    if entry.label:
        footer.append(entry.label)
    if entry.lapses >= config.get("weak_lapses", 3):
        footer.append(f"forgotten {entry.lapses}×")
    footer.extend(up_text(entry))
    word = entry.word
    html = head_html(word.text, word.pinyin, word.meaning)
    if entry.classifiers:
        meta = load_classifiers()["meta"]
        parts = " · ".join(f"{c} ({meta.get(c, ['', ''])[0]})" if meta.get(c, ["", ""])[0] else c for c in entry.classifiers)
        if entry.classifier_sense:
            sense = entry.classifier_sense
            parts += f" — for {sense if len(sense) <= 40 else sense[:39].rstrip(' ;,') + '…'}"
        html += f"<div class='mn'>measure word: {escape(parts)}</div>"
    return html + f"<div class='ft'>{escape(' · '.join(footer))}</div>"


def tile_html(text: str, status: int, hover: str, click: str, shift: str, weak: bool, word: bool, up: bool = False) -> str:
    """One tile. The hover box's HTML goes in an attribute, so it's escaped
    a second time here (the browser undoes that when reading it)."""
    classes = (
        f"tile s{status}" + (" w" if word else "") + (" weak" if weak else "")
        + (" none" if not click else "") + (" up" if up else "")
    )
    return (
        f"<span class='{classes}' data-tip='{escape(hover, quote=True)}' "
        f"data-click='{escape(click, quote=True)}' data-shift='{escape(shift, quote=True)}'>"
        f"{escape(text)}</span>"
    )


def char_tile_html(tile: grid_data.Tile, grid: grid_data.Grid, config: dict) -> str:
    weak = tile.status > grid_data.UNSEEN and tile.lapses >= config.get("weak_lapses", 3)
    return tile_html(
        tile.char, tile.status, tile_hover(tile, grid, config),
        f"char:{tile.char}", f"search:{tile.char}", weak, word=False, up=moved_up(tile, int(time.time() * 1000)),
    )


def entry_tile_html(entry: grid_data.Entry, config: dict, char: str = "") -> str:
    """A word tile. In the character panel (`char` given), clicking steps
    through that character's words starting at this one."""
    weak = entry.status > grid_data.UNSEEN and entry.lapses >= config.get("weak_lapses", 3)
    click = f"cards:{char}:{entry.card_id}" if char else f"card:{entry.card_id}"
    if not entry.card_id:
        click = ""  # an official word your decks don't have: no card to show
    return tile_html(
        entry.word.text, entry.status, entry_hover(entry, config),
        click, f"search:{entry.word.text}", weak, word=True, up=moved_up(entry, int(time.time() * 1000)),
    )


def next_up_html(tiles_html: list[str]) -> str:
    if not tiles_html:
        return ""
    return "<div class='next'><span class='label'>Next up:</span>" + "".join(tiles_html) + "</div>"


def pills(choices, current: str, command: str) -> str:
    """A segmented group of buttons; the current one is raised."""
    parts = ["<span class='seg'>"]
    for value, text in choices:
        if value == current:
            parts.append(f"<span class='on'>{text}</span>")
        else:
            parts.append(f"<span data-cmd='{command}:{value}'>{text}</span>")
    parts.append("</span>")
    return "".join(parts)


def body_font_js(config: dict) -> str:
    """Script that puts the saved font and size on the page body."""
    font = config.get("font", themes.DEFAULT_FONT)
    size = config.get("font_size", themes.DEFAULT_SIZE)
    script = config.get("script", themes.DEFAULT_SCRIPT)
    return (
        f"document.body.dataset.font = {json.dumps(font)}; document.body.dataset.size = {json.dumps(size)};"
        f" document.body.dataset.script = {json.dumps(script)};"
        f" document.body.dataset.up = {json.dumps('1' if config.get('highlight_up', True) else '0')};"
    )


def look_html(config: dict) -> str:
    """The Look menu, top right. Every look's CSS is in the page, so
    changing it swaps the <style id='hgtheme'> at once (see JS) and tells
    Python to save the choice, without rebuilding the grid."""
    current = config.get("theme", themes.DEFAULT_THEME)
    options = "".join(
        f"<option value='{value}'{' selected' if value == current else ''}>{text}</option>"
        for value, text in themes.THEME_CHOICES
    )
    css = {value: themes.THEMES[value]["css"] for value, _ in themes.THEME_CHOICES}
    return (
        f"<label class='look' title='Look (Clear is safe for colour blindness)'><select id='look'>{options}</select></label>"
        f"<script>window.hgThemes = {json.dumps(css)};</script>"
    )


def font_html(config: dict) -> str:
    """The Font (黑 宋 楷) and Size (S M L) switches, top right next to
    Settings. Clicking one sets data-font / data-size on the page body,
    which the CSS turns into the hanzi font and size (see JS), and tells
    Python to save it, without rebuilding the grid."""
    font = config.get("font", themes.DEFAULT_FONT)
    size = config.get("font_size", themes.DEFAULT_SIZE)
    fonts = "".join(
        f"<span class='opt f-{value}{' on' if value == font else ''}' data-hzfont='{value}' title='{escape(hint)}'>{label}</span>"
        for value, label, hint in themes.FONT_CHOICES
    )
    sizes = "".join(
        f"<span class='opt{' on' if value == size else ''}' data-hzsize='{value}' title='{escape(hint)}'>{label}</span>"
        for value, label, hint in themes.SIZE_CHOICES
    )
    script = config.get("script", themes.DEFAULT_SCRIPT)
    scripts = "".join(
        f"<span class='opt{' on' if value == script else ''}' data-hzscript='{value}' title='{escape(hint)}'>{label}</span>"
        for value, label, hint in themes.SCRIPT_CHOICES
    )
    return (
        f"<span class='seg hzs noconv' title='Simplified or traditional'>{scripts}</span>"
        f"<span class='seg hzs' title='Font'>{fonts}</span>"
        f"<span class='seg' title='Size'>{sizes}</span>"
        f"<script>window.hgScript = {traditional_json()};</script>"
    )


@functools.cache
def traditional_json() -> str:
    """The simplified -> traditional table (data/traditional), as JSON for
    the page. Read once; it's about 260 KB."""
    path = os.path.join(os.path.dirname(__file__), "data", "traditional", "traditional.json")
    with open(path, encoding="utf-8") as file:
        return file.read().replace("</", "<\\/")


def build_html(grid: grid_data.Grid, config: dict, grammar_done: set | None = None) -> str:
    """Turn the Grid from grid_data.collect() into an HTML page body."""
    view = config.get("view", CHARS)
    levels = config.get("levels", OFFICIAL)  # OFFICIAL or FROM_DECK
    decks = selected_decks(config)
    weak_from = config.get("weak_lapses", 3)

    parts = ["<div class='switch'>"]
    parts.append(pills(VIEW_CHOICES, view, "view"))
    if view == CHARS:
        parts.append(pills(LEVEL_CHOICES, levels, "levels"))
    if view == MEASURE:
        measure_by = config.get("measure_by", "classifier")
        parts.append(pills(MEASURE_CHOICES, measure_by, "measure_by"))
    parts.append("<span class='right'>")
    parts.append(font_html(config))
    parts.append(look_html(config))
    parts.append("<button class='settings' data-cmd='share' title='Save a page of the words you know, to send to a tandem partner or teacher'>Share</button>")
    parts.append("<button class='settings' data-cmd='settings'>Settings</button>")
    parts.append("</span></div>")

    parts.append("<div class='tools'>")
    if view == GRAMMAR:
        parts.append("<span class='seg'><span class='pill' data-open='1'>Expand all</span><span class='pill' data-open='0'>Collapse all</span></span>")
        parts.append("<span class='seg'>")
        for value, text in (("all", "All"), ("todo", "To do"), ("done", "Mastered")):
            on = " on" if value == "all" else ""
            parts.append(f"<span class='pill{on}' data-gshow='{value}'>{text}</span>")
        parts.append("</span><input id='find' type='search' placeholder='Find 过, 把, de, if …'><span id='hits' class='hits'></span>")
    elif view == DRILL:
        pass  # the drill has its own buttons
    elif view == READING:
        parts.append("<span class='seg'><span class='pill' data-read='analyse'>Analyse</span><span class='pill' data-read='sample'>Sample text</span><span class='pill' data-read='clear'>Clear</span></span>")
    else:
        if view == MEASURE:
            parts.append("<span class='seg'><span class='pill' data-open='1'>Expand all</span><span class='pill' data-open='0'>Collapse all</span></span>")
        parts.append("<span class='seg'>")
        for value, text in SHOW_CHOICES:
            on = " on" if value == "all" else ""
            parts.append(f"<span class='pill{on}' data-show='{value}'>{text}</span>")
        hint = "书 or 本" if view == MEASURE else "学 or 学生"
        parts.append(f"</span><input id='find' type='search' placeholder='Find {hint}'><span id='hits' class='hits'></span>")
    parts.append("</div>")

    parts.append("<div class='legend'>")
    for status, name in STATUS_NAMES.items():
        parts.append(f"<span><span class='tile s{status}'></span>{name}</span>")
    parts.append(f"<span title='Forgotten {weak_from} or more times'><span class='tile s2 weak'></span>Weak</span>")
    parts.append("</div>")

    deck_text = ", ".join(escape(d) for d in decks) if decks else "all decks"
    level_note = {CHARS: LEVEL_NOTES[levels], WORDS: WORD_LEVEL_NOTES[levels], GRAMMAR: GRAMMAR_NOTE, MEASURE: MEASURE_NOTE, READING: READING_NOTE, DRILL: DRILL_NOTE}[view]
    parts.append(
        f"<details class='about'><summary>{deck_text} · about this view</summary>"
        f"<p>{level_note}</p><p>{CLICK_HINTS[view]}</p></details>"
    )

    if view == DRILL:
        index, points = load_grammar()
        level = int(config.get("drill_level", 3) or 3)
        pinyin = bool(config.get("drill_pinyin", True))
        parts.append(f"<style>{drill.CSS}</style>{drill.html(level if level in drill.LEVELS else 3, pinyin)}")
        parts.append("<div id='tip'></div>")
        parts.append(f"<script>window.hgDrill = {drill.data_json(grid, index, points)};</script>")
        parts.append(f"<script>document.body.dataset.view = {json.dumps(view)};{body_font_js(config)}{JS}</script>")
        parts.append(f"<script>{drill.JS}</script>")
        return "".join(parts)

    if view in (GRAMMAR, MEASURE, READING):
        if view == GRAMMAR:
            parts.append(grammar_html(grid, config, grammar_done))
        elif view == MEASURE:
            parts.append(measure_html(grid, config))
        else:
            parts.append(reading_html(grid, config))
        parts.append("<div id='tip'></div>")
        parts.append(f"<script>document.body.dataset.view = {json.dumps(view)};{body_font_js(config)}{JS}</script>")
        if view == READING:
            parts.append(f"<script>{READING_JS}</script>")
        return "".join(parts)

    if view == CHARS:
        groups = grid.chars

        def render(tile):
            return char_tile_html(tile, grid, config)

        def studyable(tile):
            return bool(tile.words)

    else:
        groups = grid.words

        def render(entry):
            return entry_tile_html(entry, config)

        def studyable(entry):
            return True

    now_ms = int(time.time() * 1000)
    every = [item for _, items in groups for item in items]
    parts.append(cards_html(grid, config, every, now_ms))
    parts.append(history_html(grid, now_ms))

    # The summary bar counts the levels up to your goal, so HSK 7–9's 5,000
    # words don't make your progress look tiny; all levels are a line below.
    goal = int(config.get("goal_level", 3) or 0)
    if goal:
        mine = [item for label, items in groups if (label_level(label) or 99) <= goal for item in items]
        parts.append(f"<h2>{'HSK 1' if goal == 1 else f'HSK 1–{goal}'}</h2>")
        parts.append(progress(mine, now_ms, show_up=False))
        parts.append(f"<div class='counts'>All levels: {progress_numbers(every)}</div>")
    else:
        parts.append("<h2>All levels</h2>")
        parts.append(progress(every, now_ms, show_up=False))

    for label, items in groups:
        # One section per level, so Find can hide the levels with no match.
        # Levels well above your goal start folded, to keep the page short.
        level = label_level(label)
        folded = bool(goal) and (level is None or level > goal + 1)
        parts.append("<section class='lsec'>")
        if folded:
            parts.append(f"<details class='lvfold'><summary><h2>{escape(label)}</h2>"
                         f"<span class='counts'>{progress_numbers(items)}</span></summary>")
        else:
            parts.append(f"<h2>{escape(label)}</h2>")
        parts.append(progress(items, now_ms))
        # The next tiles to learn: the first ones you haven't studied, in
        # deck order (frequency order in the xiehanzi deck).
        unseen = [i for i in items if i.status == grid_data.UNSEEN and studyable(i)]
        parts.append(next_up_html([render(i) for i in unseen[:NEXT_UP]]))
        parts.append("<div class='grid'>")
        parts.extend(render(item) for item in items)
        parts.append("</div>" + ("</details>" if folded else "") + "</section>")

    parts.append(
        "<div id='panel'><div class='box'><button class='close' data-cmd='close' title='Close (Esc)'>×</button>"
        "<div id='panel-body'></div></div></div>"
    )
    parts.append("<div id='tip'></div>")
    # The Find box behaves differently per view (see JS).
    parts.append(f"<script>document.body.dataset.view = {json.dumps(view)};{body_font_js(config)}{JS}</script>")
    return "".join(parts)


_classifiers = None  # the classifier data once loaded


def load_classifiers() -> dict:
    """{"words": {word: [[pinyin, [classifiers], sense], ...]},
    "meta": {classifier: [pinyin, gloss]}}; see tools/make_classifiers.py."""
    global _classifiers
    if _classifiers is None:
        with open(CLASSIFIER_FILE, encoding="utf-8") as file:
            _classifiers = json.load(file)
    return _classifiers


def classifier_head(classifier: str, grid: grid_data.Grid, config: dict) -> str:
    """A measure word's tile (its status in your decks), pinyin and gloss."""
    pinyin, gloss = load_classifiers()["meta"].get(classifier, ["", ""])
    return (
        key_tile_html(classifier, grid, config)
        + f"<span class='hz'>{escape(classifier)}</span><span class='py'>{escape(pinyin)}</span>"
        + f"<span class='gloss'>{escape(gloss)}</span>"
    )


def measure_html(grid: grid_data.Grid, config: dict) -> str:
    """The Measure words view: words grouped by the measure word they take
    (and by level inside), or by level and then measure word."""
    parts = []
    if config.get("measure_by", "classifier") == "level":
        for label, classifiers in grid_data.by_level_classifier(grid.entries):
            total = len({e.word.text for _, items in classifiers for e in items})
            parts.append(f"<h2>{escape(label)}</h2><div class='gcount'>{len(classifiers)} measure words · {total} words</div>")
            for classifier, items in classifiers:
                parts.append("<details class='mw' open><summary>")
                parts.append(classifier_head(classifier, grid, config))
                parts.append(f"<span class='pat'>{len(items)} words</span></summary><div class='body'>")
                parts.append(progress(items))
                parts.append(level_row(label, items, config))
                parts.append("</div></details>")
        return "".join(parts)

    groups = grid_data.by_classifier(grid.entries)
    with_cl = sum(1 for e in grid.entries if e.classifiers)
    parts.append(f"<div class='gcount'>{len(groups)} measure words · {with_cl} of {len(grid.entries)} words have one</div>")
    for classifier, levels in groups:
        items = [e for _, group in levels for e in group]
        general = classifier == grid_data.GENERAL_CLASSIFIER
        parts.append(f"<details class='mw'{'' if general else ' open'}><summary>")
        parts.append(classifier_head(classifier, grid, config))
        parts.append(f"<span class='pat'>{len(items)} words{' · the general measure word' if general else ''}</span></summary><div class='body'>")
        parts.append(progress(items))
        parts.extend(level_row(label, group, config) for label, group in levels)
        parts.append("</div></details>")
    return "".join(parts)


def level_row(label: str, entries, config: dict) -> str:
    """One row of a measure word block: the level on the left, its words
    on the right."""
    tiles = "".join(entry_tile_html(e, config) for e in entries)
    return f"<div class='lv'><span class='lvl'>{escape(label)}</span><div class='grid'>{tiles}</div></div>"


def reading_html(grid: grid_data.Grid, config: dict) -> str:
    """The Reading view: a text box, and the data the page needs to colour
    a text (every character's status, every word's status, level, pinyin,
    meaning and card), embedded as JSON for the JavaScript below."""
    chars = {char: tile.status for char, tile in grid.tiles.items()}
    words = {}
    for entry in grid.entries:
        text = entry.word.text
        if text and text not in words and entry.card_id:
            words[text] = [entry.status, entry.label, entry.word.pinyin, entry.word.meaning, entry.card_id]
    longest = max((len(w) for w in words), default=1)
    data = json.dumps(
        {"chars": chars, "words": words, "longest": min(longest, 8), "names": STATUS_NAMES, "sample": SAMPLE_TEXT},
        ensure_ascii=False,
    ).replace("</", "<\\/")
    return (
        "<div class='reading'>"
        "<textarea id='text' rows='7' placeholder='Paste Chinese text here, then click Analyse.'></textarea>"
        "<div id='stats' class='counts'></div>"
        "<div id='out' class='rtext noconv'></div>"
        "<div id='learn'></div>"
        "</div>"
        f"<script>window.hgReading = {data};</script>"
    )


# The Reading view's script: splits the text into the longest words your
# decks know (greedy, left to right), colours every character, and lists
# the words you haven't studied, by level.
READING_JS = r"""
(() => {
  const data = window.hgReading;
  const box = document.getElementById("text");
  const out = document.getElementById("out");
  const stats = document.getElementById("stats");
  const learn = document.getElementById("learn");
  const isHanzi = (ch) => /[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]/.test(ch);
  const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/'/g, "&#39;").replace(/"/g, "&quot;");

  function tip(word, info) {
    const [status, level, pinyin, meaning] = info;
    const foot = [data.names[status], level].filter(Boolean).join(" · ");
    return `<div><span class='hz'>${esc(word)}</span><span class='py'>${esc(pinyin)}</span></div>` +
      `<div class='mn'>${esc(meaning)}</div><div class='ft'>${esc(foot)}</div>`;
  }

  function analyse() {
    const text = box.value;
    // Looked up in simplified, so a traditional text works too; shown as
    // typed. toSimp keeps the length (one character for one).
    const simp = toSimp(text);
    try { localStorage.setItem("hanziGridText", text); } catch (e) {}
    const html = [];
    const seen = {};  // word -> count, for the list of words to learn
    let i = 0, charsTotal = 0, charsKnown = 0, charsMissing = 0, wordsTotal = 0, wordsKnown = 0;
    const byStatus = {0: 0, 1: 0, 2: 0, 3: 0, 4: 0, 5: 0};
    while (i < text.length) {
      const ch = simp[i];
      if (ch === "\n") { html.push("<br>"); i++; continue; }
      if (!isHanzi(ch)) { html.push(esc(text[i])); i++; continue; }
      // The longest word starting here that your decks contain.
      let word = null;
      for (let len = Math.min(data.longest, text.length - i); len >= 1; len--) {
        const candidate = simp.substr(i, len);
        if (data.words[candidate]) { word = candidate; break; }
      }
      if (word) {
        const info = data.words[word];
        wordsTotal++;
        if (info[0] > 0) wordsKnown++;
        seen[word] = (seen[word] || 0) + 1;
        let inner = "";
        for (let k = 0; k < word.length; k++) {
          const s = data.chars[word[k]] ?? 0;
          charsTotal++; byStatus[s]++;
          if (s > 0) charsKnown++;
          inner += `<span class='s${s}'>${esc(text[i + k])}</span>`;
        }
        html.push(`<span class='rw' data-tip='${esc(tip(word, info))}' data-click='card:${info[4]}' data-shift='search:${esc(word)}'>${inner}</span>`);
        i += word.length;
      } else {
        charsTotal++;
        const s = data.chars[ch];
        if (s === undefined) { charsMissing++; byStatus[0]++; html.push(`<span class='rw nx'>${esc(text[i])}</span>`); }
        else { byStatus[s]++; if (s > 0) charsKnown++; html.push(`<span class='rw s${s}' data-shift='search:${esc(ch)}' data-click='char:${esc(ch)}'>${esc(text[i])}</span>`); }
        i++;
      }
    }
    out.innerHTML = html.join("");
    if (!charsTotal) { stats.textContent = ""; learn.innerHTML = ""; return; }
    const pct = (a, b) => b ? Math.round(100 * a / b) : 0;
    stats.innerHTML = `<b>${pct(charsKnown, charsTotal)}% of characters</b> studied (${charsKnown} / ${charsTotal})` +
      ` · <b>${pct(wordsKnown, wordsTotal)}% of words</b> studied (${wordsKnown} / ${wordsTotal})` +
      ` · mature or better: ${byStatus[3] + byStatus[4] + byStatus[5]} characters` +
      (charsMissing ? ` · <span class='nxnote'>${charsMissing} characters in none of your decks</span>` : "");
    // Words to learn: the matched words you haven't studied, by level,
    // most frequent in the text first.
    const groups = {};
    for (const word of Object.keys(seen)) {
      const info = data.words[word];
      if (info[0] > 0) continue;
      const level = info[1] || "Other";
      (groups[level] = groups[level] || []).push(word);
    }
    const levels = Object.keys(groups).sort((a, b) => (a === "Other") - (b === "Other") || a.localeCompare(b, undefined, {numeric: true}));
    if (!levels.length) { learn.innerHTML = "<h2>Words to learn</h2><p class='note'>You have studied every word in this text.</p>"; return; }
    let list = "<h2>Words to learn</h2>";
    for (const level of levels) {
      const words = groups[level].sort((a, b) => seen[b] - seen[a]);
      list += `<div class='lv'><span class='lvl'>${esc(level)}</span><div class='grid'>` + words.map((w) => {
        const info = data.words[w];
        return `<span class='tile w s0' data-tip='${esc(tip(w, info))}' data-click='card:${info[4]}' data-shift='search:${esc(w)}'>${esc(w)}` +
          (seen[w] > 1 ? `<sup>${seen[w]}</sup>` : "") + `</span>`;
      }).join("") + "</div></div>";
    }
    learn.innerHTML = list;
  }

  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-read]");
    if (!button) return;
    if (button.dataset.read === "sample") box.value = isTrad() ? toTrad(data.sample) : data.sample;
    if (button.dataset.read === "clear") box.value = "";
    analyse();
  });
  box.addEventListener("keydown", (event) => { if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) analyse(); });
  try { const saved = localStorage.getItem("hanziGridText"); if (saved) box.value = saved; } catch (e) {}
  analyse();
})();
"""


# The grammar points you've ticked, stored in the collection's own config
# (not the add-on's), so they sync with AnkiWeb and survive reinstalling.
GRAMMAR_DONE_KEY = "hanziGridGrammarDone"


def load_grammar_done() -> set:
    return set(mw.col.get_config(GRAMMAR_DONE_KEY, []) or [])


def save_grammar_done(point_id: str, ticked: bool) -> None:
    done = load_grammar_done()
    if ticked:
        done.add(point_id)
    else:
        done.discard(point_id)
    mw.col.set_config(GRAMMAR_DONE_KEY, sorted(done))


_grammar = None  # (index, points) once loaded


def load_grammar():
    """The grammar points (index.json) and notes (points.json)."""
    global _grammar
    if _grammar is None:
        with open(os.path.join(GRAMMAR_FOLDER, "index.json"), encoding="utf-8") as file:
            index = json.load(file)
        with open(os.path.join(GRAMMAR_FOLDER, "points.json"), encoding="utf-8") as file:
            points = {k: v for k, v in json.load(file).items() if not k.startswith("_")}
        _grammar = (index, points)
    return _grammar


def key_tile_html(key: str, grid: grid_data.Grid, config: dict) -> str:
    """The coloured tile for a grammar point's key character or word: its
    status in your decks, with the usual hover box and click."""
    if not key:
        return "<span class='none'></span>"
    tile = grid.tiles.get(key)
    if tile is not None:
        return char_tile_html(tile, grid, config)
    entry = next((e for e in grid.entries if e.word.text == key), None)
    if entry is not None:
        return entry_tile_html(entry, config)
    # Not in the decks at all: a plain grey tile.
    return f"<span class='tile s0 w'>{escape(key)}</span>"


def grammar_progress(done: int, total: int, band: str) -> str:
    """"12 / 40 mastered" with a small bar; the page script keeps it up to
    date when you tick a point."""
    width = 100 * done / total if total else 0
    return (
        f"<div class='gprog' data-band='{escape(band, quote=True)}' data-total='{total}'>"
        f"<div class='bar'><div class='s3' style='width:{width:.2f}%'></div></div>"
        f"<div class='counts'><b class='gdone-n'>{done}</b> / {total} mastered</div></div>"
    )


def grammar_html(grid: grid_data.Grid, config: dict, done: set | None = None) -> str:
    """The Grammar view: every point by level, as collapsible blocks, each
    with a checkbox you tick once you've mastered it (`done` holds the ids
    of the ticked points)."""
    done = done or set()
    index, points = load_grammar()
    # Notes with their own url and level (not in the wiki index) join the
    # level they name.
    extra = {}
    for key, note in points.items():
        if "url" in note:
            extra.setdefault(note.get("level", 3), []).append((key, note))
    bands = []
    for band in index:
        items = [(p["id"], p["title"], points.get(p["id"])) for p in band["points"]]
        items += [(key, note.get("title", key), note) for key, note in extra.get(band["level"], [])]
        bands.append((band, items))
    every = [key for _, items in bands for key, _, _ in items]
    parts = ["<h2>All levels</h2>", grammar_progress(sum(1 for k in every if k in done), len(every), "all")]
    for band, items in bands:
        label = band["label"]
        parts.append(f"<section class='lsec'><h2>{escape(label)} <span class='gcount'>({escape(band['cefr'])})</span></h2>")
        parts.append(grammar_progress(sum(1 for k, _, _ in items if k in done), len(items), label))
        for key, title, note in items:
            url = (note or {}).get("url") or WIKI_URL + key
            ticked = key in done
            parts.append(
                f"<details class='gp{' done' if ticked else ''}' data-id='{escape(key, quote=True)}' "
                f"data-band='{escape(label, quote=True)}'><summary>"
            )
            parts.append(
                f"<span class='gcheck' role='checkbox' aria-checked='{'true' if ticked else 'false'}' "
                "title='Tick when you have mastered this point'></span>"
            )
            parts.append(key_tile_html((note or {}).get("key", ""), grid, config))
            parts.append(f"<span>{escape(title)}</span>")
            if note:
                parts.append(f"<span class='pat'>{escape(note['pattern'])}</span>")
            parts.append("</summary><div class='body'>")
            if note:
                parts.append(f"<p>{escape(note['explain'])}</p><table>")
                for zh, py, en in note["examples"]:
                    parts.append(f"<tr><td class='zh'>{escape(zh)}</td><td class='py'>{escape(py)}</td><td>{escape(en)}</td></tr>")
                parts.append("</table>")
                if note.get("note"):
                    parts.append(f"<p>{escape(note['note'])}</p>")
            else:
                parts.append("<p class='todo'>No note written yet; the wiki article has the full explanation.</p>")
            parts.append("<div class='links'>")
            parts.append(f"<a data-cmd='link:{escape(url, quote=True)}'>Read on the Chinese Grammar Wiki ↗</a>")
            if note and note.get("key"):
                parts.append(f"<a data-cmd='search:{escape(note['key'], quote=True)}'>Find {escape(note['key'])} in the Browser</a>")
            parts.append("</div></div></details>")
        parts.append("</section>")
    return "".join(parts)


def panel_html(tile: grid_data.Tile, grid: grid_data.Grid, config: dict) -> str:
    """The character panel: the character, then every word containing it,
    grouped by the words' HSK levels, each a tile coloured by status."""
    entries = [grid.entries[i] for i in tile.words]
    word = tile.word
    if word is None:
        top = head_html(tile.char, "", "")
    else:
        # The character's own note, or (highlighted) its lowest-level word.
        top = head_html(word.text, word.pinyin, word.meaning, highlight=tile.char)
    meta = [STATUS_NAMES[tile.status]]
    if tile.lapses >= config.get("weak_lapses", 3):
        meta.append(f"forgotten {tile.lapses}× ({tile.lapsed_word})")
    parts = [top, f"<div class='ft'>{escape(' · '.join(meta))}</div>"]
    parts.append(progress(entries))
    char_attr = escape(tile.char, quote=True)
    parts.append(
        "<div class='pbtn'>"
        f"<button data-cmd='cards:{char_attr}:'>Open all {len(entries)} cards</button>"
        f"<button data-cmd='search:{char_attr}'>Find in Browser</button>"
        "</div>"
    )

    groups = {}  # level number -> (label, [entries]); keeps the words' order
    other = []
    for entry in entries:
        if entry.level is not None:
            groups.setdefault(entry.level, (entry.label, []))[1].append(entry)
        else:
            other.append(entry)
    ordered = [groups[level] for level in sorted(groups)]
    if other:
        ordered.append(("Other", other))
    for label, items in ordered:
        parts.append(f"<h3>{escape(label)}</h3><div class='grid'>")
        parts.extend(entry_tile_html(entry, config, char=tile.char) for entry in items)
        parts.append("</div>")
    return "".join(parts)


class HanziGridDialog(QDialog):
    def __init__(self, grid: grid_data.Grid, config: dict) -> None:
        super().__init__(mw)
        self.config = config
        self.grid = grid
        self.previewer: CharPreviewer | None = None
        self.setWindowTitle("Hanzi Grid")
        disable_help_button(self)

        # AnkiWebView is Anki's web view (a small browser). Most of Anki's
        # own screens use it, and it comes with Anki's styling and night mode.
        self.web = AnkiWebView(parent=self, title="hanzi grid")
        self.web.set_bridge_command(self.on_bridge_cmd, self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.web)

        # Remember the window size between openings (stored in the profile).
        restoreGeom(self, "hanziGrid", default_size=(900, 700))
        # js=[] means: don't load jQuery, we don't need it.
        self.web.stdHtml(
            build_html(grid, config, load_grammar_done() if config.get("view") == GRAMMAR else None),
            css=[],
            js=[],
            head=f"<style>{CSS}</style><style id='hgtheme'>{themes.theme(config)['css']}</style>",
            context=self,
        )
        self.show()

    def on_bridge_cmd(self, cmd: str) -> None:
        """Called when the page runs pycmd("...")."""
        if cmd == "settings":
            open_settings()
        elif cmd == "share":
            self.save_snapshot()
        elif cmd.startswith("levels:"):
            self.config["levels"] = cmd[len("levels:"):]
            save_config(self.config)
        elif cmd.startswith("font:") or cmd.startswith("font_size:") or cmd.startswith("script:"):
            # Like theme: the page has switched already; just remember it.
            key, _, value = cmd.partition(":")
            self.config[key] = value
            mw.addonManager.writeConfig(__name__, self.config)
        elif cmd.startswith("drill_pinyin:"):
            self.config["drill_pinyin"] = cmd.endswith(":1")
            mw.addonManager.writeConfig(__name__, self.config)
        elif cmd.startswith("drill_level:"):
            self.config["drill_level"] = int(cmd[len("drill_level:"):])
            mw.addonManager.writeConfig(__name__, self.config)
        elif cmd.startswith("highlight_up:"):
            self.config["highlight_up"] = cmd.endswith(":1")
            mw.addonManager.writeConfig(__name__, self.config)
        elif cmd.startswith("theme:"):
            # The page has already switched its look; just remember it.
            # No rebuild: the deck-list summary picks it up on its next redraw.
            self.config["theme"] = cmd[len("theme:"):]
            mw.addonManager.writeConfig(__name__, self.config)
        elif cmd.startswith("view:"):
            self.config["view"] = cmd[len("view:"):]
            save_config(self.config)
        elif cmd.startswith("measure_by:"):
            self.config["measure_by"] = cmd[len("measure_by:"):]
            save_config(self.config)
        elif cmd.startswith("char:"):
            self.open_panel(cmd[len("char:"):])
        elif cmd.startswith("card:"):
            # A word tile in the Words view: preview that one card.
            card_id = int(cmd[len("card:"):])
            entry = next((e for e in self.grid.entries if e.card_id == card_id), None)
            self.open_preview(entry.word.text if entry else "Word", [card_id])
        elif cmd.startswith("cards:"):
            # "cards:学:<card id>" from the panel: every card of 学, starting
            # at that word ("cards:学:" starts at the first one).
            char, _, start = cmd[len("cards:"):].partition(":")
            tile = self.grid.tiles.get(char)
            if tile is None or not tile.words:
                return
            card_ids = [self.grid.entries[i].card_id for i in tile.words]
            index = card_ids.index(int(start)) if start and int(start) in card_ids else 0
            self.open_preview(char, card_ids, index)
        elif cmd.startswith("search:"):
            browser = aqt.dialogs.open("Browser", mw)
            browser.search_for(self.search_for_text(cmd[len("search:"):]))
        elif cmd.startswith("gdone:"):
            # "gdone:1:<point id>" ticks a grammar point, "gdone:0:…" unticks.
            flag, _, point_id = cmd[len("gdone:"):].partition(":")
            save_grammar_done(point_id, flag == "1")
        elif cmd.startswith("link:"):
            openLink(cmd[len("link:"):])

    def search_for_text(self, text: str) -> str:
        """Browser search for cards in the chosen decks whose word contains
        `text`, like:  ("deck:Anki xiehanzi") Simplified:*学*

        SearchNode lets Anki build (and escape) the deck part, so deck names
        with special characters still work.
        """
        col = mw.col
        fields = " OR ".join(
            f'"{escape_search(field)}:*{escape_search(text)}*"' for field in self.config["hanzi_fields"]
        )
        decks = [SearchNode(deck=name) for name in selected_decks(self.config)]
        if not decks:
            return col.build_search_string(fields)
        return col.build_search_string(col.group_searches(*decks, joiner="OR"), fields)

    def save_snapshot(self) -> None:
        """Ask where to save the Share page, then write it there."""
        now_ms = int(time.time() * 1000)
        day = time.strftime("%Y-%m-%d")
        default = os.path.join(os.path.expanduser("~/Desktop"), f"my-chinese-words-{day}.html")
        path, _ = QFileDialog.getSaveFileName(self, "Save a page to share", default, "Web page (*.html)")
        if not path:
            return
        html = snapshot_html(self.grid, self.config, now_ms)
        with open(path, "w", encoding="utf-8") as file:
            file.write(html)
        showInfo(
            f"Saved to {path}\n\nSend this file to your tandem partner: it opens in any web browser, "
            "also on a phone, without Anki. Make a new one whenever you want to show your progress.",
            parent=self,
        )

    def open_panel(self, char: str) -> None:
        tile = self.grid.tiles.get(char)
        if tile is None or not tile.words:
            # Possible with the official list: e.g. 著 is HSK 4 but no word
            # in the xiehanzi deck uses it.
            tooltip(f"No card in the chosen decks contains {char}.", parent=self)
            return
        html = panel_html(tile, self.grid, self.config)
        self.web.eval(f"showPanel({json.dumps(html)});")

    def open_preview(self, title: str, card_ids: list[int], index: int = 0) -> None:
        # One preview window at a time: close the previous one first.
        if self.previewer is not None:
            self.previewer.close()
        self.previewer = CharPreviewer(title, card_ids, on_close=self.on_preview_closed, index=index)
        self.previewer.open()

    def on_preview_closed(self) -> None:
        self.previewer = None

    def reject(self) -> None:
        # Runs when the window is closed (Esc or the close button).
        if self.previewer is not None:
            self.previewer.close()
        saveGeom(self, "hanziGrid")
        self.web.cleanup()
        super().reject()


# Keep a reference to the open window. Without one, Python could garbage-
# collect our dialog object while Qt is still showing it.
dialog: HanziGridDialog | None = None


def show_dialog(grid: grid_data.Grid, config: dict) -> None:
    global dialog
    if dialog is not None and dialog.isVisible():
        dialog.reject()  # close the old window; the new one has fresh data
    dialog = HanziGridDialog(grid, config)


def escape_search(text: str) -> str:
    """Escape characters that have a special meaning in Anki searches."""
    for special in ("\\", '"', "*", "_", ":"):
        text = text.replace(special, "\\" + special)
    return text


def on_failure(error: Exception) -> None:
    """Called if building the grid raised an exception."""
    if isinstance(error, ValueError):
        # Our own, expected problems, e.g. a deck in the settings was
        # renamed or deleted. Explain them in a normal message.
        showWarning(str(error))
    else:
        # Anything else is a bug: let Anki show its error window, so the
        # traceback can be reported.
        raise error


def save_config(config: dict) -> None:
    """Store the settings (in meta.json, via Anki) and rebuild the grid."""
    mw.addonManager.writeConfig(__name__, config)
    open_grid()


def open_settings() -> None:
    config = mw.addonManager.getConfig(__name__)
    SettingsDialog(config, LEVEL_CHOICES, themes.THEME_CHOICES, on_save=save_config).exec()


def collect(config: dict) -> grid_data.Grid:
    """Read the collection with the given settings. Runs in a background
    thread (see open_grid), so it must not touch the user interface."""
    use_official = config.get("levels", OFFICIAL) == OFFICIAL
    return grid_data.collect(
        mw.col,
        hanzi_fields=config["hanzi_fields"],
        level_field=config["level_field"],
        mature_days=config["mature_days"],
        decks=selected_decks(config),
        mastered_days=config.get("mastered_days", 90),
        well_known_days=config.get("well_known_days", 45),
        pinyin_field=config.get("pinyin_field", ""),
        meaning_fields=config.get("meaning_fields", []),
        official_levels=grid_data.load_level_lists(DATA_FOLDER) if use_official else None,
        official_words=grid_data.load_word_lists(DATA_FOLDER) if use_official else None,
        classifiers=load_classifiers()["words"],
    )


def open_grid() -> None:
    config = mw.addonManager.getConfig(__name__)

    # Reading ~10,000 notes takes a moment. QueryOp runs the work in a
    # background thread so Anki doesn't freeze, then calls `success` back on
    # the main thread, where it's safe to create windows.
    QueryOp(
        parent=mw,
        op=lambda col: collect(config),
        success=lambda grid: show_dialog(grid, config),
    ).failure(on_failure).with_progress("Building Hanzi Grid…").run_in_background()


# Add "Hanzi Grid" to the Tools menu. Like hooks, this runs once at startup.
action = QAction("Hanzi Grid", mw)
qconnect(action.triggered, open_grid)
mw.form.menuTools.addAction(action)

# Make the "Config" button in Tools > Add-ons open our Settings window
# instead of Anki's raw JSON editor.
mw.addonManager.setConfigAction(__name__, open_settings)

# The progress summary on the deck list.
deck_widget.setup(open_grid, collect)
