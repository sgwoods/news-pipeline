# Quality: how it is measured, evaluated and compared

Quality is checked in four rings, each slower and wider than the one before:

1. **Gates in the run** change the edition before it goes out (cut, rewrite, split, trim), or hold it.
2. **The daily scorecard** measures what the gates left in the edition that was sent, against fixed targets.
3. **Readers** answer with ratings, replies, clicks and plays.
4. **The weekly critic** scores a week of editions against ten benchmark shows with a fixed rubric and proposes
   what to change; the owner picks, and the next week's scores show whether it worked.

Every number below is measured by code from files the run already wrote, except the critic's scores and the
reader triage, which are model judgements and say so. Nothing here changes the owner's lens files.

## 1. Gates in the run (before anything is sent)
In run order. Details and history: [Fact checking](FACT-CHECKING.md).

| Gate | What it does | Module | Off switch |
|---|---|---|---|
| Evidence check | every Must read gets a verdict from the article text (holds, mixed, overstated, unsupported, unverified, or a refined label) | `stages.py`, `editorial.py` | — |
| Selection guards | Claude picks the stories; code demotes a pick that is ungrounded, sponsored, a homepage or over a source's cap | `selection.py` | `analysis.claude_selects` |
| Written pass | sentences over 35 words split at a safe boundary; links linted; the Must read diet (boilerplate Agenda lines out; an item's analysis past 130 words loses another lens, Who they are, Our lean, the deciding question, never the Evidence check, Our read or Steven's take); the 1,500-word cap held on the saved text (In brief, then Worth knowing, then Money and Open questions; never Must read or the top section) | `written.py`, `tighten.py` | `analysis.max_words` sets the cap, `analysis.must_words` the Must read budget |
| Figure trace and search | every figure traced to its sources, searched for before it is cut | `factcheck.py`, `factsearch.py`, `numbers.py` | `factcheck.search` |
| First lines | the day in brief, Top of mind, deep-dive summaries and "Why today" checked against the body | `consistency.py` | — |
| Pre-send check | up to 24 factual sentences re-checked against their sources; a fix is kept only when a second model confirms it | `audit.py` | `analysis.presend_check` |
| Deep-dive check | the script checked turn by turn before it is recorded, against every open source it cites (up to 12, papers and PDFs read as text; v0.2.74) | `audit.py`, `deepdive.py` | `deepdive.fact_check` |
| Fidelity gate | a quote or figure still in no source is cut (a headline or bold lead loses the figure) | `fidelity.py` | `analysis.fidelity_gate` |
| Headline check | a Must read headline or summary line that states what its own evidence check disputes is rewritten and checked again | `headcheck.py` | `analysis.headline_check` |
| Opening check | when fewer than half the Must reads name an opening (who gains, a category, a cost that falls), the local model writes a For early-stage line for up to 2 that don't (3 calls at most); kept only if it names one and adds no figure or name; proposed in the audit only until `opportunity_apply` is set | `opportunity.py` | `analysis.opportunity_check`, `opportunity_target`, `opportunity_apply` |
| Spoken script | paragraphs of at most ~90 words at the beats; the cold open a teaser, never a verdict; stock phrases of the last 7 scripts named to the writer as phrases to avoid | `scriptcraft.py`, `audio.py` | — |
| Speech | prices, ranges, model names and acronyms normalised; repeated figures said shorter after the first mention; tokens the voice may garble linted; verified pronunciations added before voicing | `speech.py`, `numround.py`, `pronauto.py` | `pronunciation.auto`, `audio.round_repeats` |
| Episode floor | a script with no story section is not voiced; the written edition still goes, the podcast is held with an alert | `audio.py` | — |
| Privacy gate | private names, addresses, personal links and credentials never leave; the one check that blocks | `stages.py`, `links.py`, `mailer.py`, `publish.py` | none |

Each gate logs what it did (`data/audit/<day>-*.json`, the run record) and, except privacy, never stops the send:
the rule is to cut what can't be traced and ship.

