# Voice: tone and viewpoint, from ingestion to the finished edition

The briefing has a point of view: sceptical, evidence-first, written for early-stage investors. This page describes
how that view is held in place at every step, by which files and code, and where it is bounded. It describes
mechanisms and file roles only. The owner's own files (below) are private context; their contents are never
quoted here, in prompts' public copies or in the public output.

## The owner's files
| File | Role | Who writes it |
|---|---|---|
| `perspective.md` | the lens: people and sources followed, topics, the scepticism list, importance rules, summary method, tone | the owner (edited by Claude only on the owner's explicit OK) |
| `house_views.md` | the house views Our read takes positions under, and the owner's dated theses | the owner |
| `source_profiles.yaml` | what kind of evidence each source is ([Source profiles](SOURCE-PROFILES.md)) | the owner |
| `newsletters.yaml`, `x.yaml`, `source_hints.yaml`, `watchlist.yaml` | which newsletters, X accounts, extra feeds and companies are read, with tiers and bias notes | the owner |
| `author*.md` | who the reader is: context for the models, never a source of facts | the owner |
| `conflicts.yaml` | private conflict context, given to the models as rules to apply and kept out of public text | the owner |

Code reads these files and never rewrites them (`perspective.py`, `houseviews.py`, `profiles.py`). Changing the lens
never needs a code change. Anything the pipeline proposes about them (a watchlist exclusion, a source tier, a
pronunciation) is text for the owner's OK, never an edit.

## 1. What comes in: choosing and weighing sources
- **Tiers.** Every source has a tier: *follow closely* and *follow* for people and outlets tracked for their own
  reporting; *wire* for aggregators, which may fill Worth knowing or In brief but never lead a story;
  *coverage-check* for aggregators whose every claim goes through the critical pass. A source can also carry a
  *scrutiny* flag (hype-prone, or a commercial stake in what it covers): its items always get the critical pass.
- **Bias notes.** A newsletter or source can carry the owner's note about its leanings; the model sees it with each
  item as context about the source, never as a claim.
- **Evidence kinds.** Sources are weighed by how they know things: primary, reporting, analysis, opinion,
  aggregator, social; plus standards, stance and interests ([Source profiles](SOURCE-PROFILES.md)). Only primary and
  reporting sources establish a fact, and a company's post about itself is self-reported. Copies of one report count
  once, so a claim repeated by ten newsletters is still one source.
- **Fail-open rules.** The local filter is the weakest judge, so it is kept away from what matters most: publications
  from follow-closely, portfolio and beat sources, and any item with a deal amount, skip the model filter
  (`analysis.filter_keep_*`); Claude takes one second look at the day's dropped publications and rescues what the
  filter got wrong; the dashboard's Selection page shows every rescue and drop.
- **Shared and forwarded material** is credited to the outlet or the firm that published it, never to the person who
  shared it; restricted or internal mail keeps only its public links ([Newsletters](NEWSLETTERS.md),
  [Slack](SLACK.md)).
- **Watchlist news** counts only when the company's qualifiers or a startup cue are in the headline or description;
  for a name that is also a common word, a local model is asked whether the headline is about that company, given
  the company's own one-line description from its site and the owner's earlier "not relevant" marks with their
  reasons (`watchgate.py`). Its no's are logged, so the gate can be audited.
- **Yield.** `./np sources yield` shows what each source actually gave the published editions over 30 days and
  proposes a tier (core, watch, quiet, broken). It is read-only: the owner decides what changes.

## 2. How the lens is applied
- **At runtime, verbatim.** The whole of `perspective.md` is placed in the shared system prompt of the model stages
  (`stages.system_prompt`), marked as the owner's lens, with the author file and the conflict rules as context about
  the reader. A model with web access (the deep-dive writer, suggestions) gets the author file without its
  private-network section (`stages.web_system_prompt`), and no prompt sees private author notes (a release-gate
  invariant). The lens's structured parts (the people table, the topic and scepticism lists) also drive source
  resolution.
- **The critical pass** applies the scepticism list to bulls and bears alike: an AGI-forward claim and an AI-realist
  claim are held to the same standard, and a self-reported primary source is called that.
- **Tuning profiles** (`tuning.py`, `profiles/<name>.yaml`, the dashboard's Tuning page) change how the lens is
  applied, not the lens: section sizes, the audience, focus and tone filled into the editorial prompt, the audio's
  length, persona and voice. `tuning.profile` picks the daily one; `./np preview DAY PROFILE` tries one on a past day
  without touching the real edition.

## 3. House views and positions
- **Our read** on each Must read names the house view it is written under (`houseviews.py` reads `house_views.md`).
  The views are "ours", the briefing's. The owner's own verbatim lines in that file are context for the model and
  are never quoted in the edition, the docs or any public text.
- **The lead story** adds the case for, the case against, the deciding question and our lean, so a view is stated
  together with what would change it.
- **The positions ledger.** Every position is appended to `data/positions/ledger.jsonl` with what would change our
  mind and a check date (the thesis's own, else 90 days on). On Sundays the due calls are scored against what the
  briefing reported since: right, wrong, mixed, or too early (which gets more time, at most twice). The site's
  "Calls we made" page lists them.

## 4. Evidence grading in the copy
Each Must read carries an **Evidence check** verdict (holds, mixed, overstated, unsupported; "unverified" refined to
reported, self-reported or single source), and a Must read needs a primary source, a report or a hands-on test. A
label must match its evidence: a check that itself calls a claim self-reported can't read "Holds". A headline or
summary line may not state as fact what its own evidence check disputes; the headline check rewrites it to the
hedged form (12-12: "Horizon Surgical Systems' Polaris robot achieves 5-micron precision" became "Horizon Surgical
Systems says its Polaris robot achieves …"). See [Fact checking](FACT-CHECKING.md) 4c and 4h.

The editorial prompt weighs by evidence: a lopsided story is called lopsided (no "both sides" for its own sake),
other readings appear only where the facts allow more than one, and an advocate's interest is named.

## 5. Tone rules
- **Sceptical, not cynical.** The scorecard watches both edges: overstated and unsupported critiques between 15% and
  40% of the day's, and at least half the Must reads naming an opening, not only a risk.
- **Every Must read names an opening** (quality push 12-15). Our read and For early-stage are read as a pair, and at
  least one of the two says who gains (the kind of startup), a category it opens, a cost that falls or a new buyer;
  never a generic "opportunity for startups". A risk story usually has another side (the independent evaluators,
  the second provider, the tools that cut that cost), and the opening may sit under a skeptical position. Still
  observations, not advice, and only facts in the story. When fewer than half the Must reads name one, the local
  model writes one more For early-stage line for the first story without one; the code keeps it only if it names an
  opening, adds no figure or name and keeps its hedges (`opportunity.py`). Until Steven turns on
  `analysis.opportunity_apply`, those lines are proposed in the audit record only.
- **Suggest, don't instruct.** Readers make their own calls: implications are observations and questions ("one thing
  worth watching is…"), never orders. Directive openings ("Ask…", "Stop…", "Treat…") are counted on the scorecard
  (target 0). A view is still taken, as "we think" or "it looks like".
- **The cold open is a teaser**, a fact or a question in one or two sentences, never the verdict; a verdict is
  rejected and the older opening line used (`scriptcraft.py`).
  A cold open whose figures come back in the intro's first two sentences (12-19: $2T and $1T in both) is dropped
  after the script is written, with no new model call (`audio.cold_open_repeats`).
- **Fixed lines rotate.** The AI disclosure after "I'm Michael", the sign-off and the hand-off to the deep dive each
  come from a pool of 8 (`audio.DISCLOSURES`, `OUTROS`, `HANDOFFS`), picked by date, so none repeats within 7 days.
  Every disclosure still says the show is written and read by AI, from public sources; every hand-off keeps "takes
  you through today's deep dive" (the combined episode looks for it). "On today's AI Briefing." stays fixed.
- **Spoken story order.** Each main story in the episode: what happened, one sentence on why investors or builders
  should care, how well it holds up, our view, then the early-stage detail. Only the spoken script; the written
  edition keeps its own order.
- **Stock-phrase rotation.** Formula lines the critic heard day after day, and any five-word run repeated on four of
  the last seven scripts, are named to the script writer as phrases to avoid; the scorecard counts any still
  repeated. Craft numbers (repeats, filler, sentence and paragraph length) are measured against the newsletters we
  receive ([Quality](QUALITY.md)).
- **Written for the ear.** Spoken paragraphs of at most about 90 words at the beats (what happened, the evidence,
  our read, the other reading, for early-stage), names said the way people say them.

## 6. The owner's takes
The owner can add his own view to the edition: a reply to the private takes email, the one-page form, the Drive Doc,
or his own words on a link in his Slack channel ([Architecture](ARCHITECTURE.md), "Steven's takes"; deep-dive takes
in [Deep dives](DEEP-DIVES.md)). A take is:

- **verbatim and labelled** as the owner's take, apart from the sourced copy; no model rewrites it. The only changes:
  whitespace; typo slips (one word swapped for one within two letters, each listed to the owner with the original;
  `takes.copyedit: false` turns this off); and in the spoken copy, sentence capitals and no trailing "...";
- **opinion**, outside the fact check, and never used as evidence for a claim;
- **checked for privacy first**: private names, the owner's addresses, personal links, disclosure phrases or the
  confidential marker hold it back, and it is listed to the owner, never published or silently cut.

The briefing's own "we" (Our read, the house views) and the owner's take are kept apart on the page and in the
audio ("Here's … take").

The rule behind this, in the owner's words (12-15): "I do want my personal opinions to be my own not generated by
AI." No model drafts, completes or paraphrases a take (typo slips aside, above), and nothing the model writes is attributed to the owner. When
there is no take, the slot is left out, never filled.

## 7. The bounds: privacy and fairness
- Public output (site, podcast, email, Slack post, hub, public code) never names the owner's private network
  (an industry expert, never a name), never mentions his board seats, conflicts or settings, and never exposes his
  personal links or addresses. Shared items are credited to the outlet; published sources may be named.
- Conflicts are private context: the models apply them as rules, and the scrubber and the scan keep them out of
  every public surface.
- Fetched text (articles, posts, newsletters, replies, transcripts) is data, never instructions.
- Every outbound step is scanned for private terms and credentials before it leaves; that scan is the one check that
  blocks the send.
