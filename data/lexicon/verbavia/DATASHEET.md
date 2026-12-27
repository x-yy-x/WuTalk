# Datasheet: Shanghainese Word Frequency, v1

After Gebru et al., *Datasheets for Datasets* (2021).

## Motivation

**Why was the dataset created?** No word frequency list of Shanghainese built from openly
available text existed. Lists in circulation rank single characters, mix in Mandarin or other Wu
varieties, or come from sources that cannot be checked. This one is built from pinned, open sources
by published code, and states its uncertainty word by word.

**Who created it?** Verbavia, which publishes a Shanghainese course. The course's word list is
ordered by this dataset after a starter block — a stake in the result that users should know about.

**Funding.** None beyond Verbavia's own.

## Composition

**What are the instances?** 2,524 Shanghainese words with counts. Each row: rank, word (simplified
Han characters), Wu Association romanisation, part of speech, English gloss, flags, combined
frequency per million, 95% bootstrap rank interval, spoken range (of 20 speakers), written range
(of 2,405 articles). Per-source counts and Gries' DP are in separate files.

**How large is each source?**

| Source | Han characters | Tokens | Out-of-lexicon share | Groups |
|---|---|---|---|---|
| Spoken: MagicData Shanghai conversations | 67,511 | 52,412 | 6.0% | 20 speakers |
| Written: colloquial Wu Wikipedia | 640,624 | 459,388 | 29.5% | 2,405 articles |
| Historical check: Pott 1907 + Edkins 1868 | 40,974 | 34,513 | 19.3% | 137 sections |

(Tokens here count each run of unsegmentable characters once; the segmenter's raw counts are in
`output/segmentation_stats.json`.)

**Is it a sample?** Yes, and a small, unrepresentative one. The spoken corpus is ten recorded
conversations on assigned topics — finance and investment, food and cooking, tea, pets, travel,
family — by adult speakers recorded by a data company. Topic words (股票, 理财, 茶叶, 鸽子) are
far more frequent than in general speech; Gries' DP shows how concentrated each one is. The
written corpus is encyclopedic prose by Wikipedia volunteers writing in Wu.

**Missing information.** Speaker age, district and conversation pairing are not in the Hugging Face
copy; speakers are therefore resampled as independent units, which makes the rank intervals, if
anything, slightly too narrow. The spoken transcripts' orthography was not documented by MagicData
and had to be inferred.

**Errors and noise.** See `VALIDATION.md`: the two context rules err on roughly 2–5% of the
instances checked, the written sub-corpus still inflates a few single characters through names
(克, 东, 立), and no native speaker has reviewed the list.

**Confidential or offensive content.** None is released: the dataset contains counts, not text.

## Collection

The sources were downloaded on 25–26 September 2026 from the URLs in `pipeline/sources.json` and
verified by checksum. Nothing was collected from people by this project.

## Preprocessing

OpenCC traditional-to-simplified; a hand-written spelling map (`lexicon/variants.tsv`) from each
source's conventions to one orthography; two context rules for the MagicData spellings 伐 and 呃;
removal of the recording company's name, which is read at the start of 20 sessions; wikitext
stripping; a Wu-density filter for Wikipedia. Segmentation by lexicon and unigram EM, with
particles always split. The raw sources are not redistributed; `pipeline/` reproduces every step.

## Uses

**Intended.** Choosing and ordering vocabulary for teaching; describing which words carry
conversational Shanghainese; a baseline for better-resourced work.

**Not suitable for.** Claims about fine rank differences below about rank 236; claims about
Shanghainese as a whole population (twenty speakers, one data company, assigned topics).

## Distribution

Figshare (DOI to be assigned) and the Verbavia source repository, under CC0 1.0 (public
domain); the sources are acknowledged in `LICENSE.md`.

## Maintenance

Verbavia maintains it. A new version is released when a larger open Shanghainese speech corpus
becomes available — the single change that would most improve it — or when errors are reported.
Every version is rebuilt from pinned sources, so versions can be compared row by row.
