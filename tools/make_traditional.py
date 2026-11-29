"""Build data/traditional/traditional.json from OpenCC's dictionaries.

Usage: python3 tools/make_traditional.py <folder with OpenCC .txt files>

The folder needs STCharacters.txt, STPhrases.txt, TWVariants.txt and
TSCharacters.txt from https://github.com/BYVoid/OpenCC/tree/master/data/dictionary
(Apache 2.0). The result is the same conversion as OpenCC's "s2tw"
(simplified to traditional, Taiwan standard characters; words aren't
replaced with Taiwanese ones), cut down to what Hanzi Grid needs:

  c  simplified character -> traditional (OpenCC's first choice)
  a  simplified character -> every traditional choice, when there are
     several (发 -> 發 髮), for the hover box
  p  word -> traditional, only for words that the characters alone get
     wrong (头发 -> 頭髮, not 頭發), and only words made of HSK characters
  n  the longest word in p
  t  traditional character -> simplified, one character each, so a
     traditional text can be looked up in your (simplified) decks
"""

import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(folder, name):
    table = {}
    with open(os.path.join(folder, name + ".txt"), encoding="utf-8") as file:
        for line in file:
            if line.startswith("#") or not line.strip():
                continue
            key, values = line.rstrip("\n").split("\t")
            table[key] = values.split(" ")
    return table


def main(folder):
    st_chars = load(folder, "STCharacters")
    st_phrases = load(folder, "STPhrases")
    variants = {k: v[0] for k, v in load(folder, "TWVariants").items() if len(k) == 1}
    ts_chars = load(folder, "TSCharacters")

    def taiwan(text):
        return "".join(variants.get(ch, ch) for ch in text)

    def bmp(text):
        return all(ord(ch) < 0x10000 for ch in text)

    chars = {}
    alternatives = {}
    for key, values in st_chars.items():
        if len(key) != 1 or not bmp(key):
            continue
        choices = list(dict.fromkeys(taiwan(v) for v in values if len(v) == 1 and bmp(v)))
        if not choices:
            continue
        if choices[0] != key:
            chars[key] = choices[0]
        if len(choices) > 1:
            alternatives[key] = " ".join(choices)

    # Characters that are the same in OpenCC's traditional, but written
    # differently in Taiwan (着 -> 著).
    for key, value in variants.items():
        if key not in st_chars and key != value:
            chars.setdefault(key, value)

    def by_char(text):
        return "".join(chars.get(ch, ch) for ch in text)

    hsk = set()
    for path in glob.glob(os.path.join(HERE, "data", "hsk3.1", "level*.txt")):
        with open(path, encoding="utf-8") as file:
            hsk.update(re.findall(r"[一-鿿]", file.read()))
    phrases = {}
    for key, values in st_phrases.items():
        value = taiwan(values[0])
        if len(value) == len(key) and set(key) <= hsk and value != by_char(key):
            phrases[key] = value

    # Back to simplified: OpenCC's TSCharacters, plus the reverse of every
    # character we can produce (so 為 and 裡 map back too).
    to_simp = {}
    for key, values in ts_chars.items():
        if len(key) == 1 and len(values[0]) == 1 and bmp(key + values[0]) and key != values[0]:
            to_simp[key] = values[0]
    for simp, trad in list(chars.items()) + [(k, c) for k, v in alternatives.items() for c in v.split()]:
        if trad != simp:
            to_simp.setdefault(trad, simp)

    data = {
        "c": chars,
        "a": alternatives,
        "p": phrases,
        "n": max(map(len, phrases), default=1),
        "t": to_simp,
    }
    out = os.path.join(HERE, "data", "traditional", "traditional.json")
    with open(out, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    print(f"{len(chars)} characters, {len(alternatives)} with choices, {len(phrases)} words, "
          f"{len(to_simp)} back; {os.path.getsize(out) // 1024} KB -> {out}")


if __name__ == "__main__":
    main(sys.argv[1])
