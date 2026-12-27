---
license: cc0-1.0
language:
- wuu
pretty_name: Shanghainese Word Frequency (v1.0)
size_categories:
- 1K<n<10K
configs:
- config_name: default
  data_files: output/shanghainese_word_frequency.tsv
  sep: "\t"
tags:
- shanghainese
- wu-chinese
- word-frequency
- frequency-list
- low-resource-languages
- linguistics
---

# Shanghainese Word Frequency (v1.0)

**This is a mirror. The canonical, citable version is on figshare:**
**https://doi.org/10.6084/m9.figshare.34001649**
(An identical copy is archived on Zenodo: https://doi.org/10.5281/zenodo.22970064.)
Please cite the figshare DOI, not this page.

A spoken-weighted frequency list for Shanghainese (Shanghai Wu), with an uncertainty estimate on every rank.

## What's in it

- 2,524 ranked words
- For each word: frequency per million (weighted 75% conversational speech, 25% written Wu), range across speakers and articles, and a bootstrap 95% interval on its rank
- Wu Association romanisation, part of speech and an English gloss for each entry
- Per-source counts, the lexicon, the code used to build the list, and documentation

The main list is `output/shanghainese_word_frequency.tsv`. The full original documentation is in `DATASHEET.md`, `VALIDATION.md` and `ORIGINAL_README.md`.

## Sources

- **Spoken:** MagicData ASR-CShhiDiaCSC, a Shanghai dialect conversational speech corpus (20 speakers, 67,511 Han characters of conversation)
- **Written:** the Wu Chinese Wikipedia dump of 2026-09-01, filtered to colloquial Shanghai-type Wu
- Pott (1907) and Edkins (1868) are used only as a historical cross-check

Only derived counts are shared, not the source texts.

## Licence

The list itself is released under **CC0 1.0**. The source corpora keep their own licences: MagicData is CC BY-NC-ND 4.0 and Wikipedia is CC BY-SA 4.0.

## Limitations

The corpora are small, so ranks are only reliable to roughly rank 236, and even there they can vary by about ±50%. The list has not yet been reviewed by a native speaker. Corrections are very welcome.

## Citation

Verbavia (2026). *Shanghainese Word Frequency (v1.0): a spoken-weighted frequency list with rank uncertainty*. figshare. https://doi.org/10.6084/m9.figshare.34001649

## About

Made by [Verbavia](https://verbavia.com), a small independent language-learning project from New Zealand. Free Shanghainese course and guides: https://verbavia.com/shanghainese/ and https://verbavia.com/learn/shanghainese/
