# The critic: how the briefing is rated, every week

Every Saturday morning the briefing is scored against the latest episode or issue of ten of the most popular tech
and AI shows, with one fixed rubric. The aim is practical: find the few changes that would most improve the
briefing for its readers and listeners, decide each week which to make, and see whether they worked.

## The rubric
Ten characteristics, each scored 1-10 (1-3 poor, 4-6 adequate, 7-8 strong, 9-10 best in class). The overall score
is the weighted sum divided by 10, out of 100. The weights are for a **daily AI briefing for investors**, set from
what audiences consistently praise and criticise in reviews, rankings and press coverage of these shows:
signal-to-noise first, then accuracy and depth; brevity and a fixed structure for a daily; conviction that is fair
to the other side; voice as the moat; polish counts but comes second.

| Characteristic | Weight | What is measured |
|---|---|---|
| Content selection | 18 | Signal-to-noise: the right stories, no filler |
| Accuracy & sourcing | 15 | Traceable claims, links to primary sources, no contradictions within an edition |
| Depth & insight | 14 | The "so what" for capital and markets |
| Timeliness & cadence | 10 | Fresh and dependable enough to become a habit |
| Structure & pacing | 10 | A predictable order, and a length that fits the format |
| Opinion / point of view | 9 | Conviction that is fair to the other side |
| Distinctiveness & fit | 7 | Hard to get elsewhere; built for this audience |
| Writing / script | 6 | Clarity; written for the ear in the podcast |
| Tone & voice | 5 | Personality, chemistry, register |
| Production | 6 | Audio fidelity, music, cold open, interludes, transitions, editing; design for a newsletter |

Production problems a listener notices cap the score, whatever the other characteristics.

## The benchmark shows
Chosen in October 2026 for popularity (chart positions, subscriber and audience figures, rankings) and for
relevance to a daily AI briefing for investors: Dwarkesh Podcast, Stratechery, The AI Daily Brief, Machine Gods
(NPR), Latent Space, The Neuron, Acquired, All-In, TLDR AI and the Lex Fridman Podcast. Two changes from the first
list: Machine Gods replaced Hard Fork when its hosts moved there, and TLDR AI (about 1.15M subscribers) replaced
The Batch, which publishes no audience figures; The Batch was kept as a bonus benchmark in the first run.

Long interview and history shows (Acquired, Lex Fridman, All-In) score low on fit and length for an investor
daily. That reflects the use case, not their quality.

## How a weekly run works
1. **The ten shows.** Each show's latest episode or issue is scored. Nobody listens to the audio: scores come from
   transcripts, show notes, chapter lists, reviews, press coverage and production credits, and each score carries
   a confidence note. Newsletters are scored on the issue itself.
2. **The briefing.** An independent critic reviews the past seven editions: the written edition, the podcast
   script, the deep dive, the run statistics, takes and corrections. The written edition and the podcast are
   scored separately where they differ (structure, writing, tone, production), then combined. Measurements are
   included: word counts, durations, sections and their order, how often a story repeats across days.
3. **The feedback.** Five strengths to keep, and ten suggestions ranked by expected effect on the score. Each
   suggestion carries evidence (a quote or a measurement) and two to five concrete options, with one recommended,
   plus a first batch with the most impact for the effort. Free, local fixes come first.
4. **The decision.** The owner receives a private email (below) and chooses what to build that week. Changes go
   through the normal release process, and the next week's run checks whether they moved the scores.

## Outputs
- **The weekly email** (owner only, `pipeline/critic.py`): our score and rank; the top five suggestions with the
  recommended option; a bar chart of our score against the field average and the best show for each
  characteristic, marking where we are below the field; the overall ranking; our trend week by week; what shipped
  that week; strengths to keep. The charts are plain HTML, so they render in any mail client.
- **The record:** `data/critic/<date>.json` (scores, suggestions, options) and `data/critic/<date>.md` (the full
  narrative report), kept in the private archive. The trend is read from these files.
- **Commands:** `./np critic preview | email | list`, and the run-queue job `critic-email`.

## Trend reporting (from 2026-12-15)
Steven, 12-15: "the system uptime is mostly my failure as the coordinator of machines and not the systematic
information pipeline and generation" -- so the weekly email and the record must show reliability and editorial
quality as two separate numbers, not blended into one, alongside the combined score reported today.

- **Two pillars.** Timeliness & cadence (whether an edition shipped, on time, at all) is the reliability/uptime
  pillar -- it reflects the machines, not the writing. The other nine characteristics (content selection, accuracy,
  depth, structure, opinion, distinctiveness, writing, tone, production) are the show-quality pillar -- the editorial
  and generation work. Report both pillars on their own 0-100 scale (each characteristic's weight rescaled within its
  pillar) alongside the existing blended overall score.
- **Two time horizons.** For the overall score and for each pillar, report this week's number (instantaneous) next
  to a longer-term trend (a trailing 4-week average or slope), not one or the other. A single bad week on an
  otherwise-healthy pillar should read as a blip against the trend line, not erase the trend.
- **Where this shows up:** a small table in the weekly email (This week / 4-week trend, for Reliability, Show
  quality, Combined) above the existing characteristic bar chart; the same breakdown saved on the JSON record
  (`data/critic/<date>.json`) so `./np critic list` and the dashboard can chart it.
