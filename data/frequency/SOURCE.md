# Word frequencies

`frequency.json` gives, for each word on the HSK 3.1 lists, how often it
occurs in running Chinese text (occurrences per million words). Hanzi
Grid adds up the words you know to estimate how much of everyday text
they cover ("Everyday text you know").

The numbers come from **wordfreq** by Robyn Speer
(https://github.com/rspeer/wordfreq , version 3.1.1), whose word lists
are licensed under CC BY-SA 4.0
(https://creativecommons.org/licenses/by-sa/4.0/); this file keeps that
licence. Only the frequencies of the HSK words were taken, rounded to two
decimals. `tools/make_frequency.py` in the source repository rebuilds it.
