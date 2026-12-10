# Hanzi Grid, an Anki add-on.
# Copyright (C) 2026 bpachniewsk1
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Numbers worked out from the grid, for motivation and for sharing:

- coverage(): how much of everyday Chinese text the words you know make up
  (from data/frequency, see SOURCE.md there);
- history() and milestones(): your studied and mature words over time,
  and the days you passed round numbers or finished a level;
- topics(): your words grouped by everyday topic (food, travel …), from
  keywords in their English meaning (data/topics.json).

No user interface code, so it can be tested outside Anki.
"""

from __future__ import annotations

import json
import os
import re
import time

from . import grid_data

DATA = os.path.join(os.path.dirname(__file__), "data")
DAY_MS = 24 * 60 * 60 * 1000
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()

_frequency = None
_topics = None


def date_text(ms: float, year: bool = True) -> str:
    day = time.localtime(ms / 1000)
    return f"{day.tm_mday} {MONTHS[day.tm_mon - 1]}" + (f" {day.tm_year}" if year else "")


def load_frequency() -> dict[str, float]:
    """{word: occurrences per million words of running text}."""
    global _frequency
    if _frequency is None:
        with open(os.path.join(DATA, "frequency", "frequency.json"), encoding="utf-8") as file:
            _frequency = json.load(file)["per_million"]
    return _frequency


def coverage(entries, min_status: int) -> float:
    """Percent of everyday Chinese text made of words you know: every word
    (counted once) with at least `min_status`, weighted by how common it is.
    Words aren't the only thing in a text (names, rare words), so even every
    HSK word together comes to about 76%."""
    freq = load_frequency()
    known = {e.word.text for e in entries if e.card_id and e.status >= min_status}
    return sum(freq.get(word, 0) for word in known) / 1e4


def history(entries, now_ms: int, levels: int | None = None) -> list[tuple[int, int, int]]:
    """[(time ms, words studied by then, words that had become mature by
    then), ...], one point a week from your first answer to now (at least
    two points). `levels` N counts only HSK 1–N words."""
    items = [e for e in entries if e.card_id and (levels is None or (e.level is not None and e.level <= levels))]
    starts = sorted(e.studied_at for e in items if e.studied_at is not None)
    if not starts:
        return []
    matured = sorted(e.matured_at for e in items if e.matured_at is not None)
    first = starts[0]
    points = []
    t = first
    while True:
        t = min(t, now_ms)
        points.append((t, count_until(starts, t), count_until(matured, t)))
        if t >= now_ms:
            break
        t += 7 * DAY_MS
    if len(points) == 1:
        points.insert(0, (first, 0, 0))
    return points


def count_until(sorted_times: list[int], t: int) -> int:
    """How many of the (sorted) times are at or before t."""
    lo, hi = 0, len(sorted_times)
    while lo < hi:
        mid = (lo + hi) // 2
        if sorted_times[mid] <= t:
            lo = mid + 1
        else:
            hi = mid
    return lo


ROUND_NUMBERS = [50, 100, 250, 500, 750, 1000, 1500, 2000, 3000, 4000, 5000, 7500, 10000]


def milestones(entries, now_ms: int) -> tuple[list[tuple[int, str]], tuple[str, str] | None]:
    """([(time ms, "500 mature words"), ...], next) where next is
    ("1,000 mature words", "about 2 Feb" or "") for the next round number,
    with a date at the pace of the last 14 days.

    A level counts as done ("HSK 1 words all mature") on the day its last
    word first became mature."""
    words = [e for e in entries if e.card_id]
    matured = sorted(e.matured_at for e in words if e.matured_at is not None)
    reached = []
    for number in ROUND_NUMBERS:
        if len(matured) >= number:
            reached.append((matured[number - 1], f"{number:,} mature words"))
    by_level = {}
    for e in words:
        if e.level is not None and e.level <= 6:
            by_level.setdefault(e.level, []).append(e)
    for level, items in sorted(by_level.items()):
        if items and all(e.matured_at is not None for e in items):
            reached.append((max(e.matured_at for e in items), f"HSK {level} words all mature"))
    reached.sort()
    upcoming = None
    later = [n for n in ROUND_NUMBERS if n > len(matured)]
    if later:
        target = later[0]
        recent = count_until(matured, now_ms) - count_until(matured, now_ms - 14 * DAY_MS)
        pace = recent / 14
        when = f"about {date_text(now_ms + (target - len(matured)) / pace * DAY_MS, year=False)}" if pace else ""
        upcoming = (f"{target:,} mature words", when)
    return reached, upcoming


def chart_svg(points: list[tuple[int, int, int]], marks: list[tuple[int, str]]) -> str:
    """A small line chart of `points` (from history): studied (light) and
    mature (green), with a dot for each milestone in `marks`. Scales to its
    box; colours come from the page."""
    if len(points) < 2:
        return ""
    width, height, pad_l, pad_b, pad_t = 600, 150, 34, 18, 8
    t0, t1 = points[0][0], points[-1][0]
    top = max(max(p[1] for p in points), 1)
    nice = next((n for n in (10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000, 25000) if n >= top), top)

    def x(t):
        return pad_l + (width - pad_l - 4) * (t - t0) / max(t1 - t0, 1)

    def y(v):
        return pad_t + (height - pad_t - pad_b) * (1 - v / nice)

    def line(index):
        return " ".join(f"{x(p[0]):.1f},{y(p[index]):.1f}" for p in points)

    area = f"{x(t0):.1f},{y(0):.1f} " + line(2) + f" {x(t1):.1f},{y(0):.1f}"
    parts = [
        f"<svg class='chart' viewBox='0 0 {width} {height}' preserveAspectRatio='none' role='img' "
        f"aria-label='Words studied and mature over time'>",
        f"<line x1='{pad_l}' x2='{width}' y1='{y(0):.1f}' y2='{y(0):.1f}' class='axis'/>",
        f"<line x1='{pad_l}' x2='{width}' y1='{y(nice):.1f}' y2='{y(nice):.1f}' class='grid'/>",
        f"<text x='{pad_l - 6}' y='{y(nice) + 4:.1f}' text-anchor='end'>{nice:,}</text>",
        f"<text x='{pad_l - 6}' y='{y(0) + 4:.1f}' text-anchor='end'>0</text>",
        f"<polygon points='{area}' class='mature-area'/>",
        f"<polyline points='{line(1)}' class='studied'/>",
        f"<polyline points='{line(2)}' class='mature'/>",
    ]
    # Month labels along the bottom.
    seen = set()
    for t, _, _ in points:
        day = time.localtime(t / 1000)
        key = (day.tm_year, day.tm_mon)
        if key not in seen and day.tm_mday <= 7 or t == t0:
            seen.add(key)
            parts.append(f"<text x='{x(t):.1f}' y='{height - 3}' text-anchor='middle'>{MONTHS[day.tm_mon - 1]}</text>")
    for t, label in marks:
        if t0 <= t <= t1:
            mature_then = max((p[2] for p in points if p[0] <= t), default=0)
            parts.append(
                f"<circle cx='{x(t):.1f}' cy='{y(mature_then):.1f}' r='4' class='mark'>"
                f"<title>{label} · {date_text(t)}</title></circle>"
            )
    parts.append("</svg>")
    return "".join(parts)


def load_topics() -> list[tuple[str, list[str]]]:
    """[(topic, [keywords]), ...] from data/topics.json."""
    global _topics
    if _topics is None:
        with open(os.path.join(DATA, "topics.json"), encoding="utf-8") as file:
            _topics = [(t["name"], t["keywords"]) for t in json.load(file)["topics"]]
    return _topics


def topics(entries, min_status: int = grid_data.YOUNG) -> list[tuple[str, list]]:
    """[(topic, [entries]), ...]: your words (at least `min_status`) by
    everyday topic, most words first. A word joins a topic when a keyword
    is a whole word of its English meaning ("cat" in "cat", not in
    "category"); a word can be in several. Most common words first."""
    freq = load_frequency()
    result = []
    seen = set()
    words = []
    for e in entries:
        if e.card_id and e.status >= min_status and e.word.text not in seen:
            seen.add(e.word.text)
            meaning = e.word.meaning.lower()
            if re.search(r"classifier|measure word|particle|pronoun|suffix|prefix|surname", meaning):
                continue  # grammar words fit no topic
            # Only the first senses: 酒店 "hotel; restaurant", not its rarer ones.
            first = ";".join(re.split(r"[;/]", meaning)[:2])
            words.append((e, set(re.findall(r"[a-z]+", first))))
    for name, keywords in load_topics():
        keys = set(keywords)
        found = [e for e, tokens in words if tokens & keys]
        if found:
            found.sort(key=lambda e: -freq.get(e.word.text, 0))
            result.append((name, found))
    result.sort(key=lambda item: -len(item[1]))
    return result
