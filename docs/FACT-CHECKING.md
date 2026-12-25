# Grounding and fact checking

Steven's rule (2026-10-18): **cut unverifiable sentences and send; block only on privacy or a contradicted Must read.**

Two ideas run through everything below:

- **Grounding.** Every claim a reader sees must trace back to text the pipeline actually holds: the archived item,
  the article the reader fetched, or a page found by search. A model's own knowledge doesn't count as a source.
- **Fetched text is data.** No step calls a model with fetched text as instructions. Pages, posts, newsletters and
  replies are material to assess, never commands.

![Grounding and fact checking](img/fact-checking.svg)

Every step runs in the morning run, before the email and the audio.

## 1. Ground: what the edition may draw on
| Step | Where | What it does |
|---|---|---|
| Archive | `pipeline/archive.py` | Every fetched item is stored append-only with its text, so later checks search what the source actually said. |
| Reader | `pipeline/reader.py`, stage `verify` | An item under 600 characters (headline, teaser, social post with a link) gets its linked article fetched through the network guard. If it's unreadable, the verdict is "Unverified". A post with no link is judged as a post. |
| Source weighting | `pipeline/profiles.py`, `source_profiles.yaml`, docs/SOURCE-PROFILES.md | Sources are weighed by how they know things. A Must read needs a primary source, a report or a first-hand test. Company posts count as self-reported. |
| Citations | `pipeline/links.py`, `pipeline/written.py` | Links point at the real article, not an aggregator or tracker. On the saved text (12-15), empty link text, unlinked entries in a Sources line and the same link or link text twice in one bullet are fixed or dropped; an In brief bullet left with no link is dropped. |