After the 05:00 build, the **08:00 morning check** (`morning.py`) makes sure the edition exists (and rebuilds it from
the archive if the run hung or died), then asks whether news since 05:00 would change the lead or the top three; if
so, the edition is rebuilt before the takes cutoff. After the send, the **listen check** (`listen.py`) transcribes
the published episode with Whisper and compares it with its script: a section not heard sends an alert, and names
heard differently become pronunciation candidates.

**Before a code change ships**, the soak rebuilds today's edition with the new code and compares it with what went
out (`compare.py`: sections, story counts, words, links, the evidence mix, fact-check counts, audio minutes, the
privacy scan, the mini-critic score of dev against production); a compare that needs review stops the ship. The
mini-critic adds a review item only on a dramatic drop: dev 12% or more below production, past the noise
(`minicritic.gate_pct`; v0.2.73). The nightly rehearsal does the same at 00:30, and in a release window a canary
rehearsal runs between ships ([Architecture](ARCHITECTURE.md), Releases).

## 2. The daily scorecard
`./np quality [DAY|all]` writes `data/quality/<day>.json` and a table; the dashboard's Quality page shows it by day,
with trends. It runs after the send, from files only, and measures the edition that went out (`quality.py`).

| Check | Target |
|---|---|
| Privacy gate | pass |
| Personal links in copy | 0 |
| Written words | 900–1,300 (cap 1,500) |
| Must read / Worth knowing / In brief | ≤5 / ≤5 / ≤8 |
| Must read with a primary source, a report or a hands-on test | all |
| Critiques overstated + unsupported | 15–40% (too few means the critique is soft, too many that selection is) |
| Must reads naming an opening (Our read or For early-stage) | ≥50% |
| Links to aggregators or social posts | ≤30% |
| Quotes not found in sources (left in the sent edition) | 0 |
| Directive phrasing ("Ask…", "Stop…", "Treat…") | 0 |
| Episode length | about 10 min (7–12) |
| Script sections rewritten or left out | 0 |
| Numbers that don't add up | 0 |
| Figures in no source (left in the sent edition) | 0 |
| Headlines and summaries against their own evidence check | 0 |
| Written sentences over 35 words, line by line | ≤10% |
| Empty, unlinked or duplicate links | 0 |
| Stock phrases repeated from the last 7 scripts | 0 |

What the gates cut is kept beside what they left (quotes cut, figures cut, headlines fixed), so a quiet day and a
day of heavy cutting look different.

**Craft** (`craft.py`) is measured the same way for our editions and for the benchmark newsletters that arrive in
the briefing's mailbox, so ours can be read against the field's medians (`craft.field`, the last 14 days): spoken
pace (target 145–165 words a minute), words per paragraph and the share over 110, sentence length and the share
over 35 words, repeated four-word phrases, stock filler per 1,000 words, and reading grade. The daily craft checks
(long paragraphs and sentences, repeats, pace) sit on the scorecard apart from the pass count, so the trend of
passed checks stays comparable across the months.

