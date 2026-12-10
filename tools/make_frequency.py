"""Build data/frequency/frequency.json: how common each HSK 3.1 word is.

Usage: python3 tools/make_frequency.py <folder with HSK 3.1 word lists>
Needs the `wordfreq` package (pip install wordfreq), whose word lists are
licensed CC BY-SA 4.0 (https://github.com/rspeer/wordfreq).

The file maps each word on the HSK 3.1 lists to its share of running
Chinese text, in occurrences per million words (的 is about 61,660). Hanzi
Grid adds up the words you know to estimate how much of everyday text
they cover.
"""

import glob
import json
import os
import re
import sys

from wordfreq import get_frequency_dict

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main(folder):
    freq = get_frequency_dict("zh", wordlist="best")
    words = set()
    for path in glob.glob(os.path.join(folder, "*words_level*.txt")):
        with open(path, encoding="utf-8") as file:
            for line in file:
                word = line.strip()
                words.add(re.sub(r"[（(].*?[）)]", "", word))
                words.add(re.sub(r"[（）()]", "", word))
    per_million = {w: round(freq[w] * 1e6, 2) for w in sorted(words) if w and freq.get(w, 0) * 1e6 >= 0.01}
    data = {
        "_about": "Occurrences per million words of running Chinese text, from wordfreq "
        "(Robyn Speer, CC BY-SA 4.0), for the words of the HSK 3.1 lists. See SOURCE.md.",
        "per_million": per_million,
    }
    out = os.path.join(HERE, "data", "frequency", "frequency.json")
    with open(out, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, separators=(",", ":"))
    total = sum(per_million.values()) / 1e4
    print(f"{len(per_million)} words, together {total:.1f}% of text, {os.path.getsize(out) // 1024} KB -> {out}")


if __name__ == "__main__":
    main(sys.argv[1])