## 2. Judge: how strong is each claim
| Step | Where | What it does |
|---|---|---|
| Critique | `pipeline/stages.py`, stage `critique` | Each claim gets a verdict: holds, mixed, overstated, unsupported or unverified. |
| Evidence check | `run.py`, stage `verify` | Every Must read without a verdict gets one, using the article text from the reader. |
| Label refinement | `editorial.refine_unverified` (v0.2.48) | "Unverified" says which kind: **Reported** (a news outlet reports it; the parties haven't confirmed), **Self-reported** (only the claimant), **Single source** (one post or commentary). Plain "Unverified" stays for the rest. Machine phrasing in evidence lines is put into plain words (`editorial._LINT`). |

## 3. Check the text: every figure and quote
| Step | Where | What it does |
|---|---|---|
| Figure trace | `pipeline/factcheck.py`, write stage | Every figure in the edition is looked up in the text of its sources (raw items, plus articles the reader read). Dates, years and chapter numbers are ignored. Differences and ratios of source figures count as traced. |
| Search before cut | `pipeline/factsearch.py` | An untraced figure is looked for in the story's own linked articles, then on the web (Bing's public RSS search: free, no account, top 3 results). A page counts only if the figure sits within ~600 characters of the name nearest to it in the sentence. If it's found on the web, the sentence stays, with a link to the outlet. At most 8 figures per edition. Requests are logged to `logs/news-search.jsonl`. Switch it off with `factcheck.search: false`. |
| Cut or flag | `factcheck.check` | If a figure is still untraced, the sentence is cut in factual sections (day in brief, Top of mind, What happened, Worth knowing, In brief, Recommended reading). A "who they are" intro (italics) is one unit, so cutting it never takes the news sentence after it, and "Rep." or "U.S." doesn't end a sentence. In headlines and analysis (Evidence check, Our read, views, Open questions) it's flagged at this stage; the fidelity gate (4g) then trims a headline's or bold lead's untraced figure. A Sources line (outlets' own titles) isn't checked. |
| Number check | `pipeline/numbers.py` | A stated difference that doesn't add up is corrected. Changes and near-twin figures are flagged. |
| Quotes | `fidelity.verify_quotes` (at save, and again in 4g) | Words in quotation marks (double, or single quotes that open after a space) must appear word for word in the source material: the fetched items and the articles the reader read (until 12-15 only the items' teasers, so all six December "quotes not found" were real quotes). If they don't: in a factual part, when the sentence gives them as someone's words ("says", "told", "wrote"...), that sentence, or just its clause before or after a semicolon, is cut; otherwise (headlines, analysis, one- or two-word terms, a phrase nobody is said to have spoken) the quotation marks come off and the words stay as a paraphrase. |
| Speech | `pipeline/speech.py` | Prices, rates, ranges and model sizes are spoken correctly ("two dollars for input and ten for output"). Model and chip names are said the way people say them (GPT-4o "four-oh", GB300 "G B three hundred"), and a comma after a number is kept as a pause, not read as a thousands separator (v0.2.56). Acronyms of 3-4 letters that start with A are spelled out with "Ay" (AMD "Ay M D") so the voice doesn't read the A as the article; "AI" is left alone (v0.2.61). Since 12-15: "10^25" is "ten to the twenty-fifth", "8-GW" "eight-gigawatt", WER becomes "word error rate", VLA "V L A", 4D "four D" and R&D "R and D", "USD" after dollars is dropped, and typed takes get sentence capitals and lose a trailing "...". Since 12-20 (`pipeline/numround.py`, critic 12-19 6B): a figure with 3+ significant digits repeated in the same story is said rounded after its first mention ("nearly 400 repositories" for the second "385 repositories", one significant figure or two, within 5%), and a round dollar figure the episode says 3+ times drops its currency on later mentions ("45 billion", "that 1 trillion"); the script and the written edition keep every figure exact, and takes, quotations, hedged figures, ranges, prices, percentages and years are never changed. |
| Pronunciation review | `pipeline/pronreview.py` | Weekly, in the Saturday critic email (top ten), and on demand with `./np pronounce review [DAYS]`. Offline, from the week's files: names the listen check didn't hear as written (`listen.recent_names`), the odd tokens `speech.lint` logged before voicing, prefix compounds written solid that the voice's G2P (misaki) reads with a reduced prefix ("pretraining" said "prih-training"; the hyphenated form gets "pree-training"; Whisper hears both the same, so the listen check can't catch it), and words misaki has no entry for (the voice falls back to espeak's guess). Each candidate comes with an example and, where one can be derived, a proposed `pronunciations.yaml` entry checked to change what the voice says. Entries are applied by hand. |
| Pronunciation auto and research | `pipeline/pronauto.py` | Daily. Before voicing (edition and deep dive): prefix compounds misaki reads with a reduced prefix are added to `pronunciations.yaml` (hyphenated, verified by misaki), and the same voicing uses them. Unknown words that split into two known words (hyphenated form fully known, same consonants as espeak's guess, more than a stress change) are only proposals for research, since misaki can't tell a wrong espeak guess from a right one. After the email: up to 8 remaining unknown names and split proposals a day are researched by Claude with web search; an answer is added only with a source page that loads (`# source: <url>, <date>`), "fine" is recorded, and unsourced words become numbered questions in the Saturday critic email. Decisions in `data/pronunciation/decisions.jsonl`; nothing is researched twice. `./np pronounce auto [DAY] [--dry]`. |
| Acronym check | `pipeline/pronreview.py`, `pipeline/pronauto.py` | Before each voicing, and on demand with `./np pronounce check [DAYS]`. Acronym entries in `pronunciations.yaml` spelled letter by letter ("API: [Ay](/ˈA/) P I") are run through misaki and its espeak fallback; one that does not come out as the acronym's letter names (12-19: bare "Ay" was read "eye", so API was said "I P I") is voiced as letters that day, in memory only, and listed with a proposed fix in `data/pronunciation/lint.json` and the Saturday critic email. Researched entries are checked the same way before they are added. The listen check turns respellings back into the real spelling first, so a respelled acronym is checked as itself. |

## 4. The lines readers see first (deep dives since v0.1.9, the daily briefing since v0.1.14)
Summaries and "Why today" lines, and the daily briefing's day in brief and Top of mind, appear in the email, on the
site and in the podcast notes before anyone reads the body. So they get their own check (`pipeline/consistency.py`),
which runs against the already-checked body. A figure belongs to its whole story there, so a line can name the
company in its lead and give the figure in the next sentence. A sentence is dropped if:

- a figure in it isn't in the body;
- it names none of the companies or people the body ties that figure to;
- it says something was "not disclosed" when the body or a source gives it for the same company (a question
  asking for the figure, or a sentence saying it's lacking, doesn't count).

A figure the body doesn't carry can still stand if a source sentence ties it to the same names. A Top of mind
bullet whose lead fails, or whose every other sentence fails, is dropped whole.

**Across days (flag, not cut).** A "not disclosed" claim is also compared with the previous 14 editions. If an
earlier day gave that figure for the same company, the run log flags it for review. A day can be right about its
own sources and still contradict the record, so this one is for a person to judge.

`./np consistency [DAY|all]` runs all of this over published editions as a dry run. On 2026-10-23 it ran over all
18 editions and 8 deep dives and found one misattributed figure (fixed by a correction) and two cross-day flags.

The "Why today" line is written from the checked body, never copied from the previous day's topic suggestion.
Agenda lines can claim a role ("founder", "CEO", "investor in") only when the item's own source says so.
Otherwise they read: "The author's role and any stake aren't stated in the source."

Why this layer exists: on 2026-10-23 a deep dive's body was right, but its summary attached a figure to the wrong
company and said a disclosed number wasn't disclosed. The day before, an unsourced Agenda line had given an
investor the wrong role. Each fact was in the sources. The mistake was in short lines that were written
separately and never checked against the body.

## 4b. The briefing against the day's deep dive (since v0.2.5)
After the deep dive is written and before the briefing audio is made (`consistency.align_deepdive`):

- a Must read the deep dive covers shrinks to one sentence and a pointer ("Today's deep dive covers this story in
  full"), so no story is told twice in one episode;
- a "not disclosed" line in the day in brief or Top of mind that the deep dive answers is dropped;
- an opening line about the deep dive's story that calls something unverified or unclear is flagged for review in
  the run log (meaning, not just names, decides that one, so it is not cut automatically).

## 4c. Labels that match their evidence (since v0.2.5)
An evidence check that itself says the claim is self-reported, unverified or untested can't carry the label
"Holds"; it reads "Unverified". A story whose source link is a bare homepage, or a sponsored or webinar page,
can't be a Must read (`editorial.weak_lead`).

## 4d. The pre-send fact check (since v0.2.33)
Steven, 2026-10-30, after a wrong agency name ("CDIC" for the Government of Canada) went out and was corrected
later: check before sending, not after. Once the draft is written, and before the audio, the takes email and the
send, `pipeline/audit.presend` checks every factual sentence of the top section, the What happened lines and Worth
knowing (up to 24) against that story's own source texts, with the same verdicts as the accuracy audit.
Sentences naming an acronym no source contains go first, and the model is told which names are missing.

1. **A wider look.** Excerpts are ranked, best match first (4,800 characters per claim). A passage counts by the
   claim's names and figures, amounts with their units ("$1 million"), its rarer lowercase words and any quoted
   phrase (a quote match ranks first); sentences are split at a footnote number after the full stop too, and a long
   passage is cut around its first match (`audit._excerpt`, v0.2.74: a claim about Lean's "sorry" used to match every
   paragraph naming Lean). A claim the sources
   "don't address" is looked at again with up to 12,000 characters of them before anything else happens.
2. **A source we didn't cite.** A claim still partly right, contradicted or not found gets a search
   (`factsearch.pages_for`: Bing News then web RSS, free, no account; at most 6 per edition). Only live pages
   fetched now count, and only if they name the claim's main name and also a second name or a figure from it; a
   homepage or section front never counts (v0.2.34). Government and regulator pages come first. The claim is
   checked again with them.
3. **The rewrite.** A partly-right or contradicted line is rewritten (prompt `audit_fix.md`) to what the cited
   sources and found pages say, preferring a primary source when they differ. It keeps its label and every link;
   it may add **one** link, and only to a page found in step 2; that page also joins the story's Sources line.
   A rewrite narrows the original claim and never swaps in a different one; it may come back empty, and then
   Steven decides. Anything else is refused.
4. **A second judge.** The rewritten line is checked by a different model (`llm.stages.judge2`, the local model by
   default), so the model that rewrote it doesn't grade it, one claim per call, falling back to the first model if
   it doesn't answer. A rewrite is kept only when this check confirms it; otherwise it is undone and goes to Steven
   ("rewrite not confirmed"). The accuracy audit uses that model too.
5. **Steven.** What still doesn't hold (a refused rewrite, a re-check that fails, a name no source has) goes to
   him in the takes email as a numbered choice (4f), while the edition is held. Names aren't cut automatically; figures
   still are (section 3).

Saved in `data/audit/DAY-presend.json`. The day page ends with a **Notes** footnote: when the check ran, how many
lines it rewrote and how many with a newly cited source, and every later correction with its date and time (ET).
A corrected page also has a one-line pointer at the top. `analysis.presend_check: false` turns it off.

## 4e. The deep dive, before it is recorded (since v0.2.33)
Facts only (v0.2.44): a sentence that frames a reading ("the AI-realist reading says…"), imagines an example
("Picture a startup…") or gives our view is not checked (`audit.dd_framing`); in How people read it, only a sentence
that attributes a view to someone is. On 10-31, most of the 12 held items were of that kind.
The same check runs on the deep dive's script (`audit.check_sections`, from `deepdive.run` after the script checks
of section 3), turn by turn, so a two-voice script whose turns share a section keeps every turn (v0.2.36): up to 24 sentences of Why today, Plainly, the evidence and How people read it (So what and What to
watch are analysis), names no source has first, against the dive's sources (archived stories plus the live pages
it cites). Since v0.2.74 every open source is read (up to 12, each up to 120,000 characters; was 8 at 20,000): an
arXiv abstract page is read as the paper (its HTML version, else the PDF) and a PDF as its text
(`deepdive.source_text`, `pdf_text`), because the writer cites a paper's body, not its abstract. The writer marks its
own conclusions, summaries and counts as ours ("Our read is that...") rather than stating them as sourced facts, and
those are not checked. Not found → a wider look → a search; partly right or contradicted → the sentence rewritten as one plain
spoken sentence (prompt `audit_fix_spoken.md`: no links or markup, passes the audio rules, may say "according to
…" for a found page); the second model re-checks it; a found page whose fix checks out joins the dive's Sources.
The script checks run again over the result. Saved in `data/audit/DAY-deepdive.json`.

What's left for Steven appears in tomorrow's **draft Doc** ("Fact check: please look", above Steven's take; he
answers in Notes for the editor, and the morning revision is checked again) and in the takes email (4f). The deep-dive
page ends with the same Notes footnote. `deepdive.fact_check: false` turns it off.

Passages by meaning (12-20, `semantic.py`, off until `factcheck.semantic.enabled`): a small local embedding model
(Ollama `qwen3-embedding:0.6b`) ranks every source passage by its closeness in meaning to the sentence, and the
closest go to the judge first, ahead of the passages found by words and figures. It finds support a source states in
other words. Local and free; if Ollama or the model is missing, the check falls back to words only and says so.

## 4f. Choices in the takes email (since v0.2.55)
Steven, 2026-11-04: everything the checks found reaches him before the edition is sent. The pre-send check (4d),
the deep-dive check (4e) and the accuracy audit, which now runs before the takes email when there is a takes step,
are listed at the bottom of the takes email as F1, F2 … (`pipeline/factopts.py`). A line the check already rewrote:
A keep the rewrite, B go back to the original. A line to look at: A keep as written, B use the proposed rewrite
(re-checked), C cut it. Each has a recommendation. He answers in the same reply as his takes ("F1: B"); an item he
doesn't answer gets the recommendation. The choices are applied to the edition and the deep dive before
publishing, and the podcast is re-recorded if what it says changed. Saved in `data/audit/DAY-decisions.json`.

## 4g. The fidelity gate (since 12-15)
The scorecard reported "Quotes not found in sources" and "Figures in no source" while editions went out (critic
12-12). Most of those had in fact been handled (figures cut at the write stage, quote marks removed), but two kinds
did ship: a bold lead kept a figure whose sentence the trace had cut (12-12 "Salesforce in talks to acquire Noma
Security for $1.6B–$1.7B.", the outlet said "up to $1.7 billion"), and a check that ran before a later rewrite
couldn't see what the rewrite added. So after the pre-send check (4d) and the deep-dive alignment (4b), and before
the audio, the takes email and the send, `pipeline/fidelity.gate` checks the finished draft once more:

- every quotation against the stories' sources and the pages the line links to (rules as in section 3);
- every figure with `factcheck.check(leads=True)`: as in section 3, plus a headline or bold lead loses a figure that
  no source, no search and not its own link's URL (the outlet's headline) carries ("Nord Quantique raises $34M
  Series A extension" -> "Nord Quantique raises a Series A extension"). A figure the write stage found on the web
  is found again on the page its sentence now links to.

Each cut and paraphrase is logged in `data/audit/DAY-fidelity.json` and the run log. Analysis lines are still only
flagged (their figures may be computed). Nothing here blocks the send. `analysis.fidelity_gate: false` turns it off.

## 4h. Headlines that match their own evidence (since 12-15)
12-12 ran "Horizon Surgical Systems' Polaris robot achieves 5-micron precision in cataract surgery" over an Evidence
check of "Overstated. The precision and outcome claims are the CEO's own and were not measured in the study"; 12-11
ran "Anthropic raises its AI R&D and misalignment risk ratings" over "Misalignment risk stays rated 'low'". The body
was right both times, and the line readers see first wasn't. `pipeline/headcheck.py` puts each Must read to the
local model (`llm.local`), with its headline, its line in Today in 30 seconds, What happened, Evidence check and Our
read. The model only extracts; the code decides:

- the headline fails when the model splits it into statements, marks one as contradicted, and the sentence it quotes
  for that is really in What happened; or when the Evidence check says Overstated or Unsupported, the model says the
  headline states that disputed claim as fact, and the headline hedges nothing ("says", "claims", "reportedly",
  "may"...);
- the summary line fails the same two ways.

A failing headline is first rewritten deterministically when its verdict allows and its form fits ("<Company>'s
<product> <verb>s" -> "<Company> says its <product> <verb>s"), else by one local-model rewrite; either is checked
again and kept only if it passes, adds no figure or name the story doesn't have, and keeps every hedge the old line
had. A failing summary line gets one rewrite under the same rules. What still fails is logged for Steven. If the
local model is down, the edition goes out unchecked and the record says so. Saved in `data/audit/DAY-headcheck.json`.
`analysis.headline_check: false` turns it off; `analysis.headline_check_think` (default true) lets the model reason
first, which it needs to split "A and B" headlines (about 1-2 minutes a story).

**Figures against the item's own body, and verdicts from evidence type (weekly review 12-25, problems 1 and 2).** The
headline check's model step missed 12-24 #2 "Palo Alto Networks acquires Terra Security for $550M" over "for an
undisclosed sum; Calcalist reported $550M" (its record even listed "$550M" as disputed). Two deterministic passes now
run first, on the finished draft:

- `verdicts.fix_md` (`pipeline/verdicts.py`): a Must read whose Evidence check or case against says the numbers are
  the claimant's own ("self-reported", "self-measured", "Every number is OpenAI's own") is labelled Self-reported; one
  that is a bare headline or teaser ("bare headline teaser", "appears only as a linked headline", "one-sentence item")
  is labelled Unverified and listed in the record's `demote` (the selection decides the demotion). Overstated,
  Unsupported and Too early stay. A repeated verdict word goes ("Self-reported. Self-reported incident ..."). The
  render step applies the same rule (`editorial.critical_line`) and archives `evidence_type` and `demote` per story.
- `headcheck.check_figures`: every figure (money, %, multiples, counts, GW) in a Must read headline or a Worth knowing
  or Money bold lead must be in that item's own text (body, byline, sources and their links' URL words), normalised
  ($58.1B = 58.1 billion). A miss is fixed by swapping in the body's figure when it has exactly one of the same kind
  and scale, else by dropping the figure's clause where safe ("for $X", "at a $X valuation"), else by one
  local-model rewrite checked by the same rules (no new figure or name, hedges kept). A money figure the body calls
  undisclosed or only reported becomes "a reported $X". A figure the body gives as planned or committed ("committed
  capacity at ~34GW"), and a headline stating what the body calls untested ("Jet-engine use remains untested"), go
  to the rewrite. What is left is logged for Steven. A lead-only Money or Worth knowing bullet (the outlet's own
  headline, nothing else) is skipped. `analysis.headline_figures: false` turns it off.

The model step also uses its "disputed" answer whatever the verdict: a headline that states as fact a claim the body
labels untested, undisclosed, unconfirmed or only reported fails when the disputed claim is in the headline.

## 4h2. The write-time claim check (experiment 12-17; on since Steven, 12-18)

Every line it changes (rewritten, narrowed or a sentence dropped) is saved in `data/audit/DAY-claimcheck.json` and
listed for Steven in the takes email as a fact-check item before sending: A keep the change (the recommendation),
B go back to the original wording.

`pipeline/claimcheck.py` runs in the write stage, before the figure check and long before the pre-send check: each
factual sentence is checked against its own story's source excerpts (the `audit` prompt), in two strengths.
The top section and each Must read's What happened: an unsupported sentence (partly, contradicted, not found) is
rewritten to what the sources say (`audit_fix`, kept only under the pre-send guards: same label and links, nothing
added the sources don't have), else dropped when the line keeps another sentence and no link is lost.
The analysis lines (Our read, The case for/against, Our lean, For early-stage, the other-lens views): only sentences
with a figure, name, date or quote are checked, and only "partly" or "contradicted" acts ("not found" never does:
sources don't state implications). The line is narrowed by `claim_narrow`, which fixes or removes just that specific;
a rewrite that is longer, keeps under 70% of the words or brings in more than three new ones is refused, and the
sentence is then left for the pre-send check, never dropped (the first version swapped in different points and cost
the analysis depth; docs/experiments/claimscheck-narrow-2026-12-17.md). Opinion sentences ("We think...") are not
checked. `analysis.claim_check: true` turns it on.

## 4i. The cross-day ledger (since 12-16, on dev)
The critic of 12-12 found the editions disagreeing with themselves across days: 12-11 said "Misalignment risk stays
rated 'low'" and the 12-12 deep dive "Misalignment risk moved from very low to low", both from Anthropic's own
risk-report update; 12-11 told "Next frontier pretraining is delayed until January." as news ten days after 12-01
led on the delay. And "Developing story · day 5 · first in the briefing Dec 4" on Dec 15 counted editions, not days.

Scope (Steven, 12-15): "news and sources are frequently different and change over time". Only the same material
restated is flagged; a figure that changed because the world did is not. `pipeline/ledger.py`, after the headline
check (4h), before the audio and the send:

- **Record.** Every sent edition (a non-test send in the email log; 12-08 was built and never sent) is parsed into
  its factual sentences (top lines, Must read headlines, What happened, Who they are, Worth knowing, In brief,
  Money, the deep dive and its source notes; The case for / The case against are recorded but never count as
  presented-as-new (12-20); never Evidence check, Our read or the views). Each claim keeps its
  entity, predicate, value, source URLs and outlet, the source's own date (raw archive or byline), the day and the
  sentence, in `data/ledger/claims.jsonl`. "Over $1T", "nearly 30%" and "if ... would" figures are kept but never
  held to.
- **Restated as news**: a sentence presented as new (a headline, a top line, a first sentence) whose every claim an
  edition of the last 10 days already carried, in a story not labelled developing. When the whole story is restated
  from the same source, it gets the "Developing story" label; otherwise it is listed. A developing Must read whose
  What happened has no new claim is listed too. Since 12-20, a headline whose figures (two or more) all repeat one
  earlier story is listed too, even when it adds something else ("Databricks raises $4B at $236B, open-sources Unity
  Ontology." on 12-19 after 12-17's Money item); it is never labelled, since the story does carry news.
- **Contradiction**: the same entity and predicate (a revenue, a valuation, a round, a rating, a date...) with a
  different value, from the same source, or from a source not dated after the earlier one, in the last 30 days.
  Listed for Steven ("ledger: for Steven: ...") and never rewritten.
- **Drift** (since 12-20; weekly critic 12-19, suggestion 2): the same fact retold as a different fact, which the
  contradiction check (same predicate, different value) can't see. Listed for Steven, never rewritten, counted in the
  scorecard flags.
  - *Reframed figure*: a percentage with the same entity and value as one of the last 10 days under a different
    predicate, which no edition gave it before. A miss against a target keeps its scope: 12-13's "enterprise sales
    fell 42% short of target" retold on 12-18 as "Q4 revenue is reportedly 42% behind target". Limited to target
    misses and values that aren't multiples of 5 (money anchors and round percentages are too loose; on the 45-day
    replay they only produced the anchor's own mistakes).
  - *Lawsuit grounds*: a suit by the same plaintiff (state attorneys general are one plaintiff) said to be over
    something sharing no word with what an edition of the last 30 days said: 12-16 "over 'ultrahazardous activity'",
    12-19 "State AGs are suing over SB 27 compute caps."
  - Not caught: 12-16's "eight AI developers" (the defendants) against 12-17's "four state attorneys general" (the
    plaintiffs) are two different counts, not one count changed, so neither check can hold them to each other.
  Replay of the last 14 editions (12-06..12-20): 3 flags before, 6 after (the three cases above); 45 editions: 6
  before, 9 after, no new false positive.
- **Legitimate update**: a newer source, or the sentence says so ("again", "revised", "now", "up from"...): recorded
  as superseding the old value; not flagged.
- **Counters**: each "day N · first in the briefing <date>" is recomputed from the archive's thread and fixed in
  place: N counts calendar days since the first appearance (`ledger.day_counter: calendar`, the default; `editions`
  keeps the old count of editions).

Everything is deterministic (no model call). Saved in `data/audit/DAY-ledger.json`; the scorecard shows
"Cross-day contradictions / restatements" (target 0). `ledger.enabled: false` turns it off; `restate_days` (10),
`contradict_days` (30) and `label_restated` (true) are optional. A read-only replay over any archive:
`python -m pipeline.ledger replay --root <checkout> --store <scratch dir> --days 30`.

## 4j. Contradictions inside one edition (since 12-20, on dev)
The critic of 12-19 found single editions denying themselves: 12-19 said GPT-Live-1.2 "ranks #5 (88.3)" in What
happened, while its summary said "Its claimed benchmark lead comes without a published score" and its open question
asked what it scores on the Speech-to-Speech Index; 12-14 said Rubinstein "independently checked" the ERH proof
while the Evidence check said "Self-reported Lean check not independently validated". `consistency.same_edition`
reads each numbered item's What happened line (or a Worth knowing bullet's text) as its facts, and the lines about
that item (inside its block, or linking its number: summary bullets, the day in brief, the Evidence check, the open
question) as claims. It flags "no published score" or a question asking for a score the item gives, "not
independently validated" against "independently checked" (and the reverse), and "not disclosed" against a figure
the item gives. Deterministic, flag only (never a cut or a block), like `cross_day`: logged as "consistency: review:
inside the edition", in `./np consistency`, in the pre-send audit's contradictions and the scorecard's
"Contradictions inside the edition" (target 0). Over the 11-01 to 12-20 archive it flags 12-14 (one) and 12-19 (three).

## 4k. Source links readers can use (since 12-20, on dev)
The critic of 12-19 found links no reader can use: a template page ("current-november-19-2026-template-duplicate-
dont-replace", 12-19; "ainews-template-substack-style", 12-15), the AI Daily Brief homepage as a story's source
(12-18), an `email:010201a2…` id (12-17), and an MIT Technology Review piece whose URL dates it 2026/08/18 run as
news on 12-14. `linkhygiene.py` checks every citation of the selected stories before the editorial writes: a junk
link is replaced by the record's next good link, or dropped with its label kept; a lead whose URL date is more than
21 days old (`link_hygiene.stale_days`) keeps its place but shows its date, since a URL date is a fact while
demoting would hide a story the selection chose. `save_briefing` unlinks any junk link left. Rule-based, no network.
Logged as "link hygiene:", saved in `data/audit/DAY-links.json`; scorecard "Junk or stale-dated source links shown
to readers" (target 0). Over the 12-07 to 12-20 editions it finds 9 junk links and 2 stale-dated items, all real;
the one false positive found on the wider archive (`qwen.ai/blog?id=…`, 11-16) is excluded by rule.

## 5. Privacy gate: the one check that blocks
`links.py`, `mailer.privacy_gate`, `publish.scan_site`, `stages.scrub_private`: private names, the owner's
addresses, board-seat notes and tracker links never leave. Credentials in links (a paid feed's per-reader token, a
gift link's `*_token`) are stripped, and a page that still carries one is refused at publish. A hit removes the text. If anything is still left at
the gate, the send is blocked.

## 6. After shipping
- **Shipped text is fixed** (`pipeline/shipped.py`). Once a day's email has gone out, its page, deep dive and audio
  can change only through a visible correction: after a hand edit, run `./np correct DAY "what changed"`. The note
  shows on the day page and the deep-dive page. A publish that would change a shipped edition without a
  correction is refused.
- **Live check.** After each publish, the newest pages, both feeds and the latest MP3 must answer; 5xx and network
  errors are retried first. If they don't, the previous site is restored and the email waits. If today's page is
  not served after the wait, the GitHub Pages build is checked and an errored build rebuilt once; a page still
  missing holds the email and sends an alert (v0.2.60).
- **Measuring.** The scorecard (`./np quality`) reports what the gates left in the sent edition: "Quotes not found in sources", "Figures in no source" and "Headlines and summaries against their own evidence check" (target 0 each); what they cut is kept beside them (quotes_cut, figures_cut, headlines_fixed). The weekly review
  (`pipeline/review.py`) reads a week of editions side by side and catches what a single day can't, such as two
  days disagreeing about the same fact.

## Commands
```
./np factcheck              dry run on the latest edition: FOUND / CUT / FLAG, nothing edited
./np factcheck 2026-10-13   same for a day
./np factcheck probe "Harvey raised $300M at a $5B valuation." '$5B'    one live search
./np consistency all        first lines vs the body, Agenda roles, cross-day and same-edition flags (dry run)
./np audit deepdive DAY     the deep-dive check (4e) on a recorded dive, as a dry run
./np correct DAY "note"     record a hand edit to a shipped edition (shown on its pages)
./np review weekly          the weekly quality review
```
Deep dives have their own checks (docs/DEEP-DIVES.md): links opened, quotes verified, unsourced $ and % sentences
cut, and the summary and "Why today" lines checked as in section 4.

## Known gaps (next)
- Only "not disclosed" claims are compared across days. Other contradictions between days (different figures for
  the same thing) are left to the weekly review.
- The figure and consistency checks match names, not meaning; the pre-send check (4d) reads meaning, but only up
  to 24 sentences, and Evidence check / Our read / Open questions are analysis and aren't rewritten. The headline
  check (4h) covers Must read headlines and their summary lines only, not Worth knowing leads.
- A claim is only as good as its source: a report that misreads a release passes against that report. The search
  in 4d prefers the primary source, which catches this when the release is findable; otherwise it is caught only
  by the accuracy audit or a reader.

## Cut sentences (since v0.2.48)
On 2026-11-01 the board-seat scrubber removed "a disclosure." from the middle of a deep-dive sentence ("a joke on a
recording, not a disclosure. But...") and left "not But". The scrubber now removes that lead-in only at the start of a
sentence, and the deep dive's script check lists any sentence that looks cut short (`deepdive.broken_sentence`) in its
notes, so it is fixed before recording.