## 3. Readers
- **Ratings:** one-click stars in the email (with a confirm page, so link scanners can't vote) and on the site,
  replies that start with a number, and the owner's own rating from the dashboard or `./np quality rate DAY SCORE`.
  Anonymous site stars are reported apart ([Feedback](FEEDBACK.md)).
- **Replies:** fetched, tidied (copies and the owner's own takes set aside) and triaged by Claude every day into a
  kind, a severity, a summary and a next step; the dashboard's Feedback page is the queue.
- **Usage:** emails sent, subscribers joined, left and not yet confirmed, Slack reactions and replies on the bot's
  posts, site views and audio plays (GoatCounter, split by `utm_source`: email, Slack, podcast, other) and podcast
  downloads (OP3). The dashboard's **Readers** page shows the last 7 days beside the 7 before; a strip at the top of
  Today shows the same.
- **Not relevant marks** on watchlist mentions and deep-dive suggestions, with the owner's reasons
  ([Deep dives](DEEP-DIVES.md)).

## 4. The weekly critic and report
Every Saturday a Claude session scores the latest episode or issue of ten benchmark shows and our past seven
editions with one rubric of ten weighted characteristics (content selection 18, accuracy 15, depth 14, timeliness
10, structure 10, opinion 9, distinctiveness 7, production 6, writing 6, tone 5), plus the craft judgements
(delivery, paragraphs, focus, clarity, repetition) beside the measured craft numbers. It names five strengths and
ten suggestions ranked by expected effect, each with evidence and options. The owner's private email carries the
score, rank, charts, trend, what shipped since the last critic, the week's numbers from section 3, the scorecard's
misses, sources dead all week and the pronunciation review. Method, rubric and limits: [The critic](CRITIC.md).

Suggestions are tracked week to week in three places: the email's "what shipped" list (the release notes since the
previous critic), the next critic's own read of whether last week's suggestions landed, and, for a larger push, a
plan with a status line per item in docs/plans/. A weekly review from local files (`./np review weekly`,
`review.py`) reads a week of editions side by side for what one day can't show, such as two days disagreeing.

### The daily mini-critic (12-15)
The scorecard line "Mini-critic (daily)" is the weekly critic's rubric applied to one edition by the local model, within
minutes of the send (`pipeline/minicritic.py`, `data/minicritic/DAY.json`). It is informational: it is not one of the
passed/total checks and the send never waits on it; in a ship's compare it stops the ship only when dev scores 12%
or more below production on the same day, past the noise (`minicritic.gate`, v0.2.73). Use it to judge a change the same day: read the difference between two
editions against its noise (CRITIC.md), not the absolute number. The mini-critic is for comparing two editions (dev vs production, before vs after a change) on depth, accuracy, writing and structure. It does not judge selection, opinion, tone or distinctiveness; the weekly critic stays the measure for those. `./np staging compare` prints it for production and dev.

## The current goal: the quality push (12-15)
The 12-12 critic scored us 56.0/100, 11th of 12, and no edition that month had passed every scorecard check
(misses led by written words, overstated critiques, figures in no source and quotes not found). The targets
(docs/plans/quality-push-2026-12.md):

- the critic's overall score 65+ by the 01-02 critic and 70 by 01-16; timeliness 7+, accuracy 7+, production 6+;
- every scorecard check passing on 5 of 7 days by 12-26;
- every miss measured by a scorecard check, so progress shows daily, not weekly.

The work: the missing-edition watchdog and fetch clocks (timeliness), the fidelity gate and headline check
(accuracy), the paragraph splitter, teaser and stock-phrase rotation and the normaliser (spoken craft), and the word
cap, sentence splits, link lint and the deep-dive hook date (written craft). Two items wait for the owner's decision:
sending at build time rather than after the takes cutoff, and the voice speed.

## How to read a bad day
1. **Did it go out, and on time?** The status board (`./np health`, Home) and the run record (`data/runs.jsonl`,
   `logs/last-report.md`): a stage that failed, the fetch budget's skipped sources, a network outage, Claude
   unavailable (the edition is then written without Claude's selection and editorial), a held podcast.
2. **What did the gates do?** `data/audit/<day>-presend.json`, `-fidelity.json`, `-headcheck.json`, `-opportunity.json` and the run log:
   many cuts mean thin sources or a careless draft; a high "left" count means a gate didn't run or couldn't fix it.
3. **Which checks missed?** `./np quality DAY`: word count and long sentences point at the written pass; critique
   share and grounding at selection and sources; untraced figures and quotes at the draft against its sources.
4. **Was it the news or the pipeline?** Compare with the day before and the field (Quality page trends, craft
   medians). A quiet news day can miss the word floor honestly.
5. **Did readers notice?** The day's ratings and triaged replies; the listen check's coverage for the podcast.
6. **Fix where it belongs.** A wrong shipped fact gets a visible correction (`./np correct DAY "note"`); a recurring
   miss becomes a test and a check first, then a code change through a release; a source problem goes to the yield
   report and the owner's source files, which only the owner decides.
