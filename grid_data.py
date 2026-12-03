# Hanzi Grid, an Anki add-on.
# Copyright (C) 2026 bpachniewsk1
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Work out, for every Chinese character in your collection, how well you know
it and which HSK level it belongs to.

This file only talks to the collection (`col`). It doesn't import anything
from `aqt` (Anki's user interface), so it can be tested outside Anki, and it
can run in a background thread without touching the screen.
"""

from __future__ import annotations

import html
import os
import re
from typing import NamedTuple

# Unicode ranges for Chinese characters (CJK Unified Ideographs, Extension A,
# and Compatibility Ideographs). Anything else in a field (pinyin, HTML,
# punctuation, Latin letters) is ignored.
HANZI = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")

# Fields can contain HTML such as <b>学</b> or <img src="...">. Removing the
# tags (everything between < and >) leaves just the text.
HTML_TAG = re.compile(r"<[^>]*>")


def strip_html(text: str) -> str:
    return HTML_TAG.sub("", text)


def plain_text(field: str) -> str:
    """A field as plain text on one line: no tags, no &amp; codes."""
    return " ".join(html.unescape(strip_html(field)).split())


# Cleaning up meaning fields for the hover text. The patterns fit the
# Anki-xiehanzi deck and do nothing on fields that look different:
# - headings such as "Common Meaning" (an element whose class contains
#   "title") are dropped;
# - its Definitions field has, per reading, divs with the character, pinyin,
#   zhuyin and <div class="meaning">. Only the meaning divs are kept;
# - numbers like "1." before each definition are dropped.
TITLE = re.compile(r'<(\w+)[^>]*class="[^"]*title[^"]*"[^>]*>.*?</\1>', re.S)
MEANING_DIV = re.compile(r'class="meaning">(.*?)(?:<div|</div>)', re.S)
DEF_NUMBER = re.compile(r'<span class="def-num">.*?</span>', re.S)
LINE_BREAK = re.compile(r"<br\s*/?>|</div>|</p>|</li>", re.I)


def meaning_text(field: str, limit: int = 120) -> str:
    """A meaning field as short plain text, e.g. "to learn; to study"."""
    field = "<br>".join(MEANING_DIV.findall(field)) or field
    field = DEF_NUMBER.sub("", TITLE.sub("", field))
    text = plain_text(LINE_BREAK.sub(";", field))
    # Line breaks became ";": tidy up empty and doubled separators.
    text = "; ".join(part.strip() for part in text.split(";") if part.strip())
    if len(text) > limit:
        text = text[: limit - 1].rstrip(" ;,") + "…"
    return text


class Word(NamedTuple):
    """A word from the deck, as shown when hovering a character."""

    text: str  # e.g. 学生
    pinyin: str  # e.g. xué sheng ("" if there's no pinyin field)
    meaning: str  # e.g. student ("" if there's no meaning field)


class Entry(NamedTuple):
    """One word (note) in the chosen decks: a tile in the Words view."""

    word: Word
    status: int  # UNSEEN … MASTERED, the best among the note's cards
    level: int | None  # from the note's HSK level field, e.g. 3
    label: str  # that field's text, e.g. "HSK 3" ("" if none)
    card_id: int  # the card to preview (the note's first card type)
    lapses: int  # how often you forgot it (most among the note's cards)
    studied_at: int | None  # time of your first answer, in ms (None: never)
    classifiers: tuple[str, ...]  # its measure words, e.g. ("本", "册")
    # When the note last rose to its current status, in ms; only for
    # MATURE and better (None otherwise, or if unknown). "Up this week".
    up_at: int | None = None
    # When a card of the note first became mature, in ms (None: never).
    matured_at: int | None = None
    # The sense the measure words are for, when the word has others too
    # (带 "band; belt" takes 条, 带 "to carry" doesn't). "" otherwise.
    classifier_sense: str = ""


class Tile(NamedTuple):
    """One character in the Characters view."""

    char: str
    status: int  # UNSEEN, LEARNING, YOUNG, MATURE, WELL_KNOWN or MASTERED
    # Shown when hovering: the character's own note if the deck has one
    # (学 on its own), otherwise the lowest-level word containing it.
    # None if no word in the chosen decks contains the character.
    word: Word | None
    # The lowest-level word containing the character ("" if none). With
    # levels from the deck, this is the word that set the level.
    level_word: str
    # Positions in Grid.entries of every word containing the character:
    # the character's own word first, then by level, then in deck order.
    words: tuple[int, ...]
    lapses: int  # most lapses among those words
    lapsed_word: str  # the word with that many lapses ("" if none)
    studied_at: int | None  # earliest first answer among those words
    up_at: int | None = None  # when it rose to its current status (MATURE+)


class Grid(NamedTuple):
    """Everything the grid window shows. Built by collect()."""

    chars: list[tuple[str, list[Tile]]]  # [(level label, tiles), ...]
    words: list[tuple[str, list[Entry]]]  # [(level label, entries), ...]
    entries: list[Entry]  # every word, in deck order
    tiles: dict[str, Tile]  # character -> its tile


# How well a character is known. A character takes the *best* status among
# all the cards whose word contains it.
UNSEEN = 0  # never answered (new cards, or none)
LEARNING = 1  # in (re)learning steps, or answered but never graduated
YOUNG = 2  # in review, interval below mature_days
MATURE = 3  # in review, interval of mature_days or more
WELL_KNOWN = 4  # interval of well_known_days or more, and WELL_KNOWN_REVIEWS
#                 reviews in a row answered correctly
MASTERED = 5  # interval of mastered_days or more, and MASTERED_REVIEWS
#               reviews in a row answered correctly

# Successful reviews in a row (since the last time you forgot the card)
# needed for WELL_KNOWN and MASTERED. A long interval alone isn't enough:
# one review done very late can give a card a 100+ day interval after only
# 2 or 3 answers.
WELL_KNOWN_REVIEWS = 2
MASTERED_REVIEWS = 3

# "Studied this week" means first answered in the last 7 days.
WEEK_MS = 7 * 24 * 60 * 60 * 1000

# Anki's card "type" column: 0 new, 1 learning, 2 review, 3 relearning.
CARD_NEW, CARD_LEARN, CARD_REVIEW, CARD_RELEARN = 0, 1, 2, 3
# Anki's card "queue" column for suspended cards.
QUEUE_SUSPENDED = -1

# Anki's review log "type" column. LOG_MANUAL is "Set due date", "Forget"
# and similar: the interval changed without you answering the card.
# LOG_FILTERED is an answer in a filtered deck that doesn't reschedule.
LOG_LEARN, LOG_REVIEW, LOG_RELEARN, LOG_FILTERED, LOG_MANUAL, LOG_RESCHEDULED = range(6)


class History(NamedTuple):
    """What a card's review log says about how well you know it."""

    answered: bool  # answered at least once (learning, review or relearning)
    interval: int | None  # interval set by the last answer (or FSRS
    #                       rescheduling); < 0 means seconds, i.e. still in
    #                       learning steps; None if there's none
    streak: int  # reviews in a row answered correctly (Hard, Good or Easy)


def read_history(rows) -> History:
    """Summarise one card's review log rows (type, ease, ivl, id), oldest first.

    Manual changes ("Set due date") are skipped, so pushing a card 180 days
    ahead doesn't make it mature. "Forget" (a manual change to interval 0)
    starts the card over.
    """
    answered, interval, streak = False, None, 0
    for log_type, ease, ivl, *_ in rows:
        if log_type == LOG_MANUAL:
            if ivl == 0:
                answered, interval, streak = False, None, 0
            continue
        if log_type in (LOG_LEARN, LOG_REVIEW, LOG_RELEARN):
            answered = True
        if log_type in (LOG_LEARN, LOG_REVIEW, LOG_RELEARN, LOG_RESCHEDULED):
            interval = ivl
        if log_type == LOG_REVIEW:
            streak = streak + 1 if ease > 1 else 0
    return History(answered, interval, streak)


def card_status(
    card_type: int,
    interval: int,
    history: History | None,
    mature_days: int,
    mastered_days: int,
    well_known_days: int | None = None,
) -> int:
    """How well one card is known.

    The interval decides young / mature / well-known / mastered, as in Anki's own stats,
    but it's taken from your answers (the review log), not only from the
    card: a card moved ahead with "Set due date" keeps the interval your
    last answer gave it. `history` None means the card has no review log at
    all (e.g. it was deleted); then the card's interval and nothing else is
    used, and it can't become WELL_KNOWN or MASTERED.

    `well_known_days` None means halfway between mature and mastered.
    """
    if card_type == CARD_NEW:
        return UNSEEN
    if card_type in (CARD_LEARN, CARD_RELEARN):
        return LEARNING
    streak = 0
    if history is not None:
        if not history.answered:
            return UNSEEN  # put into review by hand, never answered
        if history.interval is None or history.interval <= 0:
            return LEARNING  # answered in learning, then moved by hand
        interval = min(interval, history.interval)
        streak = history.streak
    return review_status(interval, streak, mature_days, mastered_days, well_known_days)


def review_status(interval: int, streak: int, mature_days: int, mastered_days: int,
                  well_known_days: int | None = None) -> int:
    """YOUNG … MASTERED for a card in review (see card_status)."""
    mastered_days = max(mastered_days, mature_days)
    if well_known_days is None:
        well_known_days = (mature_days + mastered_days) // 2
    well_known_days = min(max(well_known_days, mature_days), mastered_days)
    if interval >= mastered_days and streak >= MASTERED_REVIEWS:
        return MASTERED
    if interval >= well_known_days and streak >= WELL_KNOWN_REVIEWS:
        return WELL_KNOWN
    return MATURE if interval >= mature_days else YOUNG


def rise_times(rows, mature_days: int, mastered_days: int, well_known_days: int | None = None):
    """Replay one card's review log (rows as for read_history) and return
    ({MATURE: ms, WELL_KNOWN: ms, MASTERED: ms}, first_mature_ms): when the
    card last rose to each status it still has (a status it dropped below
    since isn't listed), and when it first became mature at all (None if
    never). The times are the review log ids, which are timestamps in ms."""
    answered, interval, streak = False, None, 0
    since = {}
    first_mature = None
    for log_type, ease, ivl, log_id in rows:
        if log_type == LOG_MANUAL:
            if ivl == 0:
                answered, interval, streak = False, None, 0
                since = {}
            continue
        if log_type in (LOG_LEARN, LOG_REVIEW, LOG_RELEARN):
            answered = True
        if log_type in (LOG_LEARN, LOG_REVIEW, LOG_RELEARN, LOG_RESCHEDULED):
            interval = ivl
        if log_type == LOG_REVIEW:
            streak = streak + 1 if ease > 1 else 0
        if not answered or interval is None or interval <= 0:
            level = LEARNING
        else:
            level = review_status(interval, streak, mature_days, mastered_days, well_known_days)
        for status in (MATURE, WELL_KNOWN, MASTERED):
            if level >= status:
                since.setdefault(status, log_id)
            else:
                since.pop(status, None)
        if level >= MATURE and first_mature is None:
            first_mature = log_id
    return since, first_mature


# The official HSK 3.1 (2025 syllabus) character lists, one file per level.
LEVEL_FILES = [
    ("level1.txt", 1, "HSK 1"),
    ("level2.txt", 2, "HSK 2"),
    ("level3.txt", 3, "HSK 3"),
    ("level4.txt", 4, "HSK 4"),
    ("level5.txt", 5, "HSK 5"),
    ("level6.txt", 6, "HSK 6"),
    ("level7-9.txt", 7, "HSK 7–9"),
]


# The official HSK 3.1 word lists. Only levels 1–5 so far; words of higher
# levels keep the level from the note's level field.
# TODO: add words_level6.txt and words_level7-9.txt (same source) if needed.
WORD_LEVEL_FILES = [
    ("words_level1.txt", 1, "HSK 1"),
    ("words_level2.txt", 2, "HSK 2"),
    ("words_level3.txt", 3, "HSK 3"),
    ("words_level4.txt", 4, "HSK 4"),
    ("words_level5.txt", 5, "HSK 5"),
]

# Some decks were converted from traditional characters by a tool that
# picked the wrong character (模煳 for 模糊, 着名 for 著名). Used only to
# look a word up in the official lists; the note itself isn't changed.
CONVERSION_FIXES = str.maketrans({"煳": "糊", "勐": "猛", "熘": "溜", "嵴": "脊", "噼": "劈"})
WORD_FIXES = {"着名": "著名", "着作": "著作", "名着": "名著", "显着": "显著", "专着": "专著"}


def expand_optional(word: str) -> list[str]:
    """The list writes optional parts in brackets: 没（有） means both 没
    and 没有, 有（一）点儿 means 有点儿 and 有一点儿."""
    match = re.search(r"[（(](.*?)[）)]", word)
    if not match:
        return [word]
    before, after = word[: match.start()], word[match.end():]
    return expand_optional(before + after) + expand_optional(before + match.group(1) + after)


def load_word_lists(folder: str) -> dict[str, tuple[int, str, str]]:
    """Read the official word lists into {word: (level number, label, line)},
    in list order. `line` is the word as listed (没（有） for both 没 and
    没有). A word listed at two levels (得 dé and de) keeps the lower."""
    levels = {}
    for filename, level, label in WORD_LEVEL_FILES:
        with open(os.path.join(folder, filename), encoding="utf-8") as file:
            for line in file:
                line = line.strip()
                for word in expand_optional(line):
                    if word:
                        levels.setdefault(word, (level, label, line))
    return levels


def official_word(text: str, official_words: dict) -> str | None:
    """`text` as spelled in the official lists, or None if it isn't there."""
    for candidate in (text, WORD_FIXES.get(text, text), text.translate(CONVERSION_FIXES)):
        if candidate in official_words:
            return candidate
    return None


TONE_MARKS = {
    ch: (base, tone)
    for base, marks in {"a": "āáǎà", "e": "ēéěè", "i": "īíǐì", "o": "ōóǒò", "u": "ūúǔù", "v": "ǖǘǚǜ"}.items()
    for tone, ch in enumerate(marks, 1)
}


def pinyin_key(pinyin: str, numbered: bool) -> tuple[str, tuple[int, ...]]:
    """("kuzi", (4,)) for "kù zi" or "ku4 zi5": the letters without tones
    (ü as v) and the tones 1-4 in order (neutral tones left out)."""
    letters, tones = [], []
    text = pinyin.lower().replace("u:", "v").replace("ü", "v")
    for ch in text:
        if numbered and ch in "1234":
            tones.append(int(ch))
        elif ch in TONE_MARKS:
            base, tone = TONE_MARKS[ch]
            letters.append(base)
            tones.append(tone)
        elif "a" <= ch <= "z":
            letters.append(ch)
    return "".join(letters), tuple(tones)


def pick_classifiers(readings: list, pinyin: str) -> tuple[tuple[str, ...], str]:
    """The measure words for a word read as `pinyin` (tone marks), from its
    classifiers.json readings [[cedict pinyin, [classifiers], sense], ...],
    and the sense they're for ("" if they're for the whole word).

    Only readings that match the card's pinyin count (行 háng, not xíng);
    with no pinyin, all of them. If the tones don't match any reading (the
    card may write tone changes, yí ge), the letters alone decide."""
    if not readings:
        return (), ""
    chosen = readings
    if pinyin.strip():
        letters, tones = pinyin_key(pinyin, numbered=False)
        keys = [pinyin_key(r[0], numbered=True) for r in readings]
        chosen = [r for r, k in zip(readings, keys) if k == (letters, tones)]
        if not chosen:
            chosen = [r for r, k in zip(readings, keys) if k[0] == letters]
    classifiers = []
    for _, chars, _ in chosen:
        classifiers.extend(c for c in chars if c not in classifiers)
    senses = [r[2] for r in chosen]
    sense = senses[0] if len(chosen) == 1 or len(set(senses)) == 1 else ""
    return tuple(classifiers), sense


def load_level_lists(folder: str) -> dict[str, tuple[int, str]]:
    """Read the level files into {char: (level number, label)}.

    The files are sorted by Unicode code point, not by frequency, so we only
    take the level from them; the grid order comes from the deck.
    """
    levels = {}
    for filename, level, label in LEVEL_FILES:
        with open(os.path.join(folder, filename), encoding="utf-8") as file:
            for char in HANZI.findall(file.read()):
                levels.setdefault(char, (level, label))
    return levels


def deck_filter(col, decks: list[str]) -> str:
    """SQL condition that keeps only cards in `decks` and their subdecks.

    Returns "" (no filter) when `decks` is empty. A card that's temporarily
    in a filtered deck (for example a custom study session) keeps its home
    deck in the `odid` column, so we check both columns.
    """
    if not decks:
        return ""
    deck_ids = set()
    for name in decks:
        deck_id = col.decks.id_for_name(name)
        if deck_id is None:
            raise ValueError(f'There is no deck called "{name}". Check the Hanzi Grid settings.')
        deck_ids.update(col.decks.deck_and_child_ids(deck_id))
    ids = ",".join(str(d) for d in deck_ids)
    return f"where (did in ({ids}) or odid in ({ids}))"


def collect(
    col,
    hanzi_fields: list[str],
    level_field: str,
    mature_days: int,
    decks: list[str] | None = None,
    mastered_days: int = 90,
    official_levels: dict[str, tuple[int, str]] | None = None,
    pinyin_field: str = "",
    meaning_fields: list[str] | None = None,
    classifiers: dict[str, list] | None = None,
    well_known_days: int | None = None,
    official_words: dict[str, tuple[int, str, str]] | None = None,
) -> Grid:
    """Read the collection and build the Grid (see the Grid class).

    Where character levels come from:
      - official_levels given (from load_level_lists): each character's
        level comes from the official list. Characters on the list that
        aren't in the deck are shown too (never studied).
      - official_levels None: a character's level is the lowest level of
        any word in the deck that contains it.
    Where word levels come from:
      - official_words given (from load_word_lists): a word on the
        official lists gets its level from them. Official words the deck
        doesn't have are added as never studied, with card_id 0 (no card).
        Other words keep the level from the note's level field.
      - official_words None: every word's level comes from the level field.

    Both views list HSK levels in order, then "Other": characters with no
    level that you have studied, and words with no level.

    `classifiers` maps words to their readings and measure words
    (data/classifiers); each Entry gets the ones for its word as read on
    its card (see pick_classifiers).
    """
    classifiers = classifiers or {}

    # 1. Read the cards (only those in `decks`) and keep each note's best
    #    status. A note can have several cards (e.g. recognition + writing).
    #    Also remember one card per note to preview: its first card type
    #    (lowest `ord`), which is usually the "recognition" card.
    #    Suspended cards are skipped: you've chosen not to study them (for
    #    example a card with a mistake), so they don't colour a character.
    #    Review cards also need their review log (see card_status).
    card_filter = deck_filter(col, decks or [])
    card_filter += f" {'and' if card_filter else 'where'} queue != {QUEUE_SUSPENDED}"
    logs = {}  # card id -> [(type, ease, ivl), ...], oldest first
    query = (
        "select cid, type, ease, ivl, id from revlog where cid in "
        f"(select id from cards {card_filter} and type = {CARD_REVIEW}) "
        "order by cid, id"
    )
    for card_id, log_type, ease, ivl, log_id in col.db.execute(query):
        logs.setdefault(card_id, []).append((log_type, ease, ivl, log_id))

    # When each card was first answered (revlog ids are timestamps in ms).
    # Manual changes don't count, so a card moved with "Set due date"
    # isn't "studied this week".
    query = (
        "select cid, min(id) from revlog where type in "
        f"({LOG_LEARN}, {LOG_REVIEW}, {LOG_RELEARN}) and cid in "
        f"(select id from cards {card_filter}) group by cid"
    )
    first_answer = dict(col.db.execute(query))  # card id -> ms

    note_status = {}  # note id -> best status among its cards
    note_card = {}  # note id -> (ord, card id) of the card to preview
    note_lapses = {}  # note id -> most lapses among its cards
    note_studied = {}  # note id -> earliest first answer (ms)
    card_rise = {}  # card id -> ({status: ms it rose to it}, first mature ms)
    query = f"select id, nid, ord, type, ivl, lapses from cards {card_filter}"
    for card_id, note_id, card_ord, card_type, interval, lapses in col.db.execute(query):
        history = read_history(logs[card_id]) if card_id in logs else None
        status = card_status(card_type, interval, history, mature_days, mastered_days, well_known_days)
        if card_id in logs:
            card_rise[card_id] = (status, *rise_times(logs[card_id], mature_days, mastered_days, well_known_days))
        note_status[note_id] = max(note_status.get(note_id, UNSEEN), status)
        note_card[note_id] = min(note_card.get(note_id, (card_ord, card_id)), (card_ord, card_id))
        note_lapses[note_id] = max(note_lapses.get(note_id, 0), lapses)
        if card_id in first_answer:
            when = first_answer[card_id]
            note_studied[note_id] = min(note_studied.get(note_id, when), when)

    # When each note rose to its status: the earliest among its cards that
    # have that status now (the note had it from then on). And when the
    # note first became mature.
    note_up = {}  # note id -> ms
    note_matured = {}  # note id -> ms
    for card_id, note_id in col.db.execute(f"select id, nid from cards {card_filter}"):
        if card_id not in card_rise:
            continue
        status, since, first_mature = card_rise[card_id]
        if status >= MATURE and status == note_status[note_id] and status in since:
            note_up[note_id] = min(note_up.get(note_id, since[status]), since[status])
        if first_mature is not None:
            note_matured[note_id] = min(note_matured.get(note_id, first_mature), first_mature)

    # 2. For each note type, find the position of the word field(s), the
    #    level field, the pinyin field and the meaning field(s). Notes store
    #    all their fields in one string, separated by the character \x1f,
    #    so we need positions, not names.
    def position(names, field):
        return names.index(field) if field in names else None

    positions = {}  # note type id -> (word, level, pinyin, meaning positions)
    for notetype in col.models.all():
        names = [field["name"] for field in notetype["flds"]]
        word_pos = [names.index(n) for n in hanzi_fields if n in names]
        if word_pos:
            positions[notetype["id"]] = (
                word_pos,
                position(names, level_field),
                position(names, pinyin_field),
                [names.index(n) for n in meaning_fields or [] if n in names],
            )

    # 3. Read the notes straight from the database (much faster than loading
    #    10,000 Note objects), skipping notes with no card in the deck. Each
    #    note becomes an Entry. For each character, keep its best status,
    #    the lowest HSK level of any word it appears in, and that word.
    entries: list[Entry] = []
    char_status = {}  # character -> best status
    char_level = {}  # character -> (level number, label like "HSK 3", Word)
    first_word = {}  # character -> first Word it appeared in (for "Other")
    own_word = {}  # character -> its own note's Word (学 for 学), if any
    char_words = {}  # character -> [(sort key, entry position), ...]
    listed_in_deck = set()  # official list lines the deck has (没（有）)
    rows = col.db.execute("select id, mid, flds from notes order by id")
    for position, (note_id, notetype_id, fields) in enumerate(rows):
        if note_id not in note_status or notetype_id not in positions:
            continue
        word_pos, level_pos, pinyin_pos, meaning_pos = positions[notetype_id]
        values = fields.split("\x1f")
        text = plain_text(values[word_pos[0]])
        pinyin = plain_text(values[pinyin_pos]) if pinyin_pos is not None else ""
        # The first meaning field that isn't empty (the deck's short
        # meaning, else its full definitions).
        meanings = (meaning_text(values[pos]) for pos in meaning_pos)
        word = Word(text, pinyin, next((m for m in meanings if m), ""))

        # The note's level, e.g. "HSK 7+" -> 7. None if there's no number.
        level, label = None, ""
        if level_pos is not None:
            label = strip_html(values[level_pos]).strip()
            number = re.search(r"\d+", label)
            if number:
                level = int(number.group())
        if official_words is not None:
            listed = official_word(text, official_words)
            if listed is not None:
                level, label, line = official_words[listed]
                listed_in_deck.add(line)

        index = len(entries)
        word_classifiers, classifier_sense = pick_classifiers(classifiers.get(text, []), pinyin)
        entries.append(
            Entry(
                word,
                note_status[note_id],
                level,
                label,
                note_card[note_id][1],
                note_lapses[note_id],
                note_studied.get(note_id),
                word_classifiers,
                note_up.get(note_id),
                note_matured.get(note_id),
                classifier_sense,
            )
        )

        chars = set()
        for pos in word_pos:
            chars.update(HANZI.findall(strip_html(values[pos])))
        for char in chars:
            char_status[char] = max(char_status.get(char, UNSEEN), note_status[note_id])
            first_word.setdefault(char, word)  # dicts keep insertion order
            if text == char:
                own_word.setdefault(char, word)
            if level is not None:
                if char not in char_level or level < char_level[char][0]:
                    char_level[char] = (level, label, word)
            sort_key = (text != char, level if level is not None else 99, position)
            char_words.setdefault(char, []).append((sort_key, index))

    # 4. Choose the level of each character: from the official list, or
    #    from the deck's words (step 3).
    if official_levels is not None:
        levels = official_levels
    else:
        levels = {char: (level, label) for char, (level, label, _) in char_level.items()}

    # 5. Put characters into groups, in the order they first appear in the
    #    deck (the xiehanzi deck is sorted by frequency), then any official
    #    characters the deck doesn't have. Characters with no level only go
    #    into "Other" if you have actually studied them.
    in_order = list(first_word) + [c for c in levels if c not in first_word]
    groups = {}  # level number -> (label, [tiles])
    other = []
    tiles = {}
    for char in in_order:
        status = char_status.get(char, UNSEEN)
        lowest = char_level[char][2] if char in char_level else first_word.get(char)
        words = tuple(i for _, i in sorted(char_words.get(char, [])))
        lapses, lapsed_word, studied_at, up_at = 0, "", None, None
        for i in words:
            entry = entries[i]
            if entry.status == status and entry.up_at is not None:
                up_at = min(up_at or entry.up_at, entry.up_at)
            if entry.lapses > lapses:
                lapses, lapsed_word = entry.lapses, entry.word.text
            if entry.studied_at is not None:
                studied_at = min(studied_at or entry.studied_at, entry.studied_at)
        tile = Tile(
            char,
            status,
            own_word.get(char) or lowest,
            lowest.text if lowest else "",
            words,
            lapses,
            lapsed_word,
            studied_at,
            up_at if status >= MATURE else None,
        )
        tiles[char] = tile
        if char in levels:
            level, label = levels[char]
            groups.setdefault(level, (label, []))[1].append(tile)
        elif status > UNSEEN:
            other.append(tile)
    char_groups = [groups[level] for level in sorted(groups)]
    if other:
        char_groups.append(("Other", other))

    # 6. Official words the deck doesn't have, so each level shows the
    #    full official count. They have no card, so they can't be studied
    #    here; they show which words the deck is missing.
    for text, (level, label, line) in (official_words or {}).items():
        if line not in listed_in_deck:
            listed_in_deck.add(line)  # once per line: 没, not 没 and 没有
            word_classifiers, classifier_sense = pick_classifiers(classifiers.get(text, []), "")
            entries.append(Entry(
                Word(text, "", ""), UNSEEN, level, label, 0, 0, None, word_classifiers,
                classifier_sense=classifier_sense,
            ))

    # 7. Words by level, in deck order.
    return Grid(char_groups, level_groups(entries), entries, tiles)


GENERAL_CLASSIFIER = "个"


def level_groups(entries: list[Entry]) -> list[tuple[str, list[Entry]]]:
    """Group entries by their level field, in level order, "Other" last."""
    groups = {}
    other = []
    for entry in entries:
        if entry.level is not None:
            groups.setdefault(entry.level, (entry.label, []))[1].append(entry)
        else:
            other.append(entry)
    result = [groups[level] for level in sorted(groups)]
    if other:
        result.append(("Other", other))
    return result


def by_classifier(entries: list[Entry]) -> list[tuple[str, list[tuple[str, list[Entry]]]]]:
    """[(classifier, [(level label, entries), ...]), ...]: the words that
    take each measure word, by level. Measure words with the most words
    come first; 个, the general one, goes last."""
    words = {}  # classifier -> [entries]
    for entry in entries:
        for classifier in entry.classifiers:
            words.setdefault(classifier, []).append(entry)
    order = sorted(words, key=lambda c: (c == GENERAL_CLASSIFIER, -len(words[c]), c))
    return [(c, level_groups(words[c])) for c in order]


def by_level_classifier(entries: list[Entry]) -> list[tuple[str, list[tuple[str, list[Entry]]]]]:
    """[(level label, [(classifier, entries), ...]), ...]: for each level,
    its measure words and the words of that level that take them."""
    result = []
    for label, items in level_groups([e for e in entries if e.classifiers]):
        words = {}
        for entry in items:
            for classifier in entry.classifiers:
                words.setdefault(classifier, []).append(entry)
        order = sorted(words, key=lambda c: (c == GENERAL_CLASSIFIER, -len(words[c]), c))
        result.append((label, [(c, words[c]) for c in order]))
    return result
