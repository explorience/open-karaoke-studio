# JamendoLyrics benchmark

Measures how well the app times lyrics, against word start times people marked
by hand, on a public research dataset. The scores sit next to published
results on the same songs.

Run from `backend/` with the venv active. Nothing here touches the database or
the library; everything lands in `results/` (gitignored), the app's logs
included.

```bash
B=scripts/experiments/jamendo_benchmark
python $B/download.py           # once: audio, lyrics, word times (~400 MB)
python $B/separate.py           # once: the app's three_track engine, ~40 s a song
python $B/run.py --list
python $B/run.py --all          # resumable; --retry-failed, --force
python $B/score.py              # results/report.md, per_song.csv, summary.json
```

The GPU is shared with dev and prod Celery. Run when they're idle; a song that
hits a full GPU is saved as an error and `--retry-failed` runs it again.

## The dataset

[JamendoLyrics MultiLang](https://huggingface.co/datasets/jamendolyrics/jamendolyrics):
79 Creative Commons songs from Jamendo, 20 each in English, Spanish and German,
19 in French, with a start and end time on every word, marked by hand. Released
with Durand, Stoller & Ewert, *Contrastive Learning-Based Audio to Lyrics
Alignment for Multiple Languages*, ICASSP 2023
([arXiv:2306.07744](https://arxiv.org/abs/2306.07744)). Annotations are MIT
licensed; each song's audio and lyrics carry the CC licence in the
`LicenseType` column, so they stay in `results/`.

These are independent artists' tracks, not the studio recordings the app is
tuned on, and no lyrics site has synced lyrics for them. So this measures
timing given the right words, not finding the lyrics.

## What's measured

The paper's two metrics:

- **AAE**: average absolute error of word start times, in seconds.
- **PCO**: percentage of words starting within 0.3 s of the hand-marked start.

The paper doesn't say whether it averages per song or over all words, so
`score.py` reports both. It also reports the share within 1 s, the app's own
"on time" for a lit word (`lyrics_heard.ON_TIME_SECONDS`).

## Conditions

Each condition runs the app's own functions. The headline, `app`, is the
app's path for lyrics with no line times (a plain lyrics page), the "recording"
path in `jobs/lyrics_heard_tasks.build_copies`: transcribe the vocals, cut the
lyrics into chunks at the lines the transcript clearly heard
(`plan_retiming`), force-align each chunk (`align_line_chunks`), make an LRC
from the aligned lines, align that LRC and fill in any word it missed
(`with_every_word`). That is the published systems' task too: audio and
lyrics text in, a start for every word out.

The other conditions each change one input, to show what each part is worth:

| Condition | What changes |
|---|---|
| `app` | Nothing: separated lead + backing vocals, the app's transcriber (Whisper large-v3-turbo on a GPU, small for skipped singing) |
| `lead_only` | The lead stem alone, for transcription and alignment |
| `small_asr` | Whisper small finds the lines |
| `lead_only_small` | Both of the above |
| `no_separation` | The whole song in place of the vocals |
| `given_lines` | The hand-marked line starts as an LRC, aligned as the app aligns a synced LRC. It is given part of the answer, so it is an upper bound on word placement within known lines, not a comparable score |

`lead_only` and `small_asr` turn off two recent changes in today's code. They
are not a replay of the app as it was before those changes.

When the transcript matches too little of the lyrics (`MIN_MATCH_RATIO`), the
app doesn't time them from the recording at all. Such a song counts as "not
timed": left out of AAE and PCO, and 0% in "PCO, all songs".

## Results

Run 2026-12-09 on `develop` at f60d76d plus the working tree's uncommitted
lyrics changes, on an RTX 3080 Ti. All 79 songs, every condition, no errors.
Transcripts came from large-v3-turbo wherever the app chooses it. Full
tables, per language and song by song, are in `results/report.md` once
`score.py` has run.

| Condition | Timed | AAE per song | PCO per song | PCO, all songs | AAE pooled | PCO pooled | Median error | Within 1 s |
|---|---|---|---|---|---|---|---|---|
| `app` | 79/79 | 0.84 s | 80% | 80% | 0.73 s | 81% | 0.06 s | 89% |
| `lead_only` | 75/79 | 1.13 s | 76% | 72% | 1.22 s | 74% | 0.07 s | 82% |
| `small_asr` | 77/79 | 0.82 s | 81% | 79% | 0.67 s | 82% | 0.06 s | 89% |
| `lead_only_small` | 74/79 | 1.11 s | 75% | 71% | 1.26 s | 74% | 0.07 s | 82% |
| `no_separation` | 74/79 | 3.26 s | 59% | 55% | 2.50 s | 63% | 0.10 s | 73% |
| `given_lines` | 79/79 | 0.15 s | 91% | 91% | 0.13 s | 93% | 0.05 s | 98% |

Published results on the same 79 songs, Table 3 of the paper:

| System | AAE | PCO | English AAE |
|---|---|---|---|
| GYL: NUS AutoLyricsAlign, trained on English | 0.65 s | 73% | 0.22 s |
| Spotify M6, trained on English | 0.35 s | 89% | 0.15 s |
| Spotify M6, trained on all four languages | 0.29 s | 91% | 0.39 s |
| Spotify M6 language-conditioned (the paper's best) | 0.18 s | 94% | 0.21 s |

The app's English AAE is 1.16 s (PCO 84%).

### Paired differences (per-song PCO, 10,000-sample bootstrap)

| Comparison | Mean difference | 95% interval | Songs better / worse |
|---|---|---|---|
| `app` vs `lead_only` | +8.6 points | +4.7 to +13.0 | 41 / 24 |
| `app` vs `small_asr` | +1.8 points | −0.9 to +5.4 | 21 / 20 |
| `app` vs `no_separation` | +25.4 points | +21.0 to +30.2 | 76 / 3 |

### Where the app does well

- **Most words land.** The median word is 0.06 s off; 80% of words start
  within 0.3 s and 89% within a second. The median song's AAE is 0.29 s, and
  24 songs have 90% or more of their words within 0.3 s.
- **Ahead of the established English-trained tool on PCO.** 80% against
  NUS AutoLyricsAlign's 73% on all 79 songs, using general-purpose models and
  no training. AutoLyricsAlign was trained on English only and its English
  AAE is far better than the app's; the paper gives PCO for all songs only, so
  the lead most likely comes from the Spanish, German and French songs.
- **Hearing the backing vocals pays.** Transcribing and aligning lead +
  backing instead of the lead alone adds 8.6 points of PCO, takes AAE from
  1.13 s to 0.84 s, and times the 4 songs the lead alone couldn't.
- **Separation is essential.** Without it PCO drops 25 points; 76 of 79 songs
  are better with it.
- **Placing words within a known line is close to the best published.** With
  the hand-marked line starts given, 0.15 s and 91%, against 0.18 s and 94% for
  the paper's best. That condition is given part of the answer, so it isn't a
  comparable score, but it shows where the error isn't.

### Where it falls short

- **AAE.** 0.84 s is behind NUS AutoLyricsAlign's 0.65 s, and on English
  songs far behind (1.16 s against 0.22 s). PCO and AAE disagree because a few
  songs have large errors: without the worst 6 songs the AAE is 0.47 s, and 16
  songs have an AAE over a second.
- **Finding the lines, not placing the words.** In the worst songs, almost
  every word more than 2 s off is placed too early, mostly in the last quarter
  of the song: runs of lines get packed into far less time than they're sung.
  In Ridgway "Fire Inside" `plan_retiming` found no anchor line through a run
  of "whoa oh oh oh oh" choruses and a long instrumental, so 17 lines sung from
  159 s to 255 s were aligned between 159 s and 180 s. The 80% → 91% gap to
  `given_lines` is this step.
- **Turbo doesn't help timing.** Whisper small finds the lines as well as
  turbo does here (+1.8 points, within noise). Turbo's value is in the words of
  AI lyrics, which this benchmark doesn't measure.
- **Not measured here:** finding the right lyrics, choosing between copies,
  synced LRCs from lyrics sites, or studio recordings. The library numbers
  (`compare_retime.py`, `crammed_lines.py`) cover those.

### Caveats

- The paper doesn't say whether its averages are per song or pooled; both are
  given above and differ by about a point of PCO.
- The published systems take the mixed song; the app separates it first. That
  is part of the pipeline being measured, not an extra input.
- `lead_only` and `small_asr` switch off parts of today's code. They are not a
  replay of the app before those changes.

## Files

- `common.py`: paths, the song list, the hand-marked words
- `download.py`, `separate.py`, `run.py`, `score.py`: the steps above
- `results/data/`: the dataset; `results/stems/`: separated vocals
  (`lead_only/` and `mix/` are links); `results/transcripts/`: cached
  transcripts per vocals and model; `results/runs/<condition>/`: word times per
  song
