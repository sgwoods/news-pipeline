# Changelog

Releases of the AI Briefing pipeline. Versions are `0.MINOR.PATCH` while in beta: a MINOR release adds features,
a PATCH release fixes problems. Changes are built and tested on a development branch and reach production
together as a release (docs/plans/release-process.md).


## v0.2.91-beta · 2026-12-25
- **Modelled guests, staging only** (Steven, 12-23 "1 yes" to the form; 12-24 "1 yes 2 yes 3 yes 4 yes 5 yes",
  "Call him Rowan", "go ahead"): a 60-90 s deep-dive segment, after the readings, where a recurring fictional fan of a
  tracked voice sums up a recent published appearance (pipeline/modelguest.py, pipeline/guestspeakers.py,
  prompts/modelguest.md). Host and guest are identified from the title, the description and the introduction;
  quotes come only from passages attributed to the guest with high confidence, each checked verbatim against the
  source. The host says every time that the fan is fictional and names the show and date. The fan has a stock voice
  of its own (Rowan, am_fenrir, for Andrej Karpathy). config `modelguest` (`public: false`): production never makes
  a segment; staging trials only, until Steven OKs a public version.
- **Quality push, weekly review 12-25 problems 1-5** (Steven, 12-25: "one goal for this week is a massive move on
  quality as well to get comparable to the top 2-4 alternatives"; replayed over the 12-15..12-25 editions):
  - Headline figures checked against the item's own body in Must read, Worth knowing and Money
    (`headcheck.check_figures`): the body's figure is swapped in, the clause dropped, or "a reported $X"; else one
    local-model rewrite; else logged. 6 fixed and 4 logged in the replay (12-23 "$70B" -> "$58.1B"; 12-24 "for $550M"
    -> "for a reported $550M").
  - Verdict from evidence type (`pipeline/verdicts.py`): claimant-only -> Self-reported, headline-only -> Unverified
    (flagged for demotion); a repeated verdict word is dropped. 8 verdicts changed in the replay.
  - Link and pipeline debris out of public copy (`links.py`, `written.lint_debris`, `chartday.py`): tracking
    parameters (rcm, utm_*...) stripped; LinkedIn posts and "Shared internally" links never published; template,
    column and signup slugs dropped; "(House view: ...)" and "The item is ..." removed; bylines at most 4 outlets;
    Chart of the day only for a real chart. Replay: 5 private links, 9 junk slugs, 32 House view tags, 3 fake charts.
  - Structure (`selection.py`): at least 1 Must read (2 when eligible; 12-25 had none); a Must read needs a primary
    source, report or hands-on test, and a What happened and Sources line (repaired or demoted); sources older than
    48 hours are dated; a day-2+ story with no new record goes to In brief as "No change".
  - Podcast: episode minutes read from the MP3 and an alert outside 6.4-10 min (never blocks); Techmeme credits
    resolved to the underlying outlet aloud; the intro ends with the day's diligence question, and the close drops a
    question about a story that was never spoken.
- **Word cap keeps at least 2 Worth knowing items** (Steven, 12-24 "go ahead"; tests "1. yes"): the cap's floor now
  matches editorial.fit, and long Must reads lose their optional lines instead. On 12-24 five long Must reads left
  Worth knowing empty, which stopped two ships at the staging compare.

## v0.2.90-beta · 2026-12-24
- **Holiday greetings** (Steven, 12-24: "tomorrow is christmas - we should probably have a bit of a jingle or something
  at the top of the newsletter, podcast and what not"): `holidays:` in config.yaml, keyed by month-day so it recurs
  ("12-25" for now). On the day the daily briefing's audio opens with a short bell motif (the opening phrase of
  "Jingle Bells", Pierpont 1857, public domain, synthesised in pipeline/sonic.py) before the sound logo, and the host
  says one greeting line before the usual intro; the email and the edition's web page carry one greeting line at the
  top. The text is inserted as written (no model call). The deep dive is unchanged, so the combined episode greets
  once. Any other day is byte-for-byte as before. docs/OPERATIONS.md: how to add a holiday.

## v0.2.89-beta · 2026-12-24
- **Late runs never block the morning edition** (12-24 incident: the 23:30 run ran 9.5 h and the edition went out at
  11:25). Cause: the Mac was on battery overnight (42%→10%), and `caffeinate -s` only holds it awake on AC, so work
  ran in ~20 s DarkWakes every ~16 min. Now: overnight runs stop at `schedule.overnight_deadline` (04:30; unreached
  items are left for the 05:00 run); the 05:00 run stops a leftover run from before its start and alerts ("late");
  the morning check alerts when a run is still going and no edition exists; an overnight run that starts on battery
  alerts ("power"). docs/SETUP.md: keep the Mac on its charger overnight (Steven, 12-24: "5 yes").
- **No double email**: the send takes a machine-wide lock around its "already sent?" check, and
  `./np release-check approve` no longer starts a held-edition publish and send while today's daily run is still going
  (12-24: an approve during the daily publish started a second publish and send).
- **Push timeouts that end**: every site and backup push has a timeout and kills its whole process group (12-24: the
  `previous` push hung 23 min and its orphaned git helpers held the run another 5).
- The guest-sweep tests skip without perspective.md, so the public code export passes (0.2.88's export was refused).

## v0.2.88-beta · 2026-12-23
- **Guest sweep** (Steven, 12-22: "for Karpathy we should search regularly for other sources he is quoted or talks";
  plan and OKs docs/plans/guest-sweep.md): where tracked voices speak on others' shows. Daily at the first overnight
  slot after midnight: the RSS of 24 scan-list YouTube channels (a tracked person named in full; on a host's own
  channel only guest-form titles), Steven's AI Podcasts playlist (new entries are his picks, credited to the channel),
  and a YouTube search by name for the voices whose perspective.md "Where" says guest appearances or interviews.
  Sundays: Pod Engine's free tier, five voices in rotation, links taken from the show's own feed and checked live.
  Vetted finds enter the day's items with captions as text; the rest wait on the Record page ("Guest appearances")
  until accepted. Namesakes need AI context; YouTube's bot check is retried once and reported as a failed pass (alert
  "guests"). `./np sources guests`.
- **X-Relay follow-ups**: the public code export skips the X-Relay fixture tests (the 0.2.87 public push was
  refused); cap 600 posts a day; local times on the Sources page.
- **SocialData as X-Relay's paid backup** (Steven, 12-23: "1 yes"; $10 balance): used for a list only after every free
  instance failed, at most 300 posts a day, $1.50 a month, each list once per 12 hours; the daily balance on the
  Sources page and an alert at a week left at the 30-day rate.

## v0.2.87-beta · 2026-12-23
- **X-Relay** (Steven, 12-23: "2. yes on list feeds first. 3. backup current yes", "we are going to fix twitter access
  TODAY"; brief docs/plans/x-relay-brief.md): every fetch reads Steven's X lists, one list-RSS request per list, from
  a pool of public Nitter instances (x.yaml `instances` plus those status.d420.de shows healthy with RSS and that
  answer our own test, refreshed daily). Lists are spread over the pool and fall through a failing instance; each list
  at most every 3 hours, 36 hours on a first read, 400 posts a day at most. Reads are pull files the fetch already
  imports; their members are not read again one account at a time. X-Relay block on the Sources page (pool, lists,
  last read, posts, failures); one "X-Relay could not read any X list" alert a day when every list fails;
  `./np x relay`. Trial: 6 lists, 365 posts, 4 instances. At 05:00 that day every configured mirror was dead.
- **The 04:00 Chrome list read is off** (brief stage 0, Steven "2 yes"): `x_browser.enabled: false`, service `xread`
  removed; the importer and the bookmarklet stay. Its fix plan is kept: docs/plans/x-browser-fix.md.
- x.yaml mirrors (production, 12-23, Steven "1 yes"): xcopy.uk and ruf.st replace five dead ones.

## v0.2.86-beta · 2026-12-22
- **A public status page** (Steven, 12-22: "1 yes 2 yes 3 yes"): `status/` on the site, linked from every footer and
  the project hub. The latest edition, podcast episode and deep dive; the last 30 days (editions published, on time
  by 07:00 ET since the 06:30 send began on 12-18, deep dives, a strip of the days with misses and late days shown);
  accuracy (claims checked before sending, lines rewritten, the spot check after sending, corrections); and the
  running release. Never audience numbers, sources, the queue, alerts or settings.
- **A deep dive that comes back without sources is asked for again** (12-22: two of four ship rehearsals stopped on
  a writer answer with no sources; the next run was fine). The answer is kept privately for diagnosis.

## v0.2.85-beta · 2026-12-22
- **Following the podcast is promoted and explained** (Steven, 12-22: "promote that ... make sure there is a how-to
  aspect that is simple on the website"). The Slack morning post ends with the one-tap subscribe page and the feed
  address to paste; its deep-dive thread gives the deep-dive feed. The subscribe page opens with "How to listen, in
  three steps", which every page's feed strip links to.
- **The briefing and its deep dive point clearly at each other.** A deep-dive page opens with "Part of the AI Briefing
  for <day>" and a button to that briefing; the briefing shows its deep dive in a box near the top.
- A link check of the whole site: the deep-dive pages' "How we check" link went one folder short; fixed.

## v0.2.84-beta · 2026-12-22
- **The podcast feed address is at the top of every page** (Steven, 12-22: "I cannot find the actual XML that people
  should use - this should be at the top of the pages for the briefing and deep dive"). The home page shows both feed
  addresses, briefing pages the daily show's, deep-dive pages the deep dive's, each with a Copy button and a link to
  one-tap subscribe. The project hub's "Podcast feed" button opens the subscribe page instead of the raw XML, and a
  "Deep-dive feed" button joins it.

## v0.2.83-beta · 2026-12-22
- **Claude Code's sign-in end date is watched ahead** (Steven, 12-22: "add the signin warning well in advance").
  The Home board's Claude CLI tile shows the earliest end date and turns amber 7 days ahead; 2 days ahead the
  evening check sends an action-needed email with the steps (`claude auth login`). Only the dates are kept. A
  long-lived `claude setup-token` token in the Keychain (CLAUDE_CODE_OAUTH_TOKEN) is used when set (SETUP step 14).

## v0.2.82-beta · 2026-12-22
- **What the internal AI discussion found worth talking about now counts** (Steven, 12-22). A link shared in the
  discussion channel carries counts only (how many shared it, reactions, thread replies) as a private interest level
  the ranker and story picker weigh; replies in busy threads are private cues. No poster or comment reaches any output.

## v0.2.81-beta · 2026-12-22
- **The morning X read works with X's new page layout** (12-22: found when Steven logged in; posts have no
  time element any more, so a post is dated from its id, and long page reads were cut short). Steven's two new lists,
  AI-Briefing-Discover and AI-Briefing-Build, are read first.

## v0.2.80-beta · 2026-12-21
- **Subscribe buttons open a page in every browser** (12-21: Chrome no longer runs XSLT, so v0.2.78's feed page
  showed raw XML there). The site's subscribe buttons and footer links open `subscribe.html`: both shows, one-click
  Apple Podcasts / Overcast / Pocket Casts links and the feed addresses with copy buttons. The feeds keep their URLs.

## v0.2.79-beta · 2026-12-21
- **X read again, from Steven's own lists** (Steven, 12-21: "shall we do B, and A plus C as you suggest"). A
  dedicated, logged-in Chrome profile reads his X lists once each morning before the 05:00 run, at a person's pace,
  inside hard limits (6 page loads, 400 posts, stop at any warning; two stops in a week turn it off), and a
  bookmarklet saves a list by hand. The 05:00 fetch imports both. `./np x login | browser-read [--test] | bookmarklet
  | pulls`; service `xread`; docs/OPERATIONS.md "X", docs/research/x-reading-2026-12-21.md.
- **A stale X reader is a failure, with an alert** (12-21: x.com stopped serving posts to the logged-out reader on
  12-18; it kept answering from its cache, every account looked "ok", and no new X post reached an edition for
  three days). A reply marked "serving cached items" now fails the account; when the first account is stale the X
  fetch fails and an "X is not being read" alert goes out. docs/OPERATIONS.md "X".

## v0.2.78-beta · 2026-12-21
- **Dead accounts checked weekly, not daily and not never** (Steven, 12-21: "skip them on a daily basis but check
  in on these weekly"). A failed fetch of a weekly / monthly / occasional source now counts as its check, so it is
  tried again one period later; before, a failing weekly source was due every day. The lookback still runs from the
  last fetch that answered. The three X list members that 502 on every run move from x.yaml `skip:` to weekly.
- **A weekly search for the people we track but don't read** (Steven, 12-21: "be proactive weekly to try to see
  if we can find sources for these people ... Substack, BlueSky, Twitter, Company materials"). Before the Sunday
  review, `peoplesources.py` lists skipped, failing and never-read tracked people, searches Bluesky and Substack by
  exact name, verifies each hit live, and the review's new section 7 searches the rest. `./np sources people`.
  First run: verified candidates for two of the four skipped X accounts.
- **No more dead air between speakers** (Steven, 12-21: "inappropriate breaks (Bella addressing Michael in
  one case)"). Kokoro's own ~0.4 s edge silence is trimmed from every clip, and turns of one exchange get a
  ~0.5 s pause (was ~2.1 s); the dive prompts keep names to the start of a turn, at most twice. docs/DEEP-DIVES.md.
- **The podcast feeds open as a page in a browser** (Steven, 12-21: the "Subscribe to the deep dives" and "The daily
  show" buttons showed raw XML). `podcast.xml` and `deepdive.xml` now carry an `xml-stylesheet` instruction and the
  site publishes `feed.xsl` beside them: the show, "this is a podcast feed" with the address and a copy button,
  one-click Apple Podcasts / Overcast / Pocket Casts links, and the latest episodes with a player. Same URLs, same RSS
  for podcast apps. New `pipeline/feedpage.py`; `tests/test_feed_page_1221.py`.
- **An approval always reaches Steven** (12-20: release-window 122525 waited 12:25 to 19:00+; the ntfy link
  never went out, yet the Mac dialog stayed the 90 s phone-mode one). The short dialog now needs a phone link sent
  for that job today; otherwise the long dialog. A failed send records `phone_check: "phone link not sent: <reason>"`
  (ntfy now says why: HTTP status, no topics; topic names scrubbed) and Needs you shows it.
- **Claude usage in the weekly review** (Steven, 12-20: "1 yes 2 yes", from the 12-15 `/usage` snapshot). The
  project review reads the latest two snapshots (docs/research/claude-code-usage-*.md, pasted by Steven each Sunday)
  and reports the trend and the risk to the pipeline's `claude -p` runs; CLAUDE.md gains "Session hygiene" (fresh
  session daily, one per task, routine subagents on Sonnet, at most 3 threads); docs/OPERATIONS.md "Claude usage".
- **One source, one cap, In brief included** (12-20: four In brief lines from one Bluesky account, The AI Prism).
  The per-source caps counted records, so a cluster of one account's own posts passed as multi-source and skipped
  both caps, and Claude's selection filled In brief and Money without the per-edition cap. Now a story with one
  source name counts as single-source (`editorial.one_source`, also its "single-source" flag), and
  `max_items_per_source` (3) holds across the edition; the surplus stays in the dashboard. Replay of 12-14..12-20:
  one line moves (12-20). Tests: test_source_cap_1220.
- **Public export tests** (12-20: the v0.2.77 public push was refused): two new 12-20 tests skip when
  `pipeline/company.py` or `config.yaml` is absent, as in the public export.

## v0.2.77-beta · 2026-12-20
- **Deep dive survives a bad afternoon** (weekly critic 12-19, suggestion 9C: 12-16 ENOTFOUND at 15:30, no 12-17
  dive). A network, usage-limit or timeout failure keeps the topic scheduled (was: marked failed, a second topic
  burnt), is logged, and the 21:00/23:00 evening check redrafts it once (`deepdive.retry_advance`); a topic failure
  falls back to the top banked explainer in Up next; the 05:00 run records why it had no draft. Tests:
  test_dive_fallback_1220.
- **Repeated figures said shorter** (weekly critic 12-19, suggestion 6B). `numround.py`, before the figures are put in
  words (pronauto.finalize, briefing and deep dive): within a story, a figure with 3+ significant digits is exact the
  first time and rounded after ("385 repositories" -> "nearly 400 repositories"); a round dollar figure the episode
  says 3+ times drops its currency later ("Oracle's 45 billion of customer hardware", "that 1 trillion"). Spoken only:
  script.md and the edition stay exact; takes, quotes, hedged figures, ranges, prices, years untouched. On the last
  7 scripts: 10 spans changed, exact repeats 23 -> 13. `audio.round_repeats: false` turns it off. Tests:
  test_spoken_rounding_1220.
- **Deep dive length budget** (weekly critic 12-19, suggestion 4). Over `deepdive.max_spoken_words` (default 1700, a ceiling
  ~10 min) a daily dive is trimmed before recording by leaving out whole paragraphs, then whole exchanges, lowest
  value first; the opening, each part's point, the sceptic's turns, the close and Steven's take stay. Deterministic,
  and a failed trim records the script as written. Flagship budget 3300 (its 22 min). Tests: test_dive_length_1220.
- **Must read diet** (weekly critic 12-19, suggestion 8, craft: focus). A boilerplate Agenda line (a neutral-stance
  note naming no incentive: 12-15 "TechCrunch reporting neutral but may amplify Oracle's narrative without deeper
  scrutiny") is left out at render and in `written.must_diet`, and the summarize prompt asks for the incentive or
  nothing (23 of 72 distinct Agenda lines since October). An item's analysis past `analysis.must_words` (130; What
  happened, Sources and the lead's case for and against aside) loses optional fields, lowest first: another lens, Who
  they are, Our lean when it restates Our read, the deciding question, Our lean; never the Evidence check, Our read,
  For early-stage or Steven's take. Last 7 editions (12-13 to 12-19, 25 items): analysis mean 121 -> 116 words, the
  longest 197 -> 167; 8 lines cut (4 Agenda, 3 Our lean, 1 deciding question). The Must read count (5 on 12-15 and
  12-16, 4 on 12-17 and 12-18) was within the profile's `max_must_read: 5`, not a bug. Tests:
  tests/test_must_read_diet_1220.py.
- **Source links readers can use** (weekly critic 12-19, suggestion 3). `linkhygiene.py` replaces a junk citation
  (template or duplicate page, `email:` id, homepage or section front, redirect stub) with the item's next good link
  or drops the link and keeps the text; an item whose URL is dated over 21 days before the edition shows that date.
  Saved in `data/audit/DAY-links.json`; scorecard "Junk or stale-dated source links shown to readers". Over 12-07 to
  12-20: 9 junk links and 2 stale-dated items caught, no false positives.
- **Ledger: cross-day drift** (weekly critic 12-19, suggestion 2): `pipeline/ledger.py` now flags a figure retold as
  a different fact (12-13 "enterprise sales fell 42% short of target" -> 12-18 "Q4 revenue is reportedly 42% behind
  target"), a lawsuit retold over different grounds (12-16 "ultrahazardous activity" -> 12-19 "SB 27 compute caps"),
  and a headline whose figures all repeat an earlier story with no developing label (Databricks $4B at $236B, 12-17
  -> 12-19). Target misses carry their scope; top lines citing a Worth knowing item get its entity; The case for /
  against are recorded. Flag only, never rewritten. Replay: 14 editions 3 -> 6 flags, 45 editions 6 -> 9, no new false
  positive (docs/FACT-CHECKING.md 4i). Tests: tests/test_ledger_drift_1220.py.
- **Spoken-text fixes (weekly critic 12-19, delivery):** `speech.spoken(..., phonemes=True)` on the voicing paths
  (`pronauto.finalize`, company episodes) spells A-acronyms the table lacks with the A as `[Ay](/ˈA/)` and a plural's
  last letter as phonemes (a bare "Ay" was read "eye": "API" heard "I P I"); "$600M ARR" -> "six hundred million
  dollars in annual recurring revenue" (12-17 said "dollars Ay R R"); amounts under a dollar in cents ("$0.105 to
  $0.60" -> "ten point five to sixty cents", 12-18 said "zero point one zero five dollars" four times); "one cent",
  "one dollar twenty". Daily dives re-recorded after a fact-check choice keep the daily opener ("deep dive ... Michael
  stays on to test the evidence"), not the flagship's "weekly deep dive" (`deepdive.dive_opener`). Over the last 7
  briefings and dives only those 15 spans change (12-17 ARR x3, 12-18 prices). New tests/test_spoken_norm_1220.py.
- **Podcast frame: less repetition, why it matters sooner** (weekly critic 12-19, suggestions 5 and 7). The AI
  disclosure, the sign-off and the deep-dive hand-off rotate through 8 wordings by date (no repeat within 7 days; the
  disclosure's meaning unchanged). A cold open whose figures reappear in the intro's first two sentences is dropped
  after the script is written (12-19 would have lost its $2T/$1T teaser). Spoken stories now go fact, why investors
  or builders care, how solid, our view, early-stage. Tests: tests/test_audio_frame_1220.py.

## v0.2.76-beta · 2026-12-20
- **Claude Code pinned to 2.1.353** (weekly review 12-20, candidate 1; Steven: "on 1 yes"): 2.1.352-2.1.353 fix
  `claude -p` returning part of an answer or nothing. Rehearsed 12-20: the compare was "same shape as production",
  31 calls, 0 failures. Installed in ~/.local/share/claude-code-pipeline (docs/SETUP.md 2b); if that install is
  missing, `claude` on PATH. `claude_api.model` updated from the retired claude-sonnet-4-5 (the API stays unused).
- **Situation room: compute now** (Steven, 12-20: "where in the situation room does it show active compute
  activities, agents, processes"): Running now shows the local model loaded, memory free, CPU load and claude -p
  calls in flight, and a table of the pipeline's processes.
- **The deep dive's fact check finds what the writer used** (weekly review 12-20; Steven: "2, yes when you can"):
  passages are ranked by meaning too (a small local embedding model, `qwen3-embedding:0.6b`), and up to 20 sources
  are kept and read instead of 12; the writer is told a fact from a page it doesn't list will be held back. The 12-21
  test draft (same topic as the morning's 6 of 17): 14 of 19 sentences backed by a source, 2 held for Steven; the
  12-22 test draft: 16 of 22, 4 held.
- **Contradictions inside one edition** (weekly critic 12-19, item 1, option A, flag only). `consistency.same_edition`
  compares each item's What happened with the edition's other lines about it: 12-19's "ranks #5 (88.3)" against "Its
  claimed benchmark lead comes without a published score", 12-14's "independently checked" against "Self-reported
  Lean check not independently validated". Logged with the cross-day check, shown in `./np consistency`, the pre-send
  audit and the scorecard ("Contradictions inside the edition"). Over 11-01 to 12-20: 4 flags, on 12-14 and 12-19.

## v0.2.75-beta · 2026-12-20
- **The situation room** (Steven, 12-20: "a dashboard that is running locally that shows the status of key metrics
  like a 'situation room' would"; "lets get it running and iterate"). `/room` on the dashboard: the daily launch
  first (on time, 7 days back and 3 ahead, what got in the way), the weekly critic and its characteristics, the deep
  dive's share of sentences backed by a source, readers and compute; running now (the run, the queue job and its log
  tail, agents and their goals, processes, work trees; every 15 seconds), goals with progress, built-not-shipped work
  and open decisions, the roadmap, and what shipped and why. `./np agents start|stop` records who works on what.
- **The daily launch comes first** (Steven: "4. yes asap"): protected files changed outside a release no longer hold
  the morning edition. They are set aside in data/state/held-changes/ and the last release's versions put back, with
  an alert; the edition runs on released code.
- **A weekly project review** (Steven: "evaluate the project ... at least weekly"): Sundays after the 15:30 draft, one
  `claude -p` call with web search proposes experiments, model changes and approaches, each with a pass/fail test;
  emailed to Steven. `./np scout`. The first: docs/research/review-2026-12-20.md.
- **Goals:** out on time every day (first), deep dive 60% backed by a source, and 25 confirmed readers, with
  promotion only once the 65 critic goal holds (Steven: "we need to be at a point of quality that justifies pushing
  the newsletter").

## v0.2.74-beta · 2026-12-20
- **The deep dive's fact check reads what the writer read** (Steven, 12-20: "3. yes" to a source-backed dive).
  Sentences were held for Steven as "not found" although their sources said them: only 8 of up to 12 sources were
  read, each cut at 20,000 characters; an arXiv link was read as its abstract, not the paper; and passages were found
  only by capitalised words and figures, so a sentence about Lean's "sorry" matched every paragraph naming Lean. Now
  every open source is read (up to 120,000 characters, papers and PDFs as text), and passages are found by their
  words, amounts and quoted phrases, across footnote numbers. The writer marks its own conclusions as ours instead
  of stating them as sourced facts. Replays: 12-20 11 -> 13 of 18 supported; the 12-21 draft 7 -> 4-6 held.

## v0.2.73-beta · 2026-12-20
- **Three explainers always waiting in Up next** (Steven, 12-20: "yes and do this always"): the newest strong
  explainer suggestions join the end of the queue whenever fewer than three are waiting; your order is kept.
- **A wider topic search for the deep dive** (Steven: "there is more than enough topical advances and news daily to
  do dozens of deep dives"): eight candidates a day instead of five, at least three of them explainers, drawn from
  the whole week (Worth knowing too, not only Must reads) and seven new standing themes in Steven's words:
  recursive self-improvement, AI in science, lab model differences and cost trends, sovereignty, release pacing
  versus internal use, security and government response, and access to compute and funding outside the big labs.
- **The mini-critic gate is a % drop** (Steven: "1. yes"): a ship stops when dev scores 12% or more below
  production on the same day, past the noise (was 8 points).
- **Two sign-up reminders, then stop** (Steven, 12-19: "yes but dont delete - we want track sign up not confirmed"):
  a reminder two days after sign-up and a last one at a week; 14 days after sign-up, with nothing sent for a week, the
  sign-up is marked expired and kept in the sheet, so unconfirmed sign-ups stay counted. Was one a week until expiry.
- Tests: the mail script checks read through tests/gs.py (spacing, quotes and layout free; Steven, 12-19: "yes go
  ahead"). Callback names, tokens, the key check before an action and escaping are still checked exactly.

## v0.2.72-beta · 2026-12-19
- **A release window for weekends and focus days** (Steven, 12-19: "we probably need a process to push work and
  repairs through more frequently on weekends or on days I commit a lot of time"). `./np release-window open "why"`;
  Steven approves it with a tap. Until 20:00, up to 3 ships go on any day, never over the 15:30 run, with a no-send
  canary rebuild passing between ships. `status` and `close` too.
- **The mini-critic stops a ship only on a dramatic drop** (Steven: "dont gate it unless its dramatic"): dev 8 or
  more points below production on the same day, past the noise. Smaller differences stay reported only.
- Docs: ARCHITECTURE and FACT-CHECKING describe the acronym check before voicing (`./np pronounce check`), the
  listen check reading through respellings, and chart credits taking outlet names from sources.yaml.

## v0.2.71-beta · 2026-12-19
- **The deep dive explains again** (Steven, 12-19: "get the deep dive going with good quality asap"). From 12-15
  the rule that a dive needs a news hook from the past week made every topic a second take on a recent Must read
  (OpenAI's enterprise stall, Skydive's 26x claim, AI attacks in the wild); through 12-14 about 70% explained a
  mechanism, a number or a concept. A hook is now a reason to air, not a filter: after two news reactions in seven
  days an explainer rated 4+ is preferred, and the pick prompt asks for four of seven explainers and no recap of a
  Must read from the past three days. An explainer still says it is one.
- **No lost days**: when a topic fails (no live sources, the writer down) the next topic in Up next is tried once,
  in the morning and in the 15:30 draft. 12-17 was lost to a single topic with no sources.
- **Fact check on a two-voice script**: questions and lines addressed to the other voice are no longer checked as
  claims (6 of the 15 sentences held on 12-19), and a sentence its sources contradict is cut and listed instead of
  recorded. Sentences a cut left without their end are left out.

## v0.2.70-beta · 2026-12-21
- **Acronyms said as their letters** (Steven, 12-19: "API" was spoken "I P I"). pronunciations.yaml spelled the
  letter A as "Ay", which the voice's dictionary doesn't know; the fallback read it "eye" (API, AWS, AMD, AGI and 8
  more). A new lint checks every letter-by-letter entry against the acronym's letter names and found 20 wrong,
  including "GPUs" said "G P us" and the A in FDA/UAE said "uh" (all fixed in the table 12-19). Before voicing, an
  entry that fails is voiced as letters meanwhile and listed in the critic email; researched entries are checked the
  same way; `./np pronounce check` prints the lint and the week's misheard names. The listen check (Whisper) now
  sees through respellings: it had heard "IPI" six times on 12-18 and 12-19 without reporting it.
- **Outlet names**: a chart or link credit takes the outlet's spacing and capitals from sources.yaml when the name
  spells its domain ("The Neuron", was "Theneuron").
- **Cross-day ledger** (quality push item 6; critic of 12-12): every sent edition's checkable claims are kept in
  data/ledger/ with their source, and each new edition is checked against them before the send. An old fact told as
  news is flagged (labelled "Developing story" when the whole story is restated from the same source); the same
  source restated with a different value is listed for Steven, never rewritten; a newer source or an explicit update
  is not flagged. "Developing story · day N" labels now count days since the first appearance (12-15 said "day 5"
  for a story first in the briefing Dec 4). New scorecard check "Cross-day contradictions / restatements"
  (pipeline/ledger.py).
- **Must reads name an opening** (quality push 12-15, item 3): the scorecard check "Our reads naming an
  opportunity" failed on 12 of the last 30 days, but by hand about 55% of Must reads named one; the check read Our
  read only and missed "gain", "favours", "cut ... cost" and the like. It now reads each Must read's Our read and For
  early-stage line as a pair, with a word list checked against 114 hand-labelled pairs from the 11-14 to 12-15
  editions (tests/test_opportunity.py), and the target is half the Must reads (was a quarter of Our reads).
- **The editorial prompt asks for the opening on every Must read** ("THE OPENING"): who gains, a category, a cost
  that falls, a new buyer, never a generic "opportunity for startups"; For early-stage leads with the opening side.
- **Opening check before the send** (pipeline/opportunity.py): when the share is short, the local model writes a For
  early-stage line for up to 2 stories without an opening, kept only if it names one, adds no figure or name and
  keeps its hedges. Proposed in data/audit/DAY-opportunity.json only, until `analysis.opportunity_apply` is set
  (the replay's local-model lines were thinner than the ones they would replace).
- **Selection: lead diversity and primary sources** (quality bundle item 1; content selection is the critic's
  heaviest weight): over a rolling 7 days a company that already led 2 editions leads again only when clearly bigger
  (score 1.0 above the next Must read), and one already in 4 Must reads goes to Worth knowing; nothing is dropped,
  and every move is logged and kept with the day's stories. In the 7 days to 12-15 OpenAI led 4 editions.
- **Cite the original, not the aggregator**: a Must read whose lead is a TechCrunch, Techmeme or newsletter item is
  cited by a primary source or report from its own story, else by a primary page the aggregator links to, checked
  live; the aggregator stays as a "via" link. A lead citing an aggregator gives way to a close one citing the
  original. On the last 30 days' leads, 6 of 17 aggregator leads would have resolved (24 of 46 Must reads).
- **Steven's selection decisions** (12-15, "all recommended"): TechCrunch counts as a report for its own stories and
  as an aggregator only when it summarises a company's announcement (detected from its links and opening
  sentences); no outlet leads more than 2 of 7 days unless clearly bigger; a paywalled report never replaces an
  aggregator citation (a primary source is always preferred); the limits are in config.yaml `selection:`.
- **Scorecard**: "Lead diversity (7 days)" (≤3 of 7 by one company) and "Leads citing a primary source or direct
  report (7 days)" (≥50%). `./np diversity report | replay`: the concentration by week and what the rule would
  have changed, read-only (pipeline/diversity.py).
- **Daily mini-critic** (Steven, 12-15: judge a change the same day, not a week later): `pipeline/minicritic.py` scores
  one edition on the weekly critic's ten characteristics and weights with the free local model (qwen3:30b, reasoning
  on), blended with measures from code (send time, format spec, craft metrics, the pre-send audit). Production is
  scored after the morning send (`data/minicritic/DAY.json`, an informational "Mini-critic (daily)" scorecard line);
  `./np staging compare` reports production against dev as better, worse or within noise and never blocks a ship;
  `./np minicritic DAY [--calibrate | --noise]`. Calibrated against the weekly critic's seven weeks (docs/CRITIC.md).
- **Email confirmation links go through the public site** (Steven, 12-16: about half of site sign-ups never
  confirmed; Gmail's google.com/url hand-off to script.google.com stalled, and a button on script.google.com looks
  phishy). The confirmation and reminder emails link to `<site>/confirm.html?t=TOKEN`, a page in the site's look that
  confirms in the background through the mail script (a script tag, JSONP: Apps Script can't send CORS headers) and
  shows a big Confirm button, going to the script's own page, if that hasn't worked in four seconds. The plain-text body
  keeps a direct link too. "Check your inbox" and the site's sign-up copy name the sender ("from AI Briefing" and its
  address) and say to check Promotions and Spam. The first reminder goes two days after sign-up (the morning run sends
  it; then at most one a week; expiry unchanged). The daily report flags sign-ups pending more than two days as a count
  with sign-up dates, never addresses (data/state/email-pending.json). Code.gs, pipeline/site.py, mailer.py, report.py,
  run.py; tests/test_confirm_flow.py.
- **Per-reader sends and opens, in the briefing's own sheet** (Steven, 12-16: "start counting every newsletter send
  and track opens of the note as well ... by reader"). The mail script logs each send to a `sends` tab (at, day,
  kind, email, ok, error) and the edition email carries a 1x1 open pixel the script fills per reader; a hit adds a row
  to an `opens` tab (unknown token: nothing; one row per reader, day and kind per 10 minutes; never changes a
  subscriber). No third-party tracker. The footer says "This email records when it is opened, so we know what gets
  read." `engagement` (read-only action) feeds `./np email readers` (per-reader table, addresses on screen only) and
  data/state/email-engagement.json (per-day counts, readers who opened in 7 days; the report's "Email opens"). Tracked:
  edition sends and per-reader catch-ups (sends and opens); special-edition sends (sends only, its email has no pixel);
  test sends are logged as kind test. Not tracked: alerts, critic, editor's note, takes and company emails.

## v0.2.69-beta · 2026-12-18
- **Public code export** (12-17): tests that need private files (config.yaml, pipeline/export.py) skip in the public
  copy, and the export invariant applies where export.py exists; the 0.2.68 follow-through had refused the public
  push because of them (Steven, 12-17: "1 yes").
- **Chart of the day threshold** 6 → 5.5, tuned read-only on 12-11..12-17 after backfilling linked images.
- **Nightly off-Mac backup of unshipped work** (Steven, 12-15): `./np backup dev` pushes dev and every code-thread
  branch to the PRIVATE repo as `backup/<branch>`, from production only (staging still refuses every outbound action),
  right after the nightly rehearsal records its result (a backup failure never fails the rehearsal).
- The attachments backfill also recovers linked newsletter images (`--no-linked` to skip; a dry run counts
  what would be fetched and fetches nothing). Steven, 12-15: "agree on all".
- **Linked newsletter images** (Steven, 12-15: "yes"): the remote `<img>` charts in listed newsletters are fetched
  through the network guard into the private asset store (`origin: "linked"`, `src_url`), after dropping pixels,
  trackers, logos and icons and any URL carrying a recipient id; capped per image, issue and run
  (`email_sources.linked_images`). Forwards and shared material are never fetched.
- **Article figures**: the reader records the figure images and og:image of the articles it reads in full
  (`data/state/figures.jsonl`; URLs only).
- **Chart of the day** (Steven, 12-15): one published chart on a top story, after Must read, in the edition, site
  and email: hotlinked from its source with alt text, credited "Chart: <source>, <link>", described from its own
  caption and related to its story. Scored for timeliness, story link, source weight and chart-likeness; none below
  `edition.chart_of_day.min_score`. The podcast may mention it after the story; the show notes link it; the scorecard
  checks it; the 15:30 draft email lists the top candidate.
- **Checks**: the email privacy gate also checks image URLs; the site scan refuses a page showing a linked image from
  a forwarded or shared email; site images only from https URLs.

## v0.2.68-beta · 2026-12-16
- **Newsletter and podcast quality apart** (Steven, 12-15: "focusing not only on podcast quality but newsletter
  quality too - related but not identical"): the weekly critic email reports each product this week and as a 4-week
  trend; the hub page shows both scores, a goal for each, which product each daily check judges, and a roadmap
  area for the newsletter as a product.
- **Science-AI forward and workflow-adoption sources** (Steven, 12-15): Bluesky accounts for Alán Aspuru-Guzik and the
  Acceleration Consortium; source decisions keep a `category`; the X account cap applies after pauses, so paused
  accounts no longer crowd out new ones. (X accounts and feeds were added in production: x.yaml, sources.yaml.)
- **Email attachments and charts are kept** (Steven, 12-15: "many of these charts carry a HUGE amount of important
  information"): attachments and inline images of the newsletter emails are saved to the private store data/assets
  (deduped by hash, pixels and logos skipped, sizes capped), and PDF and deck text joins the item, scrubbed like the
  body (pipeline/mailassets.py, pypdf added). `./np email attachments list | backfill`. The site scan refuses stored
  assets and the code export never includes data/ (release-gate invariants).
- **Reference reports** (Steven, 12-15: the Battery Ventures State of AI 2026, "a critical annual report to take into
  account as prioritizations, state of the art and future projections"): kept for a year in data/reference/; the
  editor sees its titles as background with whose view it is, never as evidence or figures (pipeline/reference.py).
  Source decisions gain an `annual` cadence.
- **Important sources** (Steven, 12-15): `importance: high` in source_decisions.yaml keeps a source as decided (never
  paused or slowed on volume); the yield report marks it for review on importance, popularity, our ratings and the
  accuracy of what it supplied, looking back. A private `selected_by` note is kept and never shown or exported;
  source_decisions.yaml joins the never-export list.
- **Bluesky custom feeds** (Steven, 12-15: "lots of content I am not following or on my own internal lists that seem
  very valuable"): `bluesky.feeds` reads feed generators like lists. AI/ML Feed: Blend (a machine-learning community's
  new and popular posts) from the public API; Paper Skygest (papers discussed by the accounts the owner follows)
  signed in as the owner with an app password (`BLUESKY_APP_PASSWORD`, Keychain; read-only use), 40 posts each a run.
- **Source decisions** (Steven, 12-15: "lets maintain a list of decisions (paused, or whatever) for content"): a
  register of how often each source is read, `source_decisions.yaml` (daily, weekly, monthly, occasional, paused, with
  why, date, by and a review date; pipeline/sourcedecisions.py). The fetch skips what is not due (never counted as a
  failure), a weekly or monthly fetch reads back over its whole period, X and Bluesky list members can be paused by
  handle, email newsletters by name. The yield report shows each source's decision and proposes a change only when
  the data disagrees; `./np sources decide --propose | --apply-proposed | list`. Source health shows paused sources
  apart and judges "quiet" by a source's own cadence.
- **Steven's decisions of 12-15** ("agree with all 1-4 recommendations"):
  - Send at build time: the takes cutoff moves from 09:15 to 06:30 and the morning check from 08:00 to 06:00 (its rebuild margin 35 → 25 minutes). A take
    that arrives after the send (email reply or site box) updates the site until noon (`takes.late_until`), through the
    same 20-minute sync as edited Docs; the email and audio stay as sent.
  - Voice speed 1.08 for the briefing (about 150 words a minute); the deep dive keeps 1.0 (`audio.deepdive_speed`).
  - A ~180-word budget per Must read item: "What happened" is written in at most 55 words (was 70), and when the
    edition is still over the cap after the short sections, Must read items after the lead lose their optional lines
    (another view, then "Who they are"); the core lines and the lead's case for and against always stay.
  - The headline check keeps the model's reasoning and its 15-minute budget.
- Weekly critic: reliability (Timeliness & cadence) and show quality (the other nine characteristics, weights
  rescaled) reported apart, beside the combined overall, each as this week and a trailing 4-week trend (mean of the
  critic weeks in the window; a missing week such as 11-28 is skipped). A small table in the email above the
  characteristic chart; `ours.pillars` and `ours.trend` on new data/critic/<date>.json records (past records are not
  rewritten); `critic.pillars(record)` and `critic.trend(root, weeks=4)` for the hub and dashboard. Reporting only:
  rubric, weights and scores unchanged.
- Compute log: every model call (claude -p, the Anthropic API, the local model, and the evening login probe) appends
  one line to data/compute/llm-calls.jsonl: stage, backend, model, wall seconds, ok, characters in and out, and
  tokens when the backend reports them. Committed with the run like the rest of data/. Never raises; off in tests.
- `./np compute [weeks|days N|json]`: model and run minutes per ISO week or day (pipeline/compute.py), measured
  from the call log where it covers the day, else estimated backwards from runs.jsonl and the run logs (pauses over
  ten minutes, the Mac asleep or waiting for a login, are counted as idle, not compute).
- **Hub page: quality first** (Steven, 12-15: "promote quality assessments (not traffic) more highly on the project
  main page"). New panels above the release notes: Quality, measured (the weekly critic score against the field
  median, other shows never named; goals as levels held two weeks; numbered markers for what moved the score and
  when it was or will be fixed; the daily checks and what addresses each frequent miss), Effort and compute
  (development tokens per week with agent-hours second, the pipeline's own model and voice minutes; estimates
  marked) and a Roadmap. Text in `docs/public/quality-timeline.yaml`.

## v0.2.67-beta · 2026-12-15
- **Owner's name and opinions** (Steven, 12-15: "these are my own github projects so I dont see why to avoid my name
  ... I do want my personal opinions to be my own not generated by AI"): the project pages may name the owner; takes
  stay his words only (typo fixes listed to him), and the briefing's own views are never presented as his
  (CLAUDE.md, docs/VOICE.md). The site's docs pages gain Quality and Voice and viewpoint.
- **Privacy: Slack channel names and ids** (12-15 public check): the private links channel and its id had reached
  the releases page, the hub page and the public repo through CHANGELOG. CHANGELOG now says "the links channel" and
  "the newsletter channel", and the site privacy scan refuses any page carrying a channel name or id from config.yaml
  (`publish.slack_terms`).
- **Public code repo refresh** (Steven, 12-15: "a full check and refresh of the public repository"). The export now
  replaces shortened forms of the owner's addresses ("name+tag@", a bare "name.ai" account name) and the team's
  Slack channel names, channel ids and member ids (from config.yaml) with placeholders (#channel-a, C0EXAMPLEA),
  as do the site's docs pages; the export scan refuses them (with publish.slack_terms when present). A fixed never-export
  list (docs/confidential, docs/STATE.md, docs/plans, docs/reviews, docs/SETUP.md, the owner's own files) holds
  whatever the allowlist says (tests/test_export_privacy.py). docs/QUALITY.md and docs/VOICE.md are allowlisted.
  The public README is current: version and release links, sources (Bluesky, X mirrors), models per stage, deep
  dives, quality, operations.
- **One email at 15:30: the deep-dive draft with the editor's note** (Steven, 12-15: "sure do them together"). The
  separate note after the morning email stops; the 15:30 draft email carries its sections after the draft (Up next
  after tomorrow, today's suggestions, today's deep dive, watchlist mentions since the last note, the queue page),
  with every one-click button as before (no mail-script change). No draft email at 15:30 = the note goes alone.
  `email.editor_note: true` brings back the morning note. `./np note preview` shows the 15:30 email (HTML in
  logs/note-preview.html); `./np note send` sends it again, or says why not. The run log now says when the draft
  email went out ("Draft email sent to the owner: …").
- **Written edition: word cap, long sentences, links** (quality push items 11-12). The 1,500-word cap is now held on
  the saved text, after the who-they-are lines and the checks (`pipeline/written.py`): In brief, then Worth knowing,
  then Money and Open questions; never Must read or the top section; each cut logged. Sentences over 35 words are
  split by code at "; ", ", but", ", while", ", which means" or ": it" before the model pass; the writer prompts
  ask for 25-word sentences. Empty and unlinked citations and repeated links in one bullet are fixed or dropped.
  Scorecard: long sentences counted line by line, and link problems.
- **Deep dive "why today" within 7 days** (item 13): suggestions carry a hook date; an older hook makes the dive an
  evergreen explainer that says so in its first sentence, and the writer opens on the newest dated event.
- **Spoken craft** (quality push items 7-9; critic 12-12 #6-8). Briefing and deep-dive scripts are split into
  paragraphs of at most ~90 words at sentence ends, beats first (evidence, our read, the other reading, for
  early-stage), and Kokoro now pauses 0.6 s at a paragraph break (0.25 s at a sentence end): 12-11 Story 1 goes from
  one 280-word block to seven paragraphs (`pipeline/scriptcraft.py`). The cold open is a 1-2 sentence teaser written
  with the script (a fact or a question; a verdict is rejected and the older line used). Stock phrases from the last
  7 scripts ("It matters because", "One question worth asking in diligence this week", ...) go to the script prompt
  as phrases to avoid, and a new scorecard check counts the ones repeated. The normaliser now says "10^25" as "ten to
  the twenty-fifth", "8-GW" as "eight-gigawatt", WER, VLA, 4D, R&D, drops "USD" after dollars, and tidies typed takes
  (sentence capitals, no trailing "...").
- **Source yield report** (ingestion plan part 3, Steven 12-15): `./np sources yield [DAYS]` shows, per source over
  the last 30 days, what reached the published editions (fetched, kept, considered, stories by section, Money and
  reading, leads, deep-dive citations, days used, fetch failures outside network outages) and proposes a tier: core,
  watch, quiet (with why: nothing kept, kept but never placed, nothing new) or broken. Read-only; Steven decides any
  change. Design and first draft in docs/plans/ingestion-part3-yield.md and ingestion-yield-draft-2026-12-15.md.
- **Missing-edition watchdog** (quality push 1; 12-08 the 05:00 run hung 13 hours on a Gmail read and the 08:00
  check said "nothing to do"). The 08:00 check now first asks whether today's edition was built. If not, or the run
  is stuck (a stage over `morning.stuck_minutes`, 60) or dead, Steven gets an action-needed email, the stuck run is
  stopped and closed in the run log, and the edition is rebuilt from the archived items (the daily flow, no fetch).
- **Wall clocks on every network read** (quality push 2): a 20-minute fetch-stage budget (`fetch.budget_minutes`)
  after which sources not started are skipped and logged, and the run goes on; 180 s per web source with bodies
  included (`fetch.source_seconds`; 12-08 one feed took 14 minutes to arrive); Gmail's socket cut at the deadline,
  and a lost connection mid-read keeps what was read instead of failing the whole run (as BrokenPipeError did on
  12-08, which the 120 s socket timeout alone would still have done); Gmail, Bluesky, Slack and X can no longer fail
  the run. Run records carry the process id.
- **Fidelity gate and headline check** (quality push 12-15, items 4-5; critic 12-12). Before the audio and the send,
  `pipeline/fidelity.py` cuts what can't be traced instead of only reporting it: a quotation in no source (now
  including the articles the reader read: all six December "quotes not found" were in them) loses its sentence when
  it is given as someone's words, else its quote marks; a figure in no source is cut as before, and now also from a
  headline or a bold lead (12-12's "for $1.6B–$1.7B" stayed in the lead after its sentence was cut). A "who they are"
  intro is cut as one unit, and "Rep." no longer ends a sentence. `pipeline/headcheck.py` has the local model check
  each Must read's headline and summary line against its Evidence check and body (12-12 "Polaris robot achieves
  5-micron precision" over "Overstated"; 12-11 "raises its ... misalignment risk ratings" over "stays rated low"),
  rewrites a failing line (deterministically where it can: "Horizon Surgical Systems says its Polaris robot
  achieves ..."), checks it again, and never blocks the send. Logged in data/audit/DAY-fidelity.json and
  DAY-headcheck.json; the scorecard counts what was left, and adds "Headlines and summaries against their own
  evidence check".
- A standalone `./np publish` (corrections, takes, queue jobs) retries a failed push every 10 minutes for up to
  30 (`publish.standalone_retry_minutes`), like the daily run's publish (12-10: one HTTP 408 and it gave up).
- **Watchlist gate: what each company does** (12-15 trial on two weeks of real headlines). With only "a startup in
  technology / AI" to go on, the local model kept a crypto token and a Zcash upgrade as company news. The question
  now carries each company's own one-line description from its site (meta description, else the page title; cached
  30 days in data/watchlist/about.json), the model says what the headline is about before it answers, and cryptos,
  other companies' products, ships, vehicles and places with the same name are named as no's. Trial: 120 headlines,
  113 dropped (all correctly), 7 kept (3 right, 4 wrong: two names whose sites give no description).
- **Hub contract check** (Steven, 12-15: "make sure the interface contract with updates is followed for the public
  pages"). The hub page's release notes now show each release's item titles only, with a link to the full notes:
  the full text had put config keys, a Slack channel id and the word "subscribers" on the hub page, which the
  contract (no settings or operational identifiers) and our own page test rule out. The freshness panel's
  `data-source-dirty` comes from the payload instead of a fixed "false". `./np hub status` writes nothing now, and
  `hub/` in this repo is set to what the hub actually holds after a push or a no-op. docs/HUB.md rewritten to the
  current contract (19 fields, push not copy, the retired `/hub/` copy); the hub's new working-activity export is
  written up there as Steven's decision.

## v0.2.66-beta · 2026-12-14
- **Podcast downloads** (Steven, 12-14): podcast apps fetch episodes straight from GitHub Pages, which keeps no
  logs, so the feed's enclosures now go through OP3 (op3.dev, free and open), which counts the download and
  redirects to the MP3 (`podcast.downloads: op3`; production only). The listen check fetches the MP3 directly.
- Slack links to the edition carry `?utm_source=slack`, so clicks from the channel show as such (Steven, 12-14).
- Email links to the reader's own edition carry `?utm_source=email`, so GoatCounter tells email readers from others;
  the share links stay plain. The weekly report shows site visits by source (Steven, 12-14: some read in the
  Slack channel, some by podcast).
- **Dashboard: readers first** (Steven, 12-14: "keep the dashboard increasingly focused on quality, usage, feedback
  and engagement"). A new Readers page (/readers) puts the last 7 days beside the 7 before: emails sent, active
  subscribers, joined, left, sign-ups not yet confirmed, reader replies (their triage summary only), star ratings,
  Slack reactions and replies, site views and plays, and editions passing every check, from the weekly report's
  numbers (`weekly.compare`). The live counts are kept 15 minutes. Today opens with the same numbers as a strip
  linking to Readers, Quality and Feedback, above the system tiles, and never waits on a live call. The Readers menu
  (Readers, Subscribers, Campaigns, Feedback, Quality) now comes first after Today.
- **Site analytics** (Steven, 12-14): GoatCounter (free, no cookies) counts page views on the public site and plays
  of its audio players as events (`analytics.goatcounter.code: ai-newsletter`; production pages only, never
  previews). The weekly report reads views and plays with a read-only token (`GOATCOUNTER_TOKEN`). Podcast apps
  download from the feed and are not counted.
- **Weekly report** (Steven, 12-14: "one weekly email saturday am including quality and critic and metrics"). The
  Saturday critic email now carries the week's numbers (`pipeline/weekly.py`): emails sent, subscribers (joined,
  left, not yet confirmed), reader replies, star ratings, Slack reactions and replies on the bot's posts, site
  visits (GoatCounter, pending sign-up), the quality scorecard and the checks missed most, sources dead all week,
  and links to the dashboard's Quality, Feedback, Subscribers, Sources, Watchlist and Deep dives pages. A week with
  no critic result still gets the numbers: the daily run sends them on Saturday after the edition's email
  (`weekly_report:` in config.yaml).
- Feedback: copies of one reply count once ("duplicate") and the editor's own W:/D:/B: replies are takes ("take"),
  not reader feedback (`feedback.tidy`, run at every fetch). On 12-14 that marked 3 copies and 2 takes.
- Pronunciations fixed automatically (Steven, 12-12 to 12-14; `pipeline/pronauto.py`). Before voicing the edition
  and the deep dive, prefix compounds written solid ("pretraining" → "pre-training") are added to pronunciations.yaml
  when the voice's dictionary (misaki) verifies them, under a dated comment, and that same voicing uses them
  ("pronunciation: auto-added …" in the log and on the run record). Unknown words that split into two known words
  ("Anyscale" → "Any-scale") are proposals only, never written before voicing: misaki can't tell a wrong guess from
  a right one (Microsoft is said right as it is). After the email, up to 8 of the week's remaining unknown names and
  split proposals a day are researched by Claude with web search: sourced answers whose page loads are added with the source, "fine" ones are
  recorded, the rest become numbered questions in the Saturday critic email, which also lists the week's automatic
  and researched entries. Decisions in `data/pronunciation/decisions.jsonl` (nothing researched twice; a deleted
  auto entry stays deleted). `./np pronounce auto [DAY] [--dry] [--no-research]`; config `pronunciation:`
  (auto, research, research_max) and the `pronounce` llm stage.
- Speech: a table entry no longer replaces text inside `[word](/phonemes/)` markup, so a shorter entry can't nest
  inside a longer one's markup (12-14: "Marietje Schaake" and "Schaake" gave `[[Schaake](/…/)](/…/)`).

- **Public names in the code export** (Steven, 12-14: "names of companies and founders are fine if they are in the
  public domain"). owner.yaml `export_public` lists names the export scan lets through; the fund, relations and
  private-network people stay private. The watchlist relevance tests are now exported, minus Atlas (no public site).
- **Not relevant, and why** (Steven, 12-14: the evening note's watchlist mentions for Ranger, Modem, Motion, Atlas and
  Vessel, and yacht and cruise stories for a name without qualifiers, were other things with the same name). Every deep-dive suggestion and watchlist mention in the
  evening note has a "✕ Not relevant" button; it opens the email queue page, which always asks "Why? e.g. a
  different company with the same name" (optional). The same box is on the queue page and on the dashboard's Deep
  dives and Watchlist pages. A suggestion is dismissed; a mention is hidden from the note and the dashboard. Every
  mark goes to `data/feedback/not-relevant.jsonl` (`pipeline/notrelevant.py`); clicks from email apply at the next
  run (`deepdive.apply_remote`, op `irrelevant`).
- Watchlist news: Google News and GDELT headlines now go through the company's qualifiers and startup cues (title plus
  the description or the address's words), as archive items always did; before, only the name in the headline was
  needed. Common-word names (qualifiers, or no query and a dictionary word) then pass a local-model gate
  (`pipeline/watchgate.py`, llm.local, qwen3:30b): "Is this headline about <company>, <one line>?", with Steven's
  latest not-relevant marks for that company (and his reasons) as no's and earlier kept mentions as yes's. The no's
  are dropped and logged to `data/watchlist/gated.jsonl`; verdicts are cached by url; at most 40 calls a run
  (`watchlist.gate_max_calls`); `watchlist.gate: false` turns it off; if the local model is down, headlines pass.
  On the ten false headlines of 12-02 to 12-14 the qualifiers alone drop 7; the gate drops the other 3. Known
  weakness: a generic startup cue anywhere near the name counts ("Andrew Ranger MP on concerns over cuts to youth
  employment funding" passes the qualifiers on "funding"), so for those only the gate helps.
- Deep-dive suggestions: the pick prompt lists the latest 20 suggestions Steven marked not relevant, with his reasons.
- Weekly critic email: "Marked not relevant this week", grouped by company, with a proposed watchlist.yaml change
  (query exclusions, a qualifier) for any company marked twice or more, as text for Steven's OK; nothing writes it.
- **Deploy the mail script at ship** (Code.gs: the `dd` action's `irrelevant` op and the queue page's why box):
  Queue → deploy-mailer.

## v0.2.65-beta · 2026-12-14
- Slack: the links channel is read by the AI Briefing bot (`slack.channels`), not the Slack Connect
  user token, which had failed since 11-12 when the briefing workspace's trial ended (`slack.enabled: false`; the
  code stays). A channel's new `authors:` list keeps the owner's links with the owner's label (follow closely) and the owner's
  words on a link as take candidates, as before; everyone else's links stay plain shared links, posters never
  stored. `archive: true` keeps every post privately in `data/slack/<channel>/` for historical reviews (Steven,
  12-14); `./np slack archive <channel> all` backfills. Slack errors now say the real reason (looked up by id).
- Morning check: no longer crashes when a new item carries a written critique (12-14: the 08:00 check failed with
  `'str' object has no attribute 'get'` and judged nothing; the edition stood).
- Deep dives: a **Brief for the editor** on every scheduled, queued or suggested topic (Steven, 12-13), not only
  when a topic is added. It is the topic's angle (now up to 1,000 characters), carried into the writer prompt by
  `angle_for()` as before. Edit it in a box under each topic on the dashboard's Deep dives page (with search hints)
  and on the email queue page (the evening note gains a "✎ Brief the editor" button). Or send it by email: **B:
  <brief>** in a reply to the evening note (or the draft email, or the one-page form) — the 15:30 draft reads the
  latest B for tomorrow and is written from it; a B after the draft makes the 05:00 run revise to follow it.
  Mail script: `dd` op `brief`, `takes` slot B, a `brief` column on the queue tab (deploy-mailer after the release).

## v0.2.64-beta · 2026-12-13
- Network outages (12-01 → 12-08: no DNS on five mornings). Before the fetch the run resolves two known hosts
  (`network.check_hosts`). With no DNS the 05:00 run re-checks every 10 min until `network.wait_until` (07:30,
  schedule timezone); still down, the edition is built from the archive and only the owner is told (Mac notification
  and an action-needed email). Overnight runs and the 08:00 check skip the fetch instead. If more than half the web
  sources fail with network errors mid-fetch, the run waits 10 min and retries the failed ones once. All of it is on
  the run record (`network`, `limited`, `fetch.outage`) and never in the edition, email, site or podcast (Steven,
  12-12). Replaces `schedule.wait_for_network_minutes`.
- A run building from the archive because the network is down no longer also waits up to an hour for `claude -p`:
  it probes once and goes on (Steven, 12-13).
- netguard: a failed DNS lookup is a `DNSError` (still refused, not cached) instead of "BlockedURL: blocked non-public
  URL". Private, loopback and link-local addresses are blocked as before.
- Source health leaves outage runs out (older ones found by the same >50% test), so an outage morning no longer marks
  ~78 sources failing (89 → 11 on 12-02). The Ingestion tile says "network outage".
- X: x.yaml `skip:` lists handles never fetched (nor sent to the weekly digest), from `accounts:` or Steven's lists.
- Newsletters: optional `sender_name:` regex on the From display name, like `subject:`. TLDR dropped its "TLDR"
  subject prefix, so TLDR Tech had delivered 0 items in 14 days; TLDR AI and TLDR Tech are now told apart by
  "TLDR AI" and "TLDR". AINews and Melanie Mitchell's newsletter are `backup: true` (their web feeds carry them).
- pronunciations.yaml is live content: off the protected list and committed with the run's archive commit, so
  dashboard and operator edits in production are no longer left uncommitted.
- Weekly pronunciation review (`pipeline/pronreview.py`, `./np pronounce review [DAYS]`, a section in the Saturday
  critic email): misheard names from the listen check, the speech lint tokens, prefix compounds the voice reads with
  a reduced prefix ("pretraining" said "prih-training"; Whisper hears both the same), and words the voice's G2P
  doesn't know, each with an example and, where possible, a proposed entry checked against the voice's phonemes.
- Working agreement (CLAUDE.md), docs/STATE.md hand-off, docs/SETUP.md; Steven's files are edited by Claude on his OK.
- Docs: DEEP-DIVES describes the daily dive's sceptic interjections (`deepdive.interjections`); ARCHITECTURE notes
  the 120-second IMAP timeout (`email_sources.timeout_seconds`).
- Daily deep dive: sceptic interjections (Steven, 12-10, "let's do the suggestion for the interjections"). In the
  evidence and readings sections Michael, the briefing's host, breaks in two or three times with the question a
  careful listener would ask and Bella answers; the other sections stay hers. Same two voices and checks as the
  Saturday flagship; the opener says "Michael stays on to test the evidence"; the written page shows the exchange
  with speaker labels. `deepdive.interjections` (enabled, sections, turns) switches it; the critic measures it.
- Claude outage behaviour (11-22 → 11-30: eight editions shipped as 40-second podcast shells with no deep dive and
  no word to anyone). At the start of the Claude stages the run probes `claude -p` and waits for it
  (`llm.claude_code.wait_minutes` 60, every `retry_every_minutes` 10) before writing the edition without it, with
  a Mac notification and an "Action needed" email when it does. **Episode floor**: a script that kept no story
  section (or one, after model losses) is not voiced; the written edition still goes out, the podcast is held
  with a notification and an email, and `remaster DAY` fills it in. **No deep dive today** sends the same pair
  and puts the day's topic back at the top of Up next; topics left "scheduled" for a day that had no deep dive
  are re-queued automatically (nine were stranded). Status board: the Podcast tile shows minutes and goes red
  for a held or sub-2-minute episode on a day with stories (with a Remaster button); new Deep dive tile.
- Run queue: a second job queued in the same second gets its own id (`-2`, `-3`) instead of silently replacing
  the first (seven remasters queued in one loop had collapsed to one).
- Docs: ARCHITECTURE, FACT-CHECKING and the daily-run diagram brought up to v0.2.63: schedule in Eastern via
  `schedule.timezone` (`clock.py`), stay-awake window and wake time, 75-min network wait, morning check agent,
  publish retries and push timeout, runner tick watchdog, `morning-check` and `rescue-item` recipes, A-acronym
  spelling, listen-check name candidates; the diagram shows Claude's selection step.
- Docs: ARCHITECTURE: the Claude CLI status tile and clock handling on the status board, email send wait and
  read retry, run-queue windows in `schedule.timezone`.
- Docs: ARCHITECTURE and DEEP-DIVES for the Claude outage changes: the `claude -p` wait before the Claude stages,
  the evening preflight's login probe, the episode floor, the Podcast and Deep dive tiles, missing and stranded
  deep dives back in Up next, and same-second run-queue ids.

## v0.2.63-beta · 2026-11-30
- Evening preflight probes `claude -p` with a one-word call and alerts (Mac notification + email) when it fails;
  the root cause of 11-22 → 11-30 was "OAuth session expired and could not be refreshed" — a `claude /login`.
- **Claude CLI tile on the status board**: when `claude -p` fails, the edition still ships degraded (mechanical
  selection, no editorial, no deep dive) and until now nothing said so. 11-22 → 11-29: every daily run failed its
  Claude stages (cost 0, "stop_sequence": a login or usage-limit answer) and the alert never came. The error now
  carries the CLI's own message instead of the JSON preamble.
- Email send: the mail script gets 600 s (was 180: on 11-23 and 11-27 the site went live, the send "timed out" and
  the edition was never emailed); read calls are retried once; a send is never retried blind.
- Status board and run queue read the clock in `schedule.timezone` (the Mac moved to Stockholm on 11-22: Home said
  "no run today; due at 05:00" at 07:50 local, and the queue's morning window would have shifted by five hours).
  Record ages still use the Mac's clock, which is what stamps them.
- The overnight caffeinate window and the pmset wake schedule follow `schedule.timezone`, converted to the Mac's own
  clock (awake until the cutoff + 45 min; wake 5 min before the first overnight slot): on 11-21 the Mac slept through
  the 05:00 Toronto run because both were written for a Toronto-clocked Mac. `./np --awake-until`.
- Deep-dive draft email in the takes-email format (Steven, 11-20): the draft in the mail, section by section; two
  slots at the end, D (your take) and N (notes for the editor), each with an "Add" button that opens a reply; the
  one-page form with two boxes; the Google Doc kept (CarPlay: talk it through with Claude, which writes the Doc's
  two sections). The morning run merges reply, form and Doc; the latest words win. Mail script: `takes` accepts
  D and N — deploy it after the release (Queue → deploy-mailer).
- Run-queue tick watchdog: a tick that starts no job within 20 min (`runner.tick_max_minutes`) exits, so a hang on
  the network can no longer freeze the queue (11-20: frozen 10:14 → jobs deferred for good until a process kill).
- A scheduled run due while the Mac is offline now waits up to 75 min for the network and starts the moment it is
  back (`schedule.wait_for_network_minutes`, was 10): on 11-20 three runs skipped and the edition was 4.5 h late.
- Hold: a network error repeated every poll (11-18: four lines x 12) is logged once, then every tenth time.
- Site check after a publish: when the site isn't live because the connection dropped, wait for the network and
  check again before holding the email as "not live".
- Push timeout 35 min (was 20): real pushes took 12-15 min on hotel Wi-Fi. Name check skips "AI-…" compounds.

## v0.2.62-beta · 2026-11-18
- Publish retries through a flaky connection: a push that fails is retried every 10 min for up to 2 h
  (`publish.retry_every_minutes`, `publish.retry_minutes`), waiting for DNS between tries, instead of leaving the
  edition for the next scheduled slot (11-17: the hotel Wi-Fi dropped exactly at the push; the edition went out 90
  min late). A push still running after 20 min is cut and retried rather than holding the morning run.
- **Fix: "AI" was being spelled "Ay-I" and voiced as "I.I." (the 11-16 episode).** The A-acronym rule now covers 3-4
  letters only and spells with spaces ("Ay M D"), the form the table already uses and the transcript hears right.
  The 11-16 episode is re-recorded (`remaster`).
- `schedule.timezone: America/Toronto` set: the schedule, takes cutoff and morning check follow Toronto while Steven travels.
- Morning check gets its own launchd agent (`./np service install morning`, or the Queue page's service-install with
  kind `morning`): on 11-15 it never ran because it rode the daily agent, whose 05:00 instance was still holding the
  edition at 08:00 and launchd starts no second instance.
- Status board: the Runner tile allows the idle tick cadence (every ~20 min; 11-15/16 false alarms) and points a stuck runner at Control.
- A nightly rehearsal whose compare "needs review" is no longer reported as failed; it simply records no pass, so the
  next ship soaks.

## v0.2.61-beta · 2026-11-14
Operations without Terminal (the Queue page, the status board), selection, the morning check, names.
Selection: how the day's stories are chosen (review: docs/plans/selection-review-2026-11-13 in the project; the
14-day audit found the filter dropping legal-AI, robotics and deal items and the Nvidia governance story, 23 of 62
Must-read leads that were Bluesky posts, and no record of why anything was picked).
- Name check in the listen check (Steven, 11-12: "Huang" read as "H-wong", "AMD" as "a, MD"): names in the voiced
  script that the published episode's transcript does not contain as written, with what was heard in their place
  (respelled words reported under their real spelling). Quality page: the last week's candidates with an audition
  button (hear it with the current table) and an add box that writes pronunciations.yaml (guarded: approve before
  the next publish). Acronyms starting with A are spelled "Ay-M-D" by default unless the table or a short word
  list says otherwise.
- `schedule.timezone` (e.g. America/Toronto): the daily schedule, the takes cutoff and the morning check are read
  in that zone wherever the Mac is (Steven travelling, 11-11); the status board shows a Clock tile when the Mac's
  zone differs. Empty = the Mac's clock, as before. File timestamps stay in the Mac's local time.
- After a publish, the wait for the live site also waits for podcast.xml to carry the day's episode and the MP3 to
  be served, so the as-published listen check never reads yesterday's feed (the 11-14 race).
- Subject line follows Must read 1: the first Top-of-mind bullet only while it is about Must read 1; when the fact
  check cut it (11-12: story 2 took the subject), Must read 1's headline.
- Special editions carry their real release time in both feeds (was a flat 18:00, which future-dated the 11-12 item).
- System status board (Steven, 11-11): a "System" strip at the top of Home, one tile per link in the chain
  (Ingestion, Today's run, Edition, Podcast, Slack, Runner, Release gate, Takes, Morning check, Special), green /
  amber / red with a timestamp, a one-line reason and the button that fixes it; headline "All well as of HH:MM" or
  "N problems: …", also printed after the morning run (phone notification only when something is red).
  `./np health` (exit 1 if anything is red), `/api/health`. `pipeline/health.py`; nothing calls the network.
- Dashboard → System → Queue: queue any run-queue job (ship, release, publish, send-held, takes-done, approve,
  correct, remaster, rescue-item, morning-check, rollback, tests, gate…) with its arguments as fields and a typed
  "yes" recorded as the approval — the end of Terminal pastes for jobs Claude cannot queue from the chat app.
- `./np morning --force` / recipe `morning-check`: re-run today by hand while the edition is held (rebuild
  regardless of the judgement call).
- Filter prompt rewritten around an explicit KEEP list (research and capabilities incl. robotics and a lab's own
  announcements, business value and incidents, legal AI, deals of any size, AI economics, the companies and people
  making the market incl. governance once it reaches a board or regulator, sovereign/Canadian/European, policy,
  tracked persons; "when unsure, KEEP").
- Fail-open before the model: publications (not social posts) from portfolio, follow-closely and configured beat
  sources (`filter_keep_flags/tiers/sources`), and any item with a deal amount, are never dropped by the model
  filter; only rule drops apply (duplicates, empty, excluded URLs). 102 of the last 1,658 drops would have passed.
- A second look: Claude reviews the day's model-dropped publication items once (`rescue`, cap 40) and rescues what
  an early-stage AI investor would want; rescued items are analysed with the rest.
- Headline-only feeds (Sifted, Hugging Face, OpenAI news, TechCrunch) get their article read before the filter,
  through the local headless browser when the page needs JavaScript; the model judges the article, not an empty item.
- Claude selects: after cluster, one call with the top 25 candidates (plus beat stories at importance ≥ 3),
  perspective and house views, yesterday's edition; it returns the Must reads, Worth knowing and Money picks with a
  one-line reason each, the next five left out and why, and a note on the lead. Code keeps its guards (grounded,
  not sponsored, no post-only lead in Must read, per-source caps, fatigue, the capability slot and a portfolio/beat
  slot) and demotes rather than drops; the mechanical selector runs if the call fails.
- Dashboard → Editions → Selection: per day, every pick with its reason and fate, what was left out, what the
  filter kept without the model, rescued, and dropped (model vs rule) — with a one-click rescue on any drop
  (`./np rescue DAY ID`, run-queue recipe `rescue-item`). The takes email gains a 5-line "Left out today".
- Morning check (08:00, on the daily agent's tick, during the hold): a light fetch (feeds, Bluesky, X), the new
  items analysed, one Claude call on whether anything would displace the lead or enter the top three; if so the
  cutoff is extended 20 min, Steven is told, the edition is rebuilt and a fresh takes email goes out (the 11-12
  Huang re-run, automated). `morning:` in config.yaml; off with `enabled: false`.
- Listen check: a section not heard in the full transcript gets a second pass over its own time window before any
  alert; the alert says "not heard by the check" and asks for a listen first (11-14 false alarm after the sound
  logo). Sound-logo levels halved under speech.
- Docs: ARCHITECTURE.md, FACT-CHECKING.md and DEEP-DIVES.md brought up to v0.2.60 (overnight analysis and
  nightly rehearsal, protected files and release merges, the current run-queue recipes, the accuracy audit before
  the takes email and its F1/F2 choices, the Pages build check, credential links, pronunciation, the technical
  deep-dive candidate); the daily-run, release-flow and run-queue diagrams no longer show the old clock windows.

## v0.2.60-beta · 2026-11-09
Source health and intake hygiene (plan: docs/plans/source-health.md).
- Source health: a newsletter marked `backup: true` in newsletters.yaml counts as ingesting while its web feed is
  (note shows the feed's newest item) instead of "never arrived"; a backup with no ingesting web feed is still a gap.
- Source health: `every_days` per newsletter sets its own cadence; "quiet" now means 1.5x that cadence overdue
  (floor 14 days) rather than a flat 14, so monthly letters stop raising false alarms.
- Email auto-add: a new sender that belongs to a listed newsletter (plus-address root, the publication's own domain,
  or the same display name; shared mail platforms such as substack.com and beehiiv.com never match by domain) is
  merged into it as a `merge_into` entry in newsletters-auto.yaml instead of becoming a duplicate source.
  newsletters.yaml stays hand-edited. `./np newsletters merges` lists existing duplicates (dry run).
- Release: a production file that is edited locally and also changed by the release no longer aborts the merge when
  the two copies are identical (x.yaml and newsletters.yaml stopped the v0.2.59 ship); it is restored and the merge
  brings the same bytes in. When the copies differ the release stops and names the file, and nothing is merged.
- `./np service status` no longer crashes on the runner agent (KeyError); every launchd agent is listed.
- Deep-dive link checks go out with a browser User-Agent (Wikipedia returned 403 to the reader's name), and a 403 or
  429 counts as live when archive.org holds a snapshot of the page. Known paywalled outlets (WSJ, FT, NYT, The
  Information, Reuters, Bloomberg, Economist, Washington Post, Semafor, The Times) keep their citation, labelled
  "(paywalled)" in Sources, instead of being dropped; a dive still needs two live sources and at least one open one.
- Publish: when today's page is not live after the wait, the GitHub Pages build is checked through `gh`; an errored
  build is rebuilt once and the wait restarts, a slow one gets another round. If the page is still not served the
  email is held and an alert goes out, instead of sending links to a page that does not exist (11-09: Pages failed
  its build at 07:09, the email went at 07:15, the site served Sunday until 16:41).
- Runner: the approval dialog and comments no longer mention 08:30 or 20:00 (the no-window rule since v0.2.58).
- Docs: NEWSLETTERS.md (backup, cadence, merged senders), DEEP-DIVES.md (link checks), release-process.md (live
  content vs the merge), ARCHITECTURE.md (source health), and the plan in docs/plans/source-health.md, which also
  records what was found and left for Steven: X lists are not configured in x.yaml; the 11-02 rollback explains
  the lost x.yaml line; a date-skew test run needs freezegun.


## v0.2.59-beta · 2026-11-05
- Tests: Jev shadow test used a fixed 2026-10-30 date and fell outside the 7-day report window; now uses today.
- Config: local X generator (127.0.0.1:8787) restored as the first instance in x.yaml; newsletters.yaml merges Lenny sub-letters and Simple AI senders and adds backup flags for web-fed newsletters.
- Schedule page: the approval windows now say 23:30 and explain that a release waits only for a run in progress
  or the unsent edition (the rows still said 20:00 after v0.2.58). Docs updated for the same rule: ARCHITECTURE.md
  (Releases), security/RELEASE.md, plans/release-process.md. No behaviour change.
- Sources page: the Source health table's Items column showed `<built-in method items of dict object ...>` instead
  of the count (Jinja read `r.items` as the dict method; now `r['items']`).

## v0.2.58-beta · 2026-11-05
- Releases go when they are ready (Steven, 2026-11-05: "move forward as we want when things are shipped, not for
  arbitrary deadlines"). The 08:30-20:00 release window is gone. A ship or release waits only while a run is in
  progress, or while today's edition is between the morning run and its send (from 04:30 until it is sent, at most
  until 11:00). Evenings and nights are fine. Waiting approvals lapse at 23:30 instead of 20:00 (an approval is
  signed for one day); the "no Mac dialog that would be answered after 20:00" rule moves to 23:30 too.

## v0.2.57-beta · 2026-11-05
- Special editions everywhere (Steven, 2026-11-05): besides their page, the email and the deep-dive feed, a special
  is now a bonus episode in the daily podcast feed (podcast.xml), a card on the front page with the deep dives
  (marked "special edition"), a link on that day's briefing page, an item in feed.xml, a post in the team Slack
  channel (the last step of a release; `./np special slack DAY`, recipe special-slack), a "Special edition ·
  yesterday" card in the next morning's email, and a Special editions section on the dashboard's Deep dives page
  with its status and a Release button. Any topic in the deep-dive queue has "★ make it a special" to draft one.
- Source health (Steven, 2026-11-05; `pipeline/sourcehealth.py`): the Sources page opens with every source we know
  about in one table: status (failing, known but not ingested, quiet, ingesting), category (X, Bluesky, email
  newsletter, RSS feed, web page, Slack, deep-dive citation) with the reason (HTTP 403 blocked, 404 moved, rate
  limited, timeout, unreadable feed, no X mirror answered, never arrived, bot wall / paywall) and a priority order
  for fixing them: failing first, then sources we follow closely, then the size of the gap.
- New source: Steven's Bluesky list (did:plc:ahl7dzintpt7a2vpxsx63sbo/lists/3mzksmnapxf2o) in config bluesky.lists.

## v0.2.56-beta · 2026-11-04
- Tighter pronunciation (Steven, 2026-11-04): OpenAI's letter-o models are said "four-oh" and "oh three" everywhere
  (GPT-4o, 4o, o3, o4-mini); chips and parts are spelled, then the number (GB300 "G B three hundred", MI300X, B200s,
  H100); about forty more acronyms said letter by letter or as the word people use (FTC, SEC, EU, CEO, VC, ETF, SB,
  PAC "pack" ...) in pronunciations.yaml.
- Fix: a comma right after a number was dropped from what the voice said ("SB 53, the law" was read "fifty-three the
  law"), so the voice ran clauses together. Numbers now take a comma only as a thousands separator.
- Steven's takes are read with real pauses at his commas, semicolons and dashes (0.22 s, 0.32 s): each clause is
  voiced on its own and joined, so "and", "but" and "so" after a comma no longer run on. Only where both sides have
  at least four words; only takes. `./np say-compare "a take"` (run-queue recipe say-compare) renders before and after.
- Special editions are in the deep-dive podcast feed too (deepdive.xml; Steven, 2026-11-04 evening), titled
  "Special edition: ...", dated the day they went out; still not in the daily feed.
- Fix: the Slack shared-links read logged "FAIL shared links (Slack): unsupported operand ..." in every release's test
  step since v0.2.0 (a test reads Slack with no folder to write to). A read without one now writes nothing.

## v0.2.55-beta · 2026-11-04
- "Who they are" (Steven, 2026-11-04; `pipeline/intros.py`): the first time the briefing names a company, one or two
  sentences on what it does and how it differs from or complements the well-known players; a company back after
  two weeks (`analysis.who_they_are_days`) gets a one-sentence reminder that builds on our earlier lines (kept in
  data/state/companies.json) and changes only where the company has. Recent and household names get nothing. Every
  number must be in the story's sources. Must read: a "Who they are" field; other sections: italics after the headline.
- Fact checks in the takes email (`pipeline/factopts.py`): the pre-send check, the deep-dive check and the accuracy
  audit (now run before the takes email, not after sending) are listed at the bottom as F1, F2 ... each with A/B/C
  options and a recommendation. Steven answers in the same reply ("F1: B"); unanswered items get the recommendation.
  Choices are applied to the edition and the deep dive before publishing, and the podcast is re-recorded if it changed.
- The home page says plainly whether anything is waiting on Steven (11-04): a green "Nothing is waiting on you" or a
  red "Waiting on you: N decisions" heads the page; a release or other job in progress shows as "Running now" with
  its step in words ("step 3 of 8, rebuilding today's edition with the new code") instead of "Queued, waiting";
  queued jobs and items worth a look say "Nothing for you to do". Today's deep-dive fact-check items stop showing
  once the edition is sent (they are choices in the takes email now).
- Campaigns (`pipeline/campaigns.py`, dashboard Audience → Campaigns): invite lists with each person's status worked
  out from the subscriber list (invited, signed up, subscribed, abandoned, declined) and their replies, the funnel and
  conversion. The friends trial (Nov 2026) is set up with its invite; people are added from the dashboard.
- Special editions (Steven, 2026-11-04; `pipeline/special.py`, `./np special`): an occasional extra deep dive that goes
  out on its own the day news breaks, dated that day; the daily deep dive is untouched. Draft (written and checked,
  not voiced) → a review email to Steven with the article and its fact checks as F1, F2 ... (A/B/C, a recommendation)
  → his notes or choices → Release (chat, or the button on the dashboard home page): recorded, its page at
  <site>/DAY/special/ (in no podcast feed), then one email to every active subscriber once the page is live
  (07:00-21:00). It opens "This is an AI Briefing special edition for ..." with no hand-off. At most one a day and
  four in 30 days. Run-queue recipes: special-draft, special-revise, special-decide, special-release.
- Fewer good sources dropped as dead (11-04 trial over 24 dropped links): a link check retries once (10 of 24 were
  fine on a retry) and GETs where a server refuses HEAD; a page the plain fetch can't read gets one try in the Mac's
  Chrome, headless (`pipeline/headless.py`; 5 of 24: bot checks, Bluesky posts that need JavaScript), only where
  robots.txt allows and only public hosts, with a throwaway profile and a cap per run. Pages behind real walls
  (paywalls, Cloudflare; 9 of 24) stay out. Off with `fetch.headless: false`.

## v0.2.54-beta · 2026-11-04
- Fix: the nightly rehearsal never queued (11-04 00:30: `cmd_rehearse_queue` lacked an import, NameError). A test now
  runs the real entry point.
- Fix: rebuilding a day (staging soaks, rehearsals, rebriefs) now starts from the items that day's edition considered,
  not only items first seen that day. Since the overnight runs, most of a day's items are first seen the evening
  before: the 11-04 soak rebuilt the edition with no Must read (8 of its 11 cited items missing) and stopped the ship.

## v0.2.53-beta · 2026-11-03
- The night does the work (Steven, 2026-11-03):
  - Overnight analysis at 23:30, 01:30 and 03:30 (`./np overnight`, schedule.overnight): new items are fetched,
    filtered, ranked and given the critical pass as they arrive; the 05:00 run only reads the last hour and writes.
    A failure at 01:30 is simply retried at 03:30. The 03:30 slot also checks the day's deep-dive draft sentence by
    sentence. The Mac is kept awake (caffeinate) from the first overnight run until 05:45.
  - Nightly rehearsal at 00:30 (a `rehearse` run-queue job): the dev code rebuilds the latest edition and is compared
    with production; a pass is recorded with the dev code's fingerprint, and a ship of exactly that code the next
    day skips its 15-minute soak. A rehearsal never runs during the morning window or alongside a run.
  - Approvals are settled the evening before: the preflight runs at 21:00 and again at 23:00.
  - `wake-schedule` run-queue job: wakes the Mac at 23:25 daily (pmset; macOS asks for the administrator password in
    its own dialog).
  - The home page shows one edition flow (Built → Takes → Site → Email → Slack) with the one button that unsticks it,
    plus the night's analysis runs and the last rehearsal.

## v0.2.52-beta · 2026-11-03
- Craft metrics (Steven, 2026-11-03; `pipeline/craft.py`): pace (spoken words a minute, target 145-165), paragraph
  length, long sentences (over 35 words), repeated 4-word phrases and stock filler, measured the same way for our
  editions and for every benchmark newsletter we receive. Daily craft checks sit beside the scorecard (not in its
  pass count), trend lines on the Quality page, and a "Craft against the newsletters we receive" table. The weekly
  critic also judges delivery, paragraphs, focus, clarity (why it matters first) and repetition for every show,
  reported beside the weighted score; the critic email gains a craft section.
- Audio symbol everywhere there is audio: the Slack post links "Listen to the briefing" and "Listen to the deep dive"
  with :headphones: (the briefing's listen link used to disappear when there was a deep dive); email buttons read
  "🎧 Listen to the briefing / deep dive"; the share cards carry a drawn headphones "Listen" pill.
- Driven from the chat and the dashboard, not Terminal (Steven, 2026-11-03): the "Needs you" items on the home page
  have buttons (Send it now, Release it now, Approve with a "reviewed:" note) that queue the matching run-queue job;
  action-needed emails now say what to press or what to tell Claude, with a Terminal command only as a last-resort
  line. Test: tests/test_dashboard_jobs.py.
- Audio branding (`pipeline/sonic.py`): an original sound logo at the open, a sting before each story and the deep
  dive's hand-off, and a close, synthesised locally (no samples, no licences). Three styles to hear and pick on the
  dashboard's Audio branding page; off until one is chosen. Loudness is normalised after the sounds are added.
- Tighter writing (`pipeline/tighten.py`): after the edition is written, sentences over 35 words are split and
  over-used phrases varied by the model; each rewrite must keep the same numbers, citations, quotations and names
  and a similar length, or the original stays. `analysis.tighten: false` turns it off.
- Publishing no longer stalls on a GitHub Pages blip: the after-publish check retries 5xx and network errors (20 s,
  40 s, 60 s) before rolling back; a 404 still fails at once (11-03: one 503 held the email 35 minutes).
- A ship waits for today's edition to go out (until 11:00 at the latest), so a release never runs while the
  morning send is held (11-03). tests/test_runner_early.py: two scenarios now say the edition is out.
- Localhost agreement follow-ups: the tab title reads "News · 8775"; the last hard-coded 8765 in tests is gone; the
  two dashboard tests in test_localport skip in the public export (it has no config.yaml), which had blocked the
  0.2.51 public code push.

## v0.2.51-beta · 2026-11-02
- Shared localhost agreement (Steven, 2026-11-02; README "Local ports"): the dashboard moves to **8775** and stays
  in 8770–8779 (virtual-bookshelf owns 8760–8769, aurora 8780–8789, Star Swarm 8790–8799), 127.0.0.1 only. One copy
  at a time via `~/.config/news-pipeline/server.json`: an older copy whose `/whoami` names this project is asked to
  stop, then killed; anything else is never touched. New `GET /whoami`; tab title, 📰 favicon and header label show
  project, port and commit; registry line in `~/.config/local-ports.tsv` with an overlap warning; `./np dash --status`
  lists every registered project. launchd restarts the dashboard after a crash but not after a clean stop.
  Links in notes and `./np open` follow the running port. Tests: tests/test_localport.py.
- A failed release now rolls back with `git reset --keep`, not `--hard`: on 11-02 the rollback wiped uncommitted
  edits to newsletters.yaml/config.yaml in production, the protected-files fingerprint no longer matched the last
  approval, and the 11-03 edition was held at the gate. Test: tests/test_release_rollback.py.
- New email sources are added as they arrive (Steven, 2026-11-03): a new sender under the sources label becomes a
  source in `data/state/newsletters-auto.yaml` (code-written; newsletters.yaml stays hand-edited and protected),
  tier follow, every claim through the critical pass, marked "auto-added" on the Sources page until reviewed.
  Senders already waiting as unlisted are adopted. Never added: Steven's own addresses, people on mail providers
  (gmail.com, outlook.com, ...), and notices (no-reply, notifications, Slack, Google). Test: tests/test_email_autoadd.py.
- newsletters.yaml: restores "The AI Daily Brief (newsletter)" (aidailybrief@mail.beehiiv.com), the entry that
  rollback wiped; rebuilt from the name, tier and note recorded on its archived items (10-26 to 10-30).

## v0.2.50-beta · 2026-11-02 (weekday slot)
- Money section: up to five funding, deal and valuation stories (a deal word plus a stated amount) get their own
  "Money" block in the briefing, email and site, between Recommended reading and In brief.
- One chart a day: the write stage asks for a 3-6 bar chart from one Must-read story; every value must appear in
  that story's own sources or no chart is made. Shown under the story in the email and on the site, labelled
  "Figures as reported in this story's sources." (`analysis.chart: false` turns it off.)
- Dashboard phase 3: Briefings shows email time and count, takes status and corrections per day, with the
  rebuild action folded under Maintenance; Sources leads with failing sources and folds the queue and history;
  Runs shows the last 14 with a health line and folds older runs; Subscribers has one channel summary and folds
  manual sends and list management.
- Fixes found by the ship check: gift links carrying any `*_token` parameter (a Washington Post `pwapi_token`
  JWT reached the staging site and the privacy scan stopped the release) are cleaned like other tracking
  parameters; the chart accepts a story number returned as text ("2") and logs why no chart was made.

## v0.2.49-beta · 2026-11-02 (weekday slot)
- Core beliefs, first refresh (Steven approved all six proposals, 2026-11-01; doc "Core Beliefs: Proposed Updates"):
  thesis 16 says containment is conceptual until proven; view 5 adds founders' liability; view 15 warns against
  writing off incumbents on early cannibalisation; new view 22, "Human provenance or ruin"; perspective.md adds
  robotics and AI-driven science, agent-to-agent authority, and a liability-and-insurance diligence rule.

## v0.2.48-beta · 2026-11-02 (weekday slot)
Quality fixes from the 10-31 review:
- Story fatigue: when today's lead is the same story as a lead in the last two editions and brings no new primary
  source or report, the next Must read leads instead (`editorial.stale_lead`; the S-1 led five days running).
- A capability slot: when no Must read is about what AI can now do and a well-backed release or result sits in
  Worth knowing, it moves up (`editorial.capability_slot`). The summary prompt rates capability news 3+, 4 for a
  first or a new generation (DeepMind's Genie 4 had been rated 2 and never reached the edition).
- Verdict labels that discriminate: Reported / Self-reported / Single source instead of a blanket "Unverified"
  (all five Must reads on 10-31). Machine phrasing in evidence lines is put into plain words.
- The board-seat scrubber no longer removes "a disclosure." from the middle of a sentence (it left "not But" in the
  11-01 deep dive); the deep-dive check lists any sentence that looks cut short.
- A held-back edition, sent later, also posts to Slack (the 11-01 post had to be sent by hand).

Dashboard refresh (Steven, 11-01: "pertinent information front and centre"):
- A new home screen: Needs you (approvals, protected-file changes, an unsent edition, held takes, fact-check items,
  new feedback; "Nothing needs you right now" when calm), Today (run, site, email, Slack, takes, deep dive and
  corrections as status pills, with the day's top lines), Tomorrow (the deep dive to be drafted and what follows) and
  Health (critic score and rank, the release, failing sources, a trend chart against the top three shows).
- Five menus instead of twenty tabs: Today, Editions, Sources, Audience, System. The old status page is /status.
- A release restarts the dashboard, so it always runs the released code (11-01: a stale process failed every page).

## v0.2.47-beta · 2026-11-01 (fix lane)
- A re-recorded podcast keeps Steven's takes (2026-11-01): `remaster` rebuilt the briefing audio from the take-free
  script, so the re-records of 10-30, 10-31 and 11-01 dropped his takes from the episode. It now splices the
  published takes back in (the same step the morning run uses) and stops if it can't.

## v0.2.46-beta · 2026-11-02 (weekday slot)
- Protected files change only through a release (2026-11-01: a house-views edit committed straight to production
  held the morning edition and its email until the gate was approved):
  - the pre-commit hook refuses a commit on production's main branch that touches a security-sensitive file
    (code, tests, config.yaml, house_views.md, newsletters.yaml, ...); releases and rollbacks pass (NP_RELEASE=1);
  - the run queue watches for protected files that differ from the last approval, including uncommitted edits, and
    says so at once: a notice, and an approval job so Steven gets the prompt on his phone right away instead of
    finding the edition held at 05:00 (no extra job when a release is already queued: it approves them).

## v0.2.45-beta · 2026-11-02 (weekday slot)
- Steven's take leads (Steven, 2026-10-31: "yes on take"): the day's take sits under the title on the site, in the
  email header (Top of mind's take when there is no day take) and right after the podcast intro.
- Typo fixes in takes: obvious slips are fixed before publishing (single words, within two letters, never a
  rewording); every fix is listed, with the original, in the takes note to Steven so he can undo it.
- Running trend charts (Steven, 2026-10-31): the dashboard's Quality page shows every show's weekly critic score over
  time against ours (overall or any characteristic), and our daily edition metrics as line charts
  (`pipeline/trends.py`); the weekly critic email adds the field's scores by week.
- House views 18-21 (Steven's standing theses from his takes of 10-27 to 10-31) are in house_views.md; Our read
  builds on a thesis used in the last few days instead of restating it.

## v0.2.44-beta · 2026-11-02 (weekday slot)
- Hub page in the brand (Steven, 2026-10-31): the project page on the public hub shows the author photo, the
  tagline and the teal accents (this page only; the hub's shared style is untouched).
- Deep-dive fact check checks facts only (2026-10-31: 12 items held on 10-31, most of them framing): sentences that
  frame a reading ("the AI-realist reading says..."), imagine an example ("Picture a startup...") or give our view are
  no longer checked; in "How people read it", only a sentence that attributes a view to someone is.
- The release soak covers the deep dive: `./np staging run --force --deepdive` rewrites the day's deep dive on the
  same topic with the dev code, and `staging compare` reports it (status, words, sources, checked / held).
- A rebuilt Saturday deep dive keeps the two-voice flagship format (10-31's rebuild came out in one voice).

## v0.2.43-beta · 2026-11-02 (weekday slot)
- Public pages never show a local address (2026-10-31): release notes and the hub page turn a URL on the Mac
  (the X tool's) into plain words, so the hub export is no longer refused.
- Technical deep dives (Steven, 2026-10-31): the daily suggestions now include at least one "technical" candidate
  (world models, robotics, scaling laws including test-time compute, surprising results...; `deepdive.technical_themes`),
  and a technical episode is written as an explainer for investors and business people.
- Watchlist skips newsletter sales emails (Steven, 2026-10-31): an Exponential View "24 hours to get 50% off"
  email surfaced as a watchlist company mention. Titles that read as a discount or subscribe deadline are no longer matched.
- Credentials never pass through links (2026-10-31): a Stratechery feed's per-reader access token reached the
  10-31 page and email. Token, key and signature parameters are now stripped from every link, and the publish
  privacy scan refuses any page carrying a JWT or a token parameter.
- X reposts skipped (2026-10-31): xsukax lists reposts in an account's feed; a post whose link is another
  account's is no longer credited to the person who reposted it.
- Links from more Slack channels (Steven, 2026-10-31): `slack.channels` (first: the discussion channel), read by the
  AI Briefing bot. Linked content only; the message is a private relevance cue (mentions and links stripped, never
  quoted or attributed); posters never stored; each pull logged with its time in data/state/slack-pulls.jsonl.
- Subscribers page (was Email): one row per person with every channel they get the briefing through (email,
  Slack the newsletter channel; podcast listeners are anonymous). `pipeline/audience.py`.
- **One brand template** (Steven, 2026-10-31; docs/BRAND.md): `brand/brand.yaml` (teal palette with a dark mode, Inter,
  the one author image, the waveform, the taglines) and `pipeline/brand.py`. The website moves from navy and mint to
  the teal brand: pale reading surface (deep teal in dark mode), teal masthead with the author image, wordmark,
  tagline and waveform on every page, deep-teal masthead on deep-dive pages, the day's Slack card as each page's
  link preview, "Today in 30 seconds" on the home page. The email: pale surface, white cards, teal buttons, Inter.
  Slack cards, the channel banner and the covers read their colours, taglines and author image from the brand
  (`./np brand build [--covers]`); the author image is the glasses photo everywhere (also the site's og:image and
  bio). Feeds: author "Steven Woods"; the RSS feed has the cover and the main tagline. Dashboard: brand colours and
  header, and a Brand tab showing the template and where it appears.

## v0.2.42-beta · 2026-10-31
- Monthly promo (Steven, 2026-10-31, option A): on the first Monday of each month, once the edition is out, one short
  post in the links channel pointing to the newsletter channel (a channel link: one click opens it with Join), the website
  and email sign-up, with the channel banner. `./np slack-post promo [--preview|--now]`, queue recipe `slack-promo`.
- `brand/`: the author image master (`author-master.png`, the glasses photo cut from the podcast cover) and the
  Slack channel banner (`slack-channel-banner.png`), the first files of the brand template (see the brand plan).

## v0.2.41-beta · 2026-10-31
- Fix: the bot couldn't find the newsletter channel by name (public, bot invited); `slack.post.channel_id` is now used
  directly when set, so the morning post and Earlier editions don't depend on the lookup.

## v0.2.40-beta · 2026-10-31
- `./np slack-post archive FROM TO [--preview]` (queue recipe `slack-archive`, chat): one "Earlier editions" message
  in the post channel, a line per day with its first lead and briefing and deep-dive links, posted once. For the days
  posted to the links channel before the move; Steven deletes the old bot posts there himself.

## v0.2.39-beta · 2026-10-31 (weekend exception, Steven's yes in chat)
- The morning Slack post (card + deep-dive thread) goes to the newsletter channel instead of the links channel (Steven,
  2026-10-31). Links are still read from the links channel.
- Fix: a page found by the fact check's search joins the Sources (or is linked) only when it carries words of the
  fixed sentence itself (a 5-word run or its quotation); on 10-31 an unrelated TechCrunch story was added to the
  rebuilt deep dive's Sources because the fix was supported by the dive's own sources (removed by hand).
- Docs: ARCHITECTURE, FACT-CHECKING and DEEP-DIVES brought up to v0.2.38 (pre-send and deep-dive fact checks,
  v0.2.34 search and second-judge rules, release lanes and soak, chat approval for ship/release, auto-tier
  remaster and deepdive-rebuild, X via list members and a local RSS generator); run-queue, release-flow and
  fact-checking diagrams updated.

## v0.2.38-beta · 2026-10-31 (fix lane)
- Fix: `deepdive --topic` on a topic already in the queue (the dive being rebuilt) found no item and wrote nothing,
  and the rebuild recipe then recorded a correction anyway. The queued item is reused, and `deepdive --topic` exits 1
  when no dive was written, so a rebuild stops before recording a correction.
- Fix: the subcommand-argument tests read config.yaml, which the public export doesn't have (public tests failed).

## v0.2.37-beta · 2026-10-31 (fix lane)
- Fix: `./np deepdive DAY --topic "..." --force` stopped at the argument parser (--topic unknown, --force taken as
  the top-level flag), so the deepdive-rebuild recipe failed; `./np staging run --force` lost its --force the same
  way, so the ship's soak refused before 08:30. Everything after a subcommand that takes arguments now goes to it.
- Approvals up front (Steven, 2026-10-31): a `ship`/`release` carrying Steven's quoted yes from chat runs on its own
  after tests and the soak pass, with no phone prompt; rollback, code push and secrets keep the tap. `remaster` and
  `deepdive-rebuild` no longer need a chat quote (auto tier). See docs/security/RELEASE.md.

## v0.2.36-beta · 2026-10-31 (fix lane)
- Fix: the deep-dive fact check (v0.2.33) keyed a two-voice script by section, and a flagship repeats section ids on
  every turn, so every turn of a section came back as that section's last turn. The 10-31 flagship repeated whole
  paragraphs. The check now works turn by turn; a test covers a two-voice script.
- `deepdive-rebuild` queue recipe (chat): rewrite a shipped day's deep dive on its topic, record the correction and
  publish. A rebuild keeps the take Steven already gave the dive.
- Fix: the ship's soak (`staging run`) refused before 08:30 even after the edition was out; it now passes --force,
  since a ship only runs once the edition is out and no run is busy.

## v0.2.35-beta · 2026-10-30 (Steven asked to bring X forward for the weekend runs, an exception to the slot rule)
- `./np x probe [N]` (queue recipe `x-probe`, auto): the first N accounts through the configured X instances, with
  post counts; nothing is archived.
- X through the local xsukax-X-RSS-Generator on Steven's Mac (Steven, 2026-10-30; his test returned 5 posts): an
  x.yaml instance may be a template with `{handle}` (`http://127.0.0.1:8787/?x={handle}&l=20`); `lists:` adds the
  members of the named X lists (data/state/x-lists.json) as tier "list" accounts, after his own; `delay_seconds`
  spaces the requests; `max_accounts` caps a run (120). Nitter mirrors stay as fallbacks.
- Fix: a remaster recorded as a correction published before the correction note existed, so the page lacked it
  until the next publish; it now publishes again after recording the note.

## v0.2.34-beta · 2026-10-30 (fix lane)
- Fact-check fixes from the first dry run on the 10-30 deep dive: a search result that is a homepage or section
  front (anthropic.com, claude.com) is never a found source, and a found page must also carry a second name or a
  figure from the claim; the second judge checks one claim per call (the local model answered a batch with only its
  first verdict) and falls back to the first model; a rewrite is kept only when the second check confirms it,
  otherwise it is undone and goes to Steven ("rewrite not confirmed"); rewrites narrow the original claim, never
  swap in a different one, and may return nothing (then Steven decides).

## v0.2.33-beta · 2026-10-30
- The fact check runs **before** the edition is sent (Steven, 2026-10-30, after "CDIC" was corrected the same
  morning): every factual sentence of the top section, What happened and Worth knowing checked against its sources;
  partly-right or contradicted lines rewritten (links kept) and re-checked; anything unsettled listed in the takes
  email. Acronyms no source contains are checked first. The day page ends with a Notes footnote: the fact check's
  time and every correction with date and time (ET). New queue recipe `remaster` (chat): re-record a day's podcast
  from its corrected text, recorded as a correction.
- Fact-check gaps closed (Steven, 2026-10-30): ranked excerpts with twice the room and a 12,000-character second
  look before "not found"; a search for a live page (government and regulators first) when the cited sources lack
  a fact, which the rewrite may cite with one new link that also joins the Sources line; a second, different model
  (`llm.stages.judge2`, local by default) re-checks rewrites and runs the after-send audit.
- The deep dive gets the same sentence check before it is recorded (factual sections only; spoken-sentence
  rewrites; a found page joins its Sources; second-model re-check). Open items go to the draft Doc ("Fact check:
  please look") and the takes email; the deep-dive page has the Notes footnote.
- `./np audit deepdive DAY` (queue recipe `audit-deepdive`, auto): the deep-dive check on a recorded dive as a dry
  run; proposed fixes go in only as corrections.
- Release rules for day-to-day stability (Steven, 2026-10-30): `ship` has lanes. The default slot lane releases once
  per weekday from 13:00 (`release.slot` in config.yaml), after the edition and before the 15:30 draft; `lane: fix`
  is for broken things, any time in the release window; no slot releases at weekends. Every ship soaks first:
  `staging run` rebuilds today's edition with the dev code and `staging compare` checks it against production; a
  compare that needs review stops the ship before Approve unless `accept` quotes Steven's OK. The Approve shows the
  lane and the soak verdict. Schedule tab gains the release-slot row.
- Docs brought up to date with v0.2.10–v0.2.32: README (Steven's day, the run, new commands), OPERATIONS (the advance,
  runner, ntfy, Slack and Jev services), RELEASE (the three approval paths), DEEP-DIVES (drafts, takes, suggestions,
  Slack). Fix: `./np schedule` printed the service status (an old alias); it now shows the timetable (`show`), and
  `./np timetable` is the same.

## v0.2.32-beta · 2026-10-30
- **Jev shadow filter** (Steven, 10-29/30): TypeSafe's Jev (a structured-decision model, sub-second, ~$0.04 per
  million input tokens) is asked keep/drop for every item the local filter judged; both answers are logged, the
  morning report shows the agreement, and nothing changes in the edition. Daily token budget (400k, about two
  cents). Public fetched items only; never in staging. One-time: the `jev-setup` job (a Mac dialog stores the key
  in the Keychain and makes one test call). `./np jev report [DAYS]`; run-queue job `jev-report`.

## v0.2.31-beta · 2026-10-29
- **The advance deep dive** (Steven, 10-29): at 15:30 (schedule.advance) tomorrow's deep dive is written and
  checked and saved to Drive as "<day> · Deep dive · <title> (draft)", with a nudge and an email. The Doc ends with
  two sections: "Steven's take" (read verbatim after the episode) and "Notes for the editor" (what to change). The
  05:00 run reads them back: the take goes in; notes make the writer revise the draft, which is checked again;
  then it is voiced and shipped. Install the agent once with the `service-install` job (kind: advance).
  `./np advance` drafts now; run-queue job `advance`. The Schedule page has the row.

## v0.2.30-beta · 2026-10-29
- **Schedule page** (Steven, 10-29): the dashboard's new Schedule tab (and `./np schedule`) lists what is produced
  through the day, when, where it goes, and the window for feedback on each piece and how it is picked up.
- **The review page keeps your takes** (Steven, 10-29: a page of typed takes was lost by tapping a source link).
  Every link on the page opens in a new tab; each box is kept in the browser as you type and sent to the mail
  script a few seconds after you stop (a later save for the same box replaces the earlier one); leaving the page
  with unsent text asks first. Submit and Done work as before.
- **Pronunciations** (Steven, 10-29): the table gains outlets and acronyms said by name (NYT is "New York Times",
  WSJ, FT, GAAP as "gap", METR as "meter", S-1 as "S one", PBC and LTBT spelled out) and more people and
  companies (Qwen is now "Kwen", Nvidia, Pichai, Nadella, Dwarkesh, Azeem Azhar, Stratechery, Zhipu, Mistral).
  Uncertain ones carry a comment. `./np pronounce lint [DAYS]` lists what the voice may have garbled lately, for
  the next additions (docs/OPERATIONS.md).
- Fix: takes edited in the Drive Doc before the edition ships were not read, because the Doc is still the draft
  then ("held for your takes"); the draft is read when the published one isn't there yet.

## v0.2.29-beta · 2026-10-28
- **Readers suggest deep dives** (Steven, 10-28): a "Suggest a deep dive" link in the email's deep-dive section (with
  the reader's own token) and on every deep-dive page on the site. The page asks for a topic, why now, and an
  optional name. Suggestions land in the queue as "suggested by <name>" (else "a reader") and show that way in
  the evening note, on the queue page and in the dashboard; when one runs, the deep dive's notes say who suggested
  it. Addresses stay in the private queue file. Capped per reader and per day. Needs the mail-script deploy (the
  ship does it).

## v0.2.28-beta · 2026-10-28
- **The deep dive in the thread** (Steven, 10-28): right after the morning post, a reply in its thread with the deep
  dive: title, summary, Steven's take on it and the links, with its own card in the deep-dive cover's colours.
  `./np slack-post deepdive DAY`; run-queue job `slack-deepdive` (chat). Card text now ends at a full sentence or
  an ellipsis, never mid-sentence.

## v0.2.27-beta · 2026-10-28
- **The morning Slack post** (Steven, 10-28): when the email goes out, one post in the links channel from the bot user
  "AI Briefing": the day's three leads, one of Steven's published takes (his words, the one with the most bite that
  fits), the deep dive and the links, with the day's card attached: a 1600×900 image in the newsletter's teal with
  the masthead, photo, leads, the take and the deep-dive band (`pipeline/card.py`, Pillow + Inter, new in
  requirements). Set up once with the `slack-setup` job (a Mac dialog takes the bot token; scopes chat:write,
  files:write, channels:read; invite the bot to the channel). `./np slack-post preview DAY` shows the text and
  renders the card; run-queue jobs `slack-card` (auto) and `slack-post` (chat). Security: a new outbound step,
  gated like the others; never in staging; bot posts are ignored by the Slack reader.
- Fix: the Drive check re-queued a takes-sync every 20 minutes after a plain re-publish (the Docs weren't rewritten,
  so nothing recorded our own last write). A take the commentary already has is never an edit, and takes-sync now
  rewrites the Docs.
- **Podcast artwork refresh**: podcast apps cache artwork by URL and never refetch it (Apple still showed the old
  cover a day after the new one went up), so the feeds now name a copy whose filename carries the image's hash.
  Apple Podcasts picks up the new covers at its next feed check.

## v0.2.26-beta · 2026-10-28
- Fix: the runner's minute tick exited before the Drive check when the queue was empty, so edited takes were never
  noticed on their own. It now runs the check every 20 minutes regardless.

## v0.2.25-beta · 2026-10-28
- **Takes edited in the Docs count** (Steven, 10-28: a take written in the morning boxes, then augmented in the car
  with Claude editing the shared Doc). The pipeline reads the published edition's "Steven's takes" and the deep
  dive's "Steven's take" back from Drive; lines that changed after its own last write are new takes, checked like
  any other. The runner looks every 20 minutes once the edition is out and queues a `takes-sync` job (auto tier)
  that applies them and re-publishes the site and email boxes; an edited deep-dive take re-records the deep dive
  and re-publishes its episode. No email is re-sent. `./np takes apply DAY` does the same by hand.

## v0.2.24-beta · 2026-10-28
- **Phone notifications and one-tap approvals** (Steven, 10-28: "more control from my iPhone"): through the free,
  open-source ntfy app. Approvals arrive as a notification with Approve and Reject buttons; one tap, no passphrase,
  no browser. The tap sends a one-time token the Mac checks, over private topics only the Mac's Keychain and the
  phone know. Nudges: the takes page is ready (tap opens it), the evening deep-dive note is out (tap opens the
  queue page), a run needs attention, a run-queue job finished. Turn on with the `ntfy-setup` job (a Mac Approve;
  the topic lands on the clipboard for the phone), then "ntfy test". The passphrase path stays as a fallback.
  Security-sensitive: a third approval path.

## v0.2.23-beta · 2026-10-28
- Phone approvals: the job file now says why a phone answer wasn't accepted (no answer yet, the check failed, or the
  passphrase didn't match), and a passphrase that doesn't match gets one Mac notification, as promised.

## v0.2.22-beta · 2026-10-28
- **Calls we made** (site page): every house-view call with what would change our mind and its check date. On
  Sundays the run scores the calls that are due against what we've reported since (right, wrong, mixed; too early
  gets 90 more days). `./np positions [list|score]`; run-queue job `positions-score`.
- **Accuracy audit**: after the email, about five of the day's claims are re-checked against their own sources
  (supported, partly, not found, contradicted), and the consistency flags are counted. Partly right or contradicted
  claims send one alert email; the site's Accuracy page shows the daily counts and every correction. `./np audit
  [DAY]`; run-queue job `audit`. Dashboard switch: Briefing structure → "Accuracy audit after the email" (on).
- **Phone approvals** (Steven, 10-27): mac-tier jobs (ship, release, approve...) can be approved from the phone.
  The runner emails a one-time link; on the page you type your approval passphrase and tap Approve or Reject. The
  passphrase never leaves the phone (the page sends a proof the Mac checks against its Keychain), so a link or a
  record alone can't approve. Turn it on once with the `phone-setup` job (a Mac dialog asks for the passphrase).
  Security-sensitive: a second approval path. Needs the mail-script deploy (the ship does it).
- **Merged top, on** (Steven, 10-27): Briefing structure → "Top of the edition" = merged gives one 5-bullet "Today in 30
  seconds" with the diligence question under it, instead of the day in brief plus Top of mind (critic #7A). Audio,
  email, takes, Drive and the checks read both shapes.

## v0.2.21-beta · 2026-10-27
- **House views.** Our read takes a position under one of the views in `house_views.md` (1–10 plus Steven's
  theses 11–17) and names it ("House view: …"). The lead story adds the case for, the case against, the deciding
  question and our lean, in place of its other view. Each position is logged in `data/positions/ledger.jsonl` with
  what would change our mind and a check date (a thesis's own, else 90 days). Dashboard switch: Editorial lens →
  "Take positions under the house views". Security: `house_views.md` steers the models, so it joins the files
  whose changes need release approval.

## v0.2.20-beta · 2026-10-27
- **Pending sign-ups** (Steven, 10-27): one reminder email to people who signed up but never confirmed ("One click to
  start receiving it"), at most once a week each; 14 days after the reminder a still-pending sign-up is marked
  expired by the morning run (they can sign up again, and an old confirm link still works). Run-queue jobs
  `email-remind` and `email-remove` (chat tier). `./np email list` counts readers without the owner's test copy.
  Needs a mail-script deploy (the ship does it).

## v0.2.19-beta · 2026-10-27
- **New taglines** (Steven, 10-27): the AI Briefing is "Slowly, then fast. Every morning." and the deep dive is
  "One story, slowly. Down to the details." On the email masthead and deep-dive section, both podcast covers, both
  feed descriptions and the site.
- Speech: a name glued to its version number is split before the pronunciation table ("Qwen3.8" was heard as
  "QN3, 8"; now "Chwen three point eight").

## v0.2.18-beta · 2026-10-27
- **The weekly flagship deep dive** (Steven, 10-27: "lets do this as outlined"): on Saturdays the deep dive is a
  two-voice episode of about 22 minutes on the week's topic, with Bella as host and Michael as the sceptic who
  pushes back on the evidence. Same checks as the daily deep dive. Shown as "Weekly deep dive" in the feeds and
  "This week's deep dive · two voices" in the email; Friday's evening note says so.
- Fix: the new audio check is `./np audio-check` (and run-queue `audio-check`); `./np listen` already played the
  day's MP3 on the Mac.

## v0.2.17-beta · 2026-10-27
- **Hear what was published** (Steven, 10-27): after the email, the day's episode is downloaded from the public feed,
  transcribed locally (Whisper, free) and compared with its script. A missing or garbled section (like 10-27's
  intro) sends one action-needed email. The as-published transcript is published with the next publish (WebVTT,
  `podcast:transcript` in the feed, a link on the day's page). `./np audio-check [DAY]`; run queue `audio-check`; `setup`
  (chat tier) installs the new requirement (mlx-whisper, Apple silicon).
- **The deep dives as their own podcast:** `deepdive.xml`, "AI Briefing: Deep Dive", with its own cover. The daily
  show still flows from the briefing into the deep dive. The deep-dive feed is promoted on the site (Deep dives
  section, each deep-dive page, the footer) and in the email ("▶ Listen to the deep dive", "subscribe to the deep
  dives").

## v0.2.16-beta · 2026-10-27
- **Podcast brand matches the newsletter** (Steven, 10-27): new 3000×3000 cover in the teal of his photo, with his
  photo, "AI Briefing", the tagline and "Curated by Steven Woods". Podcast apps pick up new artwork on their own
  schedule (Apple can take a few days).
- **The show is named in the first seconds** (Steven, 10-27: "the audio today has no introduction"): the cold open
  now starts "On today's AI Briefing." Each recording also gets a `.sections.json` with every section's length, so
  a section that comes out silent or clipped is visible.

## v0.2.15-beta · 2026-10-27
- Fix (mail script): rewriting a Drive doc that ends with a list (Steven's takes) failed in clear(); an empty
  paragraph is added first (10-27). Needs a mail-script deploy (the next ship does it).

## v0.2.14-beta · 2026-10-27
- Fix: the public export's tests failed because the photo isn't exported (the public code push stopped).
- Fix: `./np release … --force` never reached the release (the command line took `--force` for another command).
- Fix: the release itself still waited for 08:30 when the run queue let it go early; it now follows the same rule
  (once today's edition is out).
- Shares: a link shared in Slack is labelled "Shared internally today" (it said "Shared in Steven's team channel");
  Steven's own Bluesky posts say "Posted by Steven on Bluesky" (Steven, 10-27).

## v0.2.13-beta · 2026-10-27
- Fix (mail script): rewriting an existing Drive doc (the draft becoming the published edition) failed with "Can't
  remove the last paragraph in a document section" (10-27). The tidy-up step is now optional. Needs a mail-script deploy.
- Voice: `scripts/voice/transcribe.py` transcribes Steven's recorded talks locally (Whisper), from the public record manifest.
- **Approvals keep moving in the morning** (Steven, 10-27: "get everything moving as soon as I am done"):
  - Approve early: a release queued before the morning is done asks right away, and runs as soon as the edition
    is out. The click is kept as a signature made with a key in the Mac's Keychain, which a file alone can't fake;
    it's used once and only that day.
  - The morning window ends when today's edition has gone out and no run is busy, not at a fixed 08:30.
  - One Approve covers the release's follow-through: the public code export, and a mail-script deploy when the
    live script differs from the release.
  - The approval dialog stays up 19 minutes and comes back right away, with a sound, until it's answered.

## v0.2.12-beta · 2026-10-26
- **Email masthead** (Steven, 10-26): his photo and colour (the teal of the photo), "AI Briefing", the tagline
  "What happened, what holds up, what it means." (`email.tagline` overrides) and "Curated by Steven Woods · for
  early-stage investors". The photo is served from the site (`assets/steven-woods.jpg`). Visual only.
- Drive docs: the deep dive no longer repeats "Why today", and flag emoji (garbled in Docs) are left out.
- Fix: the run queue's `approve` job stopped at its own gate check when only the approval was missing (10-26).

## v0.2.11-beta · 2026-10-26
- **Your take on a deep dive** (Steven, 10-26): a box on every topic on the queue page (from the evening email) and on
  the dashboard's Deep dives page. The take is read verbatim as "Steven's take" at the end of that deep dive, on the
  site and in the podcast, after the same privacy check as morning takes.
- **Every topic in the evening email has its own buttons:** Make next, ↑ / ↓, Add to Up next, Add your take, Dismiss,
  and "Suggest as a deep dive" on today's deep dive and watchlist mentions. Each opens the queue page with that change
  ready to confirm. The queue page can now also add a suggestion to the end of Up next. Needs a mail-script deploy.
- **The edition and deep dive in Drive** (Steven, 10-26): Google Docs in the shared `Briefings` folder, named by date.
  With the pre-release takes email: "<day> · AI Briefing (draft, held for your takes) · <lead>" and "<day> · Deep
  dive · <title>" (the takes email links to the draft). Once published, the draft becomes "<day> · AI Briefing ·
  <lead>" with Steven's takes, and the deep dive doc is rewritten. `./np drive save [DAY]` / run-queue `drive-save`.
  After the mail-script deploy, run `authorizeDrive` once in the Apps Script editor to grant Drive and Docs access.

## v0.2.10-beta · 2026-10-26
- **Fix: the takes email linked to a page that doesn't exist yet** (Steven, 10-26). The day's site page is only
  published after the cutoff, so the link now opens a private review page served by the mail script: the held
  edition with a box after each section and one Submit ("Done: send the edition now" ticks it out early). The
  pipeline uploads the page just before the takes email (`setreview`, key only); the script shows it only with
  Steven's signed takes token. If the upload fails, the email goes without the link (the reply buttons still work).
- The text version of the takes email numbers each story by its headline again.
- Email takes: a section name as a header ("Worth knowing:", "Top of mind:", "Must read 2:") now counts like
  "W:", and a signature (a bare link or "-- " line) ends a take (10-26: a Worth-knowing take was missed).
- Includes the v0.2.9 mail-script fix below (that release was not shipped on its own). Needs a mail-script deploy:
  `deploy-mailer`, Approve on the Mac.

## v0.2.9-beta · 2026-10-25 (folded into v0.2.10)
- Fix (mail script): site takes were saved, but Sheets turned the day ("2026-10-25") into a date cell and the
  pipeline's read-back compared it as text, so it found none. Takes are now written as text, and the read-back
  compares raw cells, so the 10-25 test takes are found too. Needs a mail-script deploy (the first via clasp).

## v0.2.8-beta · 2026-10-25
- **Takes on the site, fixed for an open page:** the takes email's site link adds `?v=<day>` so the browser loads
  the page fresh, and the boxes also appear when only the `#takes=` part changes (on 10-25 a cached page showed none).
- **Run-queue jobs for takes:** `takes-test DAY` (the takes email marked [TEST], to the owner), `takes-check DAY`
  (what would publish now: email, site, Slack, with the privacy check; saves nothing), `takes-apply DAY` (chat
  tier: save the day's takes and publish; for a shipped day only the written takes change).
- **The mail script via clasp** (`pipeline/clasp.py`, `./np mailer status | setup | deploy`): `mailer-status`
  checks the live script against the repo, `deploy-mailer` (Approve on the Mac) pushes Code.gs and updates the same
  deployment, so mail-script changes stop needing copy and paste. One-time setup by Steven: docs/EMAIL-SETUP.md.
- The site script is a raw string (Python's escape warning is gone).

## v0.2.7-beta · 2026-10-25
- **Takes on the website:** the private takes email has a "Read and comment on the site" link to the day's page.
  With Steven's signed token (after the `#`, valid two days) the page shows a box after the day in brief, Top of
  mind, each Must-read story and Worth knowing, and one Submit (with "Done: send the edition now"). Visitors without
  the token see nothing different. The mail script checks the token and stores the takes; the pipeline reads them
  during the hold together with email replies and Slack, and the same privacy hold applies.
- **Needs a redeploy of the mail script** (`scripts/apps-script/Code.gs`: new `takes` / `takes_pull` actions, owner
  token scope `t`, a `{{OWNERT}}` placeholder for owner sends). Until then the site link shows no boxes and
  everything else works as before.

## v0.2.6-beta · 2026-10-25
- Takes email: bold lead phrases were pale blue on white (the subscriber email's dark-mode colour) and now read
  dark; links are blue. A "W" slot covers Worth knowing (button in the takes email, a take box under Worth knowing
  in the subscriber email and on the site, and read after the quick hits in the podcast).

## v0.2.5-beta · 2026-10-25
The critic's first batch (review of 2026-10-24), plus an easier way to add takes.
- **No story twice:** after the deep dive is written, a Must read it covers shrinks to one sentence and a pointer,
  in the written edition, the email and the podcast. On 10-24 this would have cut the PHP story that took about 11
  of 19 minutes.
- **The briefing agrees with its deep dive:** "not disclosed" lines the deep dive answers are dropped from the day
  in brief and Top of mind; "unverified" lines about the deep dive's story are flagged for review.
- **Verdict labels match their evidence:** "Holds" is no longer used on an evidence check that says the claim is
  self-reported or unverified; it reads "Unverified".
- **Source gate:** a homepage link, or a sponsored or webinar page, can't be a Must read.
- **"For early-stage":** a new line on each Must read on what the story means at seed and Series A (written
  edition, email, podcast).
- **Audio:** a cold open with the lead story's sharpest line; loudness normalised to −16 LUFS at 96 kbps; "K3.1"
  is said "K three point one", not "Kthree"; a lint logs words the voice may garble; developing stories get a
  short "what's new" segment.
- **Takes email:** it now carries the whole edition, with an "Add your take" button after each section that opens
  a reply with the section's number filled in, and a link to the page on the site.
- Not in this batch: merging the day in brief and Top of mind (critic item 7), which changes the email, site,
  takes slots and audio together; it needs a preview first.

## v0.2.4-beta · 2026-10-25
- Fix: v0.2.3's public code push was refused because the new critic page (docs/CRITIC.md) wasn't in the public
  export, so the exported tests couldn't find it. It's added, and a test now checks that every page on the site's
  docs is in the export.
- `./np sources add` says "already a source" (and closes the queue entry) when the feed is already wired in,
  instead of "no feed answered".

## v0.2.3-beta · 2026-10-25
- Fix: on Sun 10-25 the Mac went offline during the takes hold, so the publish at the 09:15 cutoff failed and the
  email was held. The only retries were at 06:30 and 07:30, before the cutoff, so nothing sent it later. With takes
  on, the schedule now also retries at 09:30, 10:30 and 12:00 (`schedule.after_takes`).
- Fix: v0.2.2's release was approved at 20:02, after the release window, and failed. The run queue no longer shows
  a release dialog that would be answered after 20:00, and an approval that lands outside the window now expires
  cleanly instead of failing.
- The run-queue job `send-held` (chat tier) runs `./np daily` to publish and email a held edition.
- Includes v0.2.2 (the weekly critic email, `./np sources add`), which wasn't released on 10-24.
- **Docs:** a new page, "The critic" (`docs/CRITIC.md`, also on the site): the rubric and its weights, the benchmark
  shows and why they were chosen, how a weekly run works, the email and the record, the limits, and the latest
  results (generated from `data/critic/` at every publish: ranking, us against the field by characteristic, our
  trend). The architecture page gains a section on the weekly critic.

## v0.2.2-beta · 2026-10-24
- **The weekly critic:** every Saturday the briefing is scored against the latest episode or issue of ten benchmark
  shows, with a 10-part rubric weighted for an investor daily. A private email to the owner gives our score and
  rank, bar charts by characteristic against the field, our trend week by week, what shipped, and the top
  suggestions with recommended options (`pipeline/critic.py`, `./np critic preview | email | list`, the run-queue
  job `critic-email`). Results are kept in `data/critic/<date>.json`; the first is 2026-10-24.
- `./np sources add "Name" URL [URL] [note]` and the run-queue job `source-add`: verify a feed live on the Mac,
  then wire it in. Used to add the ten benchmark shows as sources.

## v0.2.1-beta · 2026-10-24
- Fix: the first takes morning (10-24) never sent the takes email. The takes step called the mailer with
  positional arguments it doesn't take, so it failed straight away and the edition shipped on time without takes,
  as designed. Fixed, with a test that checks each call against the mailer's real signature.

## v0.2.0-beta · 2026-10-23
- **Steven's takes (My takes, phase 1):** the owner's own view in the edition, verbatim, labelled "Steven's take".
  - Once the edition is written, a private "AI Briefing · Your takes" email lists slots: 0 (the day), T (Top of
    mind), and 1 to N (each Must-read story). Reply "1: ..." from a phone; "done" sends early, "skip" means none.
  - Your own words on a link you post in the team Slack channel count as your take on that story.
  - The edition waits until **09:15** or "done" (`./np takes done`, or `takes-done` in the run queue).
  - Each take is checked for private names, owner addresses, personal links, disclosure phrases and the
    confidential marker. One that fails is held back and listed to you, never published.
  - Takes appear on the site and in the email, and the host reads each one after its story in the podcast. Only
    the briefing audio is re-rendered.
  - Retries leave a waiting run alone; a failure ships the edition without takes.
- `./np takes status | email | preview | done`.
- Fix: the Slack reader closed or leaked its HTTP client when it found your own LinkedIn posts.

## v0.1.14-beta · 2026-10-23
- **First-lines check for the daily briefing:** the day in brief and Top of mind are now checked against the
  edition's own body, as deep-dive summaries have been since v0.1.9 (`consistency.check_briefing`). A figure
  belongs to its whole story, so a line can name the company in its lead. A sentence that ties a figure to the
  wrong company, or says something wasn't disclosed when the body gives it, is dropped.
- **Across days (flag):** a "not disclosed" claim is compared with the previous 14 editions and flagged for review
  if an earlier day gave the figure for the same company.
- The "not disclosed" test is stricter everywhere: a question asking for a figure, or a sentence saying it's
  lacking, no longer counts as giving it, and it must be about the same company.
- `./np consistency [DAY|all]` (also a run-queue recipe) runs the checks over published editions as a dry run.
  Over all 18 editions and 8 deep dives it found one misattributed figure (10-22's day in brief) and two
  cross-day flags (10-23).

## v0.1.13-beta · 2026-10-23
- Fix: the run queue's launchd tick never started a job. Its quick idle check listed both queue folders with `ls`,
  which fails whenever one of them is empty. It now checks each file, and a test runs the real `./np runner tick`.

## v0.1.12-beta · 2026-10-23
- **Run queue:** releases, corrections and checks can be started from the Claude chat instead of pasted into a
  shell (`pipeline/runner.py`, `./np runner`, docs/plans/run-queue.md). Claude queues a named recipe and the Mac
  runs it. There are three tiers: tests, staging and verify run at once; corrections and publish need Steven's
  yes in the chat; releases, rollbacks, approvals and the public code push need Approve in a dialog on the Mac.
  The click grants presence for that job only (`pipeline/presence.py`), and no file can stand in for it. Release
  invariant 10 guards the runner. One-time setup: `./np runner install`.
- **Docs stay current:** release-gate tests now require every public module to be described in a hand-written doc
  and every diagram to be used. Each release lists the modules that changed while their docs didn't ("docs to
  review"), in the approval dialog and in `data/state/docs-impact.json`, for a weekly docs refresh.
- **Docs:** Fact checking is rewritten as "Grounding and fact checking": six layers, a new diagram, why the
  first-lines check exists, corrections and known gaps. Architecture gains sections on grounding, the run queue
  (with a diagram) and keeping docs current, plus every smaller module.

## v0.1.11-beta · 2026-10-23
- Fix: v0.1.10's public code push was refused again, correctly: a code comment and the changelog named a
  portfolio company. Both are reworded, and the dev test now builds the whole public export and fails on any
  private term, not only in test files.

## v0.1.10-beta · 2026-10-23
- Fix: v0.1.9's public code push was refused, correctly, because a new test used real portfolio names. The test
  now uses made-up names, and a test fails in dev whenever any test file names a private term, so the release
  can't be the first place it's caught.

## v0.1.9-beta · 2026-10-23
Fix: on 2026-10-23 the deep dive's body was correct, but its summary and "Why today" lines, which readers see first
in the email, on the site and in the podcast notes, said a legal-AI company disclosed no ARR and that "a vendor"
claimed a $21M saving. In fact the company disclosed ARR, and the $21M was an investor's post about a different
company. The day before, an unsourced Agenda line had called that investor the other company's "founder".
- **The why-today line comes from the checked body:** it's written from the deep dive's checked "why today"
  section, no longer copied from the previous day's topic suggestion.
- **A header check (`pipeline/consistency.py`) for the summary and why-today lines:** a sentence is dropped if a
  figure isn't in the checked body, if it names none of the companies or people the body ties that figure to, or if
  it says something wasn't disclosed when the body or a source gives it. Spelled-out figures in scripts count. If
  nothing in the summary survives, the checked opening is used.
- **Agenda lines can't assert unsourced roles:** "founder", "CEO", "investor in" and similar must appear in the
  item's own source text; otherwise the line becomes neutral.
- **Deep-dive text is guarded like the briefing:** a shipped deep dive changes only through a correction, and its
  page shows the correction note.
- **`./np correct DAY "what changed"`:** records a hand edit to a shipped edition as a correction, shown on the day
  page and the deep-dive page.

## v0.1.8-beta · 2026-10-23
Fix: the 2026-10-23 edition was held at 05:26 and again at 06:30. The release gate re-ran the whole test suite
during the morning run, and one release test that checks for a running daily run saw the real one and failed.
The same check blocked the backup's git push.
- **Released code isn't re-tested in the morning:** once a code and settings fingerprint has passed the full gate
  (tests included) and is approved, later checks accept it without re-running the tests
  (`data/state/release-passed.jsonl`). Changed code is still fully checked.
- **Tests never read the live machine:** test runs set `NP_TESTING=1`, `run_in_progress` doesn't look at real
  processes under it, and the release tests mock it too.
- **The evening preflight tests tonight what runs tomorrow:** if the code hasn't passed the full gate yet, the
  preflight runs it at 20:30 and emails the owner if it fails, instead of finding out at 05:00.
- **The pre-push hook uses the same fast check** (`--release-check require`), and `./np release` reinstalls the
  hooks.

## v0.1.7-beta · 2026-10-22
Shipped editions don't break. Once a day's email has gone out, that day is shipped (`pipeline/shipped.py`), and:
- **Publish guard:** before every production publish, the new site is checked against what readers already have.
  It refuses (the live site is untouched and the owner is emailed) if any of these hold:
  - a shipped day page or deep dive is missing;
  - a shipped edition's text changed without a correction;
  - a shipped MP3 inside the retention window is missing;
  - the home page or a feed is missing, or the podcast feed would shrink.
- **Corrections are explicit:** rebuilding a shipped day (`rebrief`, `reprocess`, `remaster`) needs
  `--correct "what changed"`, and the page shows "Corrected <date>: …".
- **Remasters keep the old audio:** the earlier MP3 is carried over from the live site, so no audio URL breaks.
- **After-publish check:** once the site is live, the newest shipped pages, both feeds and the latest MP3 must
  answer. If not, the previous site is put back automatically, the email is held, and the owner is emailed.
  `./np publish restore` does the same by hand.
- **The email waits for a good publish:** if the publish fails or the after-publish check fails, no subscriber
  email goes out. Before, it went anyway.
- **Audio retention:** 30 days on the site and in the podcast feed, up from 14. 60 days would be about 1 GB, the
  GitHub Pages limit.
- **Slack:** links any member posts in the team channel now count, links only. Who posted is never stored, and
  their text is never used.
- **Staging preview:** carries only the newest day's audio. The first full preview push timed out.
- **Site pushes are sturdier:** a push that stalls (under 1 KB/s for 60 s) fails and is retried once over
  HTTP/1.1, instead of hanging the morning run. Pushes no longer use one huge buffered upload, which is what
  GitHub was timing out with HTTP 408.

## v0.1.6-beta · 2026-10-22
- Development preview: `./np staging publish [setup]` publishes the dev checkout's site to its own Pages repo
  (sgwoods/ai-briefing-staging). The preview has a banner on every page linking back to the published site, is
  kept out of search engines (noindex, robots.txt), and has no subscribe form and no podcast feed. Staging can
  publish only there, and production never publishes there.
- `./np staging compare [DAY]`: staging against production for the same day: sections, counts, words, source
  links, the evidence mix, fact-check counts and audio length, plus the privacy scan of the preview and a diff of
  the edition. Writes `logs/compare-DAY.md` and flags what needs review.
- Fix: a staging run no longer copies its MP3 into the owner's iCloud folder. The first staging run had
  overwritten that day's copy. It no longer deletes iCloud files either.
- Tests always run as production (`NP_ENV=production`), in either checkout.

## v0.1.5-beta · 2026-10-22
- Fix: the scheduled jobs had been firing exactly one hour early every day (the 05:00 run started at 04:00, the
  20:30 preflight at 19:30). launchd now only ticks every half hour, and the Mac's own local clock decides when a
  scheduled time has come (`pipeline/schedule.py`, `./np scheduled`). Times must be on :00 or :30.
- Releases refuse checkout-local files (`.venv`, `.env`, `.staging`) committed on dev; `.venv` is ignored as a
  link too.
- Fix: rebuilding an edition (`./np rebrief`, `./np staging run`) failed with KeyError 'critique', because the
  evidence check on Must reads needs the critique model, and a rebuild had stopped loading it. Found by the
  first staging run.
- Git safety: every git call in the export, hub, dev and release code ignores GIT_DIR / GIT_WORK_TREE from the
  environment, and the tests that build throwaway repositories clear them. A leaked GIT_DIR once pointed a test's
  `git init` at the production repository and wrote a wrong `core.worktree` into its config. Caught and fixed
  before any run used it.
- The first release built on dev and promoted with `./np release`.

## v0.1.4-beta · 2026-10-22
- Development checkout: `./np dev setup` creates a second working copy of the repository on branch `dev`, in
  staging mode. Inside it:
  - `./np staging sync` brings in production's latest data and fixes;
  - `./np staging run [DAY]` rebuilds an edition with the development code while outbound stays off, and
    `--email` sends the review copy to the owner only;
  - `./np staging reset` throws away what staging wrote.
- Staging outputs can't be committed: the pre-commit hook refuses data paths in a staging checkout, archive
  commits are skipped there, alerts aren't sent, and services can't be installed. Staging runs keep out of the
  03:30–08:30 production window.
- Releases and rollback:
  - `./np release VERSION "reviewed: ..."` merges dev into production between 08:30 and 20:00, needs one
    approval, then tags the release and pushes the public code, the backup and the hub status. It refuses if
    production has stray code changes, a run is in progress, dev's version or changelog don't match, or the
    staging marker was committed.
  - `./np rollback "reviewed: ..."` returns the code to the previous release.

## v0.1.3-beta · 2026-10-22
- Documentation on the site at `/docs/`, rebuilt at every publish from the same markdown as the public code, with
  the diagrams embedded. Each page shows the running version and when it last changed. Linked from the footer and
  the hub page.
- Generated sections in the architecture document: current facts and a component table built from each module's
  own description. Drift tests fail a release if the document names a module that no longer exists, or doesn't
  name the current version.
- Release check: the tests line shows unittest's own summary.

## v0.1.2-beta · 2026-10-22
- Staging mode: a development checkout (marked by an untracked `.staging` file) can build everything but can't
  reach readers. The release gate refuses every outbound action there. The mailer allows only reads and review
  copies to the owner, marked [STAGING]. A new release-gate invariant keeps every outbound function behind the gate.
- The hub project page shows the latest release notes and links to the architecture document.
- Architecture document with four diagrams: system overview, the daily run, repositories and privacy boundaries,
  and the release flow (`docs/ARCHITECTURE.md`).

## v0.1.1-beta · 2026-10-22
- AI Briefing on the public project hub (sgwoods.github.io/public) as an exporting project: after each publish,
  `./np hub push` writes its status (19 fields, naming this released public commit) and its project page with the
  hub's freshness panel, and pushes only those two files. It refuses when the running code isn't the release.
- The site's old `/hub/` copy of the status files is retired.
- `./np log <command>` saves any command's output under `logs/`.

## v0.1.0-beta · 2026-10-22
The system as it runs today, labelled the first beta: a small number of outside readers.

- Daily edition: fetch from feeds, sitemaps, Bluesky lists, newsletters and Slack links; filter, summarize, rank,
  cluster into stories, critique, verify and fact-check; Top of mind, Must read, Worth knowing, Open questions.
- Evidence-weighted sources: every source has a profile, and a Must read needs primary or reporting evidence.
- Podcast: a ~10-minute episode read by the host, followed in the same episode by the day's deep dive.
- Public site, podcast feed and RSS on GitHub Pages; a subscriber email sent after the site is live.
- Release gate on every outbound step: tests, secret scan, privacy invariants and Steven's approval of
  security-sensitive changes; owner alerts when action is needed; a cloud watchdog for missing editions.
- Reader feedback collected from email replies and triaged daily.
- Public code repository: an allowlisted, scrubbed export (`./np push-code`), MIT licence.
