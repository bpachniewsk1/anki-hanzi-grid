# Simplified → traditional table

`traditional.json` turns the simplified characters of your decks into
traditional characters, Taiwan standard, for the 简 繁 switch. It is the
same conversion as OpenCC's `s2tw` configuration (characters only; words
aren't swapped for Taiwanese ones), cut down to what Hanzi Grid needs.
`tools/make_traditional.py` in the source repository explains the format
and rebuilds the file.

Made from these dictionaries of OpenCC (Open Chinese Convert),
https://github.com/BYVoid/OpenCC/tree/master/data/dictionary :
`STCharacters.txt`, `STPhrases.txt`, `TWVariants.txt` and
`TSCharacters.txt`.

OpenCC is by Carbo Kuo (BYVoid) and the OpenCC contributors. Licensed under the
Apache License, Version 2.0; a copy is in `LICENSE-OpenCC.txt`. Changes:
entries selected and merged into one JSON file as described above.