- This is a reporting change, not a scoring change: the rubric, weights and 1-10 scores per characteristic are
  unchanged; this only changes how the same numbers are grouped and trended for the reader.
- **Implementation (12-15, `pipeline/critic.py`):** `pillars(record)` -> `{"reliability", "quality", "overall"}`
  from `ours.scores` (reliability = timeliness × 10; quality = the nine's weighted mean × 10, weights summing to 90;
  overall = the record's own score, so overall = 0.1 × reliability + 0.9 × quality). `trend(root, weeks=4, date=None)`
  is the plain mean over the critic records dated in the 28 days up to and including that week; a week with no run
  (11-28) is skipped, not counted as zero, and `weeks` lists the dates used. An average, not a slope (the simplest
  reading). `save()` adds `ours.pillars` and `ours.trend` to new records; older records are computed on the fly.

## Limits
- Scores are informed judgements by a model, not measurements. Different reviewers score different shows, so
  differences of about 3 points are noise; the trend over several weeks matters more than one week.
- Audio can't be heard, so production scores rest on documented evidence and carry lower confidence.
- Only the latest episode or issue of each show is scored, so an unusual week moves its score.
- The rubric is weighted for this briefing's use. It is not a general ranking of the shows.

## Latest results
_Generated at build time from the critic run of 2026-12-12._

| Rank | Show | Score | Rated |
|---|---|---|---|
| 1 | Stratechery | 78.9 | Agentic Commerce and Cart Construction (2026-11-30) |
| 2 | Dwarkesh Podcast | 74.7 | Anthropic & OpenAI should release their secret internal mode (2026-12-02) |
| 3 | All-In | 73.8 | Anthropic Captures Washington, Regulatory Panic, Open Source (2026-12-12) |
| 4 | The AI Daily Brief (podcast) | 70.9 | An AI Pause Is Becoming a Real Possibility (2026-12-11) |
| 5 | Acquired | 69.2 | LEGO (2026-12-07) |
| 6 | The Neuron | 68.4 | Google, Meta aim AI at disease (2026-12-11) |
| 7 | Machine Gods (NPR) | 65.9 | The AI Encryption Scare + Tales of AI Workplace Drama With E (2026-12-09) |
| 8 | The AI Daily Brief (newsletter) | 62.1 | An AI Pause Is Becoming a Real Possibility (H2: 'The AI Paus (2026-12-11) |
| 9 | Latent Space | 59.3 | Inside Lovable: Engineering the $13B Vibe Coding Machine (A  (2026-12-10) |
| 10 | TLDR AI | 56.1 | SpaceX Colossus 3, Anthropic R&D accelerates, Gemini Transcr (2026-12-11) |
| 11 | **AI Briefing (us)** | **56.0** | the week's editions (2026-12-12) |
| 12 | Lex Fridman Podcast | 54.8 | #506 - Threat of Superintelligent AI and the Future of Human (2026-12-01) |

| Characteristic (weight) | Us | Field average | Best |
|---|---|---|---|
| Content selection (18) | 6 | 6.9 | 8 (Stratechery) |
| Accuracy & sourcing (15) | 5 | 7.0 | 9 (Acquired) |
| Depth & insight (14) | 6.5 | 5.9 | 8 (Stratechery) |
| Timeliness & cadence (10) | 3.5 | 6.7 | 9 (All-In) |
| Structure & pacing (10) | 5.25 | 6.5 | 8 (Stratechery) |
| Opinion / point of view (9) | 6.5 | 6.7 | 9 (Stratechery) |
| Distinctiveness & fit (7) | 6.75 | 5.8 | 8 (Stratechery) |
| Writing / script (6) | 5.75 | 7.2 | 9 (Stratechery) |
| Tone & voice (5) | 6.5 | 7.5 | 8 (The Neuron) |
| Production (6) | 4.25 | 6.8 | 9 (Acquired) |

Our overall score by week: 2026-10-24 62.2 · 2026-10-31 69.6 · 2026-11-07 70.8 · 2026-11-14 63.8 · 2026-11-21 64.3 · 2026-12-05 55.5 · 2026-12-12 56.0

## The weekly report (12-14)
The critic's email is also the weekly report (Steven, 12-14: "one weekly email saturday am including quality and
critic and metrics"). Under the score it carries the week's numbers (`pipeline/weekly.py`): editions emailed and
emails sent, active subscribers (joined, left, signed up but not confirmed), reader replies (copies counted once,
the editor's own W:/D:/B: takes left out), star ratings, the bot's posts in the newsletter channel with their reactions
and thread replies, site views and audio plays (GoatCounter, with `GOATCOUNTER_TOKEN` in the Keychain; visits split by
`?utm_source=` into email, Slack, podcast and other; feed downloads are counted by OP3, not here), the quality scorecard (editions passing
every check, the checks missed most, the privacy gate), sources that failed on every fetch of the week (outage runs
left out), and links to the dashboard pages to check. If the Saturday critic session saves no result, the daily run
sends the numbers alone after the edition's email (`weekly_report:` in config.yaml). `./np critic preview DATE`
shows either version.
The same numbers, the last 7 days beside the 7 before, are on the dashboard's Readers page (`weekly.compare`).
How the critic fits with the daily checks: docs/QUALITY.md.
