# Classifier data

`classifiers.json` lists, for about 1,000 HSK 3.1 words, the classifiers
(measure words) they take, plus the pinyin and a gloss for each
classifier. It was extracted from the "CL:" notes in **CC-CEDICT**, the
community-maintained Chinese–English dictionary (https://cc-cedict.org/ ,
download from https://www.mdbg.net/chinese/dictionary?page=cc-cedict ),
licensed under CC BY-SA 4.0
(https://creativecommons.org/licenses/by-sa/4.0/). This file keeps that
licence. Only the word → classifier pairs, their readings and senses, and
the classifiers' pinyin and one gloss each were taken; the dictionary
itself is not bundled.

Each word keeps its readings apart (行 háng / xíng), and the sense a
classifier belongs to when the word has others (带 "band; belt" takes 条;
带 "to carry" takes none). Hanzi Grid picks the reading that matches the
pinyin on your card. `tools/make_classifiers.py` in the source repository
rebuilds the file (CC-CEDICT of 2 December 2026, HSK 3.1 word lists from
"More than enough Hanzi").

CC-CEDICT marks classifiers mainly for concrete nouns. A word without an
entry here usually takes 个, or is abstract.
