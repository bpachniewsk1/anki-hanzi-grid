"""Build data/classifiers/classifiers.json from CC-CEDICT.

Usage: python3 tools/make_classifiers.py <cedict_ts.u8> <folder with HSK 3.1 word lists>

cedict_ts.u8 is CC-CEDICT (CC BY-SA 4.0), from
https://www.mdbg.net/chinese/dictionary?page=cc-cedict . The word list
folder holds HSK3.1_words_level1.txt … HSK3.1_words_level7-9.txt from
https://github.com/becky82/mteh/tree/main/sources/HSK3.1 (CC BY-SA 4.0);
only words on those lists (and the measure words themselves) are kept.

CC-CEDICT puts "CL:條|条[tiao2]" after the senses it belongs to, so for
带 [dai4] "band/belt/ribbon/CL:條|条[tiao2]/to wear/to carry" the 条 is for
the noun "band, belt", not for "to carry". Each reading of a word is kept
apart, with its pinyin, so Hanzi Grid can pick the reading that matches
your card (行 háng "row" takes 条-like measure words, 行 xíng doesn't):

  words: {word: [[pinyin, [classifiers], sense], ...]}
      pinyin  CC-CEDICT's numbered pinyin, e.g. "dai4"
      sense   the senses the classifiers belong to, when the entry also has
              other senses after them (e.g. "band, belt, girdle"), else ""
  meta: {classifier: [pinyin with tone marks, gloss]}
"""

import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINE = re.compile(r"^(\S+) (\S+) \[([^\]]+)\] /(.*)/$")
CL = re.compile(r"([^\s,|\[]+)(?:\|([^\s,\[]+))?\[([^\]]+)\]")
MARKS = {"a": "āáǎà", "e": "ēéěè", "i": "īíǐì", "o": "ōóǒò", "u": "ūúǔù", "ü": "ǖǘǚǜ"}


def tone_marks(syllable: str) -> str:
    """'tiao2' -> 'tiáo', 'nü3' / 'nu:3' -> 'nǚ'."""
    match = re.fullmatch(r"([a-zü:]+)([1-5])", syllable.lower())
    if not match:
        return syllable
    letters, tone = match.group(1).replace("u:", "ü"), int(match.group(2))
    if tone == 5:
        return letters
    for vowel in ("a", "e"):
        if vowel in letters:
            return letters.replace(vowel, MARKS[vowel][tone - 1], 1)
    if "ou" in letters:
        return letters.replace("o", MARKS["o"][tone - 1], 1)
    for i in range(len(letters) - 1, -1, -1):
        if letters[i] in MARKS:
            return letters[:i] + MARKS[letters[i]][tone - 1] + letters[i + 1:]
    return letters


def main(cedict_path, words_folder):
    keep = set()
    for path in glob.glob(os.path.join(words_folder, "*words_level*.txt")):
        with open(path, encoding="utf-8") as file:
            for line in file:
                word = line.strip()
                keep.add(re.sub(r"[（(].*?[）)]", "", word))  # 没（有） -> 没
                keep.add(re.sub(r"[（）()]", "", word))  # and 没有
    words = {}
    used = set()
    entries = {}  # (char, pinyin) -> its senses, for single characters
    cited = {}  # classifier char -> {pinyin: times cited in CL: notes}
    with open(cedict_path, encoding="utf-8") as file:
        for line in file:
            match = LINE.match(line.strip())
            if not match:
                continue
            _, simp, pinyin, senses = match.groups()
            parts = senses.split("/")
            if len(simp) == 1 and pinyin[:1].islower():
                # All entries with this reading (雙 and 双 are both 双 shuang1);
                # capitalised readings (Bao1) are surnames and names.
                entries.setdefault((simp, pinyin), []).extend(
                    p for p in parts if p and not p.startswith(("variant of", "old variant of", "used in", "CL:"))
                )
            if simp not in keep:
                continue
            # Two styles: "/band/belt/CL:條|条[tiao2]/to carry/" (the CL is
            # for the senses before it) and "/trousers; pants (CL:條|条[tiao2])/"
            # (the CL is for that one sense).
            senses = [p for p in parts if p and not p.startswith("CL:")]
            before = []
            for part in parts:
                inline = re.search(r"\s*\(CL:([^)]*)\)", part)
                if part.startswith("CL:"):
                    marked, cl_text = before, part[3:]
                elif inline:
                    marked, cl_text = [part[: inline.start()] + part[inline.end():]], inline.group(1)
                else:
                    before.append(part)
                    continue
                classifiers = []
                for trad, simp_cl, cl_pinyin in CL.findall(cl_text):
                    char = simp_cl or trad
                    counts = cited.setdefault(char, {})
                    counts[cl_pinyin.lower()] = counts.get(cl_pinyin.lower(), 0) + 1
                    if char not in classifiers:
                        classifiers.append(char)
                if classifiers:
                    # Name the senses only when the entry has others too.
                    clean = [re.sub(r"\s*\(CL:[^)]*\)", "", m).strip() for m in marked]
                    sense = "; ".join(clean[:3]) if len(clean) < len(senses) else ""
                    words.setdefault(simp, []).append([pinyin.lower(), classifiers, sense])
                    used.update(classifiers)
                before = []
    out = os.path.join(HERE, "data", "classifiers", "classifiers.json")
    # Each measure word's reading is the one the CL: notes cite (页[ye4],
    # not 页 xié "head"); its gloss is that reading's "classifier for …"
    # sense, else its first sense that isn't a verb.
    meta = {}
    for char in sorted(used):
        reading = max(cited[char], key=cited[char].get)
        senses = entries.get((char, reading), [])
        gloss = next((p for p in senses if p.startswith("classifier")), None) or next(
            (p for p in senses if "classifier" in p), None) or next(
            (p for p in senses if not p.startswith(("to ", "(bound form)", "surname"))), "") or next(iter(senses), "")
        meta[char] = [tone_marks(reading), re.sub(r"\s*\(CL:[^)]*\)", "", gloss)]
    data = {
        "_about": "Classifiers (measure words) from CC-CEDICT, see SOURCE.md. words: word -> "
        "[[CC-CEDICT pinyin, [classifiers], sense they belong to or ''], ...]. "
        "meta: classifier -> [pinyin, gloss].",
        "words": dict(sorted(words.items())),
        "meta": meta,
    }
    with open(out, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=0, sort_keys=False)
    print(f"{len(words)} words, {len(meta)} classifiers ({len(used - set(meta))} without a gloss) -> {out}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
