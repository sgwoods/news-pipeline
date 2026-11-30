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

## Limits
- Scores are informed judgements by a model, not measurements. Different reviewers score different shows, so
  differences of about 3 points are noise; the trend over several weeks matters more than one week.
- Audio can't be heard, so production scores rest on documented evidence and carry lower confidence.
- Only the latest episode or issue of each show is scored, so an unusual week moves its score.
- The rubric is weighted for this briefing's use. It is not a general ranking of the shows.

## Latest results
_Generated at build time from the critic run of 2026-11-21._

| Rank | Show | Score | Rated |
|---|---|---|---|
| 1 | Stratechery | 84.2 | Obituaries (2026-11-16) |
| 2 | Machine Gods (NPR) | 72.8 | Anthropic's Record IPO + What Kevin Got Wrong About the Comp (2026-11-20) |
| 3 | All-In | 72.7 | Anthropic Goes Public, Nvidia in Crisis, Markets Tank, Open  (2026-11-20) |
| 4 | Acquired | 69.6 | Seinfeld (2026-10-19) |
| 5 | Dwarkesh Podcast | 69.5 | Paul Christiano – We could be 12 months away from AIs that c (2026-11-16) |
| 6 | The Neuron | 67.7 | Meta's Muse AI Agent Reportedly Accessed Signal Messages (2026-11-20) |
| 7 | The AI Daily Brief (newsletter) | 65.3 | Why You Should Try Gemini Neon (Even If You Love Fable) (2026-11-20) |
| 8 | **AI Briefing (us)** | **64.3** | the week's editions (2026-11-21) |
| 9 | The AI Daily Brief (podcast) | 62.3 | Why You Should Try Gemini Neon (Even if You Love Fable) (2026-11-20) |
| 10 | Latent Space | 62.1 | Scaling Linear's GTM to $100M ARR - Cristina Cordova, Linear (2026-11-19) |
| 11 | TLDR AI | 53.8 | TLDR AI 2026-11-20 (Gemini API Tool Retrieval and computer u (2026-11-20) |
| 12 | Lex Fridman Podcast | 40.1 | #505 – Larry Lawton: GTA 6, Crime, Jewel Heists, Prison, Cor (2026-11-19) |

| Characteristic (weight) | Us | Field average | Best |
|---|---|---|---|
| Content selection (18) | 6.25 | 6.7 | 9 (Stratechery) |
| Accuracy & sourcing (15) | 5.5 | 6.6 | 9 (Acquired) |
| Depth & insight (14) | 7.5 | 6.0 | 9 (Stratechery) |
| Timeliness & cadence (10) | 5.75 | 7.1 | 9 (The Neuron) |
| Structure & pacing (10) | 6 | 6.6 | 8 (Stratechery) |
| Opinion / point of view (9) | 7.5 | 6.5 | 9 (Stratechery) |
| Distinctiveness & fit (7) | 7.75 | 5.7 | 9 (Stratechery) |
| Writing / script (6) | 6.25 | 6.5 | 9 (Stratechery) |
| Tone & voice (5) | 7 | 7.1 | 8 (Stratechery) |
| Production (6) | 5.25 | 6.6 | 9 (Acquired) |

Our overall score by week: 2026-10-24 62.2 · 2026-10-31 69.6 · 2026-11-07 70.8 · 2026-11-14 63.8 · 2026-11-21 64.3
