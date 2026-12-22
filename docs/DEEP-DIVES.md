# Topical deep dives

A separate episode of about ten minutes (`deepdive.minutes` 10, up to `max_minutes` 13 when an important story needs
the context), also published as a readable article on its own page (site: `<day>/deep-dive/`, and the front page's
Deep dives section), after the daily briefing, on the day's focal point: a
breakthrough and its controversy, a concept suddenly everywhere (the "third scaling law": scaling compute
at inference time), a change in the trajectory of the field, or a story that has matured over several days.

- **Who decides:** Claude picks the topic from today's briefing, the past week and recent deep dives, and may
  say there is none today. Every day's suggestions (up to eight, `deepdive.candidates`; since v0.2.73) include at
  least three explainers for investors and business people (how something works and why it changes what can be
  built, what it costs or who wins), drawn from today, the past week's Must reads and Worth knowing, and the standing
  themes in `deepdive.technical_themes`. One a day (`deepdive.max_per_week` 7, since 2026-10-19), no repeat within 21 days unless something
  material is new. `./np deepdive --topic "..."` sets the topic yourself.
- **Why today, this week (12-15):** every suggestion carries a `hook_date`, the dated event that makes it the
  moment. A hook older than `deepdive.hook_days` (7), or a queued topic suggested more than 7 days before it airs,
  makes the dive **evergreen**: the writer is told so and its first sentence says it is an explainer rather than this
  week's news. A model "best" with no fresh hook gives way to the strongest fresh one (4+). The writer opens on the
  newest dated event; older events come after it as background. The deep-dive log records `stale_opening` when the first
  two sentences still name a date older than 7 days ("In July, ...").
- **How it is written:** an explainer for the ear, in six parts: why today → the idea plainly → what is
  established vs claimed → how the AGI-forward / AI-realist / market / policy readings differ (only where the
  facts allow) → our read and one diligence question → what would settle it. Claude may search the web for
  the paper, the lab's post and the strongest critique. Before voicing, the script is split into spoken paragraphs
  of at most about 90 words at sentence ends (`pipeline/scriptcraft.py`, as for the briefing), which the voice reads
  with a longer pause.
- **Length budget (weekly critic 12-19, suggestion 4):** after the checks and before recording, a daily dive over
  `deepdive.max_spoken_words` (default 1700 in code, a ceiling above the ~1500-word, 10-minute norm: the last 14 daily dives ran 1257-1692; Opener and Outro
  counted, Steven's take neither counted nor cut) is trimmed deterministically by `deepdive.trim_to_budget`: whole
  spoken paragraphs go first, lowest value first (a recap, a second example, a paragraph repeating another; figures,
  quotes and named sources count up; a paragraph the next one refers back to is kept); if still over, whole exchanges
  (a turn and its reply) in the two-voice parts. Never cut: each part's first paragraph (so the opening stays and
  every section keeps its point), the sceptic's turns in single-paragraph form, the closing paragraph and the closing
  exchange; every section keeps at least one exchange. Nothing is rewritten. The summary and "Why today" lines are
  checked against the trimmed body. A failed trim logs and records the script as written: the budget never blocks or
  skips a dive. The run log notes `trimmed` and the check note lists each part left out. The Saturday flagship has
  its own `deepdive.flagship.max_spoken_words` (default 3300, its 22 minutes); special editions are not trimmed.
  `0` turns the budget off. Over 12-06 to 12-21, the daily dives ran 1,212 to 1,590 words (8.2 to 11.6 min); three
  would have lost one paragraph each (12-09, 12-14, 12-16).
- **Checks before it airs:** every source link is opened with a browser User-Agent (dead ones dropped; a 403 or
  429 counts as live when archive.org holds a snapshot; a known paywalled outlet — WSJ, FT, NYT, The Information,
  Reuters, Bloomberg and similar — keeps its citation labelled "(paywalled)" in Sources and its text is not read;
  fewer than 2 live sources, or none open, → no episode);
  quotation marks survive only around words found in the archived or fetched text; sentences with a $ or %
  figure found in no source are cut; private names are removed; markup or banned words fail the episode.
  The summary and "Why today" lines are then checked against the finished body (`pipeline/consistency.py`, since
  v0.1.9): a sentence whose figure, company or "not disclosed" claim the body doesn't support is dropped. Since
  v0.2.33 the script's factual sentences are also checked against the dive's sources, turn by turn, before it is
  recorded, and rewritten or left for Steven in the draft Doc (`./np audit deepdive DAY` is a dry run). See
  docs/FACT-CHECKING.md (4e).
- **No story twice (v0.2.5):** when the deep dive covers one of the day's Must reads, the briefing keeps that story
  to a sentence and a pointer to the deep dive, in the written edition, the email and the podcast.
- **In the podcast (2026-10-19):** the deep dive follows the briefing in the same episode. The briefing host
  ("I'm Michael" in the first line) closes by promoting today's deep dive and where to find it (the web page, with
  the written edition and every past episode), hands off to Bella, and the deep dive's sign-off closes the episode.
  The feed carries one file per day (`briefings/<day>.podcast.mp3`, "… · with deep dive: <title>"); the web page
  keeps separate players for the briefing and the deep dive. If the briefing audio was made without the hand-off
  (a deep dive made later by hand), the deep dive stays a separate bonus episode.
- **Where it goes:** briefings/deepdives/<day>.md (show notes + sources), .script.md, .mp3. The podcast feed
  lists it as a bonus episode "Deep dive: <title>" right after that day's briefing; the day's page links to it.
- **The weekly flagship (v0.2.18):** Saturday's deep dive is a two-voice episode of about 22 minutes on the
  week's topic most worth understanding (the first topic in Up next, drawing on the whole week's Must reads). Bella
  hosts; Michael is the sceptic, whose job is to push back on the evidence. Same evidence rules and checks as the
  daily deep dive; the article reads as a conversation under the usual headings. The editor's note on Friday says
  so. `deepdive.flagship` in config.yaml (weekday, minutes, names, the sceptic's voice) or `enabled: false`.
  We review it after four weeks with the weekly critic.
- **Sceptic interjections in the daily dive (2026-12-10):** on other days the flagship's format comes in small
  doses. In the evidence and readings sections Michael, the briefing's host, breaks in two or three times with the
  question a careful listener would ask, and Bella answers; the other sections stay hers. The opener says "Michael
  stays on to test the evidence" (also when the dive is re-recorded: until 12-20 a revoice after a fact-check choice
  gave it the flagship's "weekly deep dive" opener), and the written page shows the exchange with speaker labels. Same voices and
  checks as the flagship; special editions and the flagship itself don't use it. `deepdive.interjections` in
  config.yaml (enabled, sections, turns).
- **Pacing and names (12-21, Steven: "inappropriate breaks (Bella addressing Michael)"):** Kokoro pads every clip
  with ~0.4 s of silence at both ends, so a change of speaker was ~2.1 s of dead air and a paragraph ~1.5 s.
  `audio.trim_edges` cuts each clip to 0.05 s of air before the set pauses (0.25 s sentence, 0.6 s paragraph, 0.9 s
  section), and two turns of one exchange get `TURN_PAUSE` (~0.5 s heard). On the 12-21 evidence exchange: 11 gaps
  over a second before, 1 after; 3.1 min became 2.9. The prompts keep names rare and only as a turn's first word.
- **Its own podcast (v0.2.17):** the deep dives also have a feed of their own, `deepdive.xml` ("AI Briefing: Deep
  Dive", with its own cover). The daily show keeps the deep dive after the briefing, through the host's hand-off.
  The site's Deep dives section, each deep-dive page and the email link to the deep-dive feed.
- **When:** planned during the morning run before the briefing audio (so the briefing hands off to it), written and voiced right after, then published and mentioned in the email.
- **Picking from the editor's note:** your private note (since 12-15 inside the 15:30 draft email, after the draft;
  alone at 15:30 when no draft email goes out; `email.editor_note: true` = the old note after the morning email) gives
  every topic its own buttons: the next to air (Add your take, Brief the editor, Move down, Dismiss; in the draft email
  that is the topic after tomorrow's, since the draft is tomorrow's), the rest of Up next (Make next, ↑, ↓, Add your
  take, Dismiss), each new suggestion (Make next, Add to Up next, Add your take, Dismiss), and "Suggest as a deep dive"
  on today's deep dive and each watchlist mention. Each button opens the private queue page with that one change ready
  to confirm (an email link never changes anything by itself); the page has the same buttons and a take box on every
  topic (signed owner links, 8-day expiry).
- **Your take on a deep dive (v0.2.11):** type it on the queue page or on the dashboard's Deep dives page, any time
  before the run that writes it. It is read verbatim as "Steven's take" at the end of the deep dive (its own section
  on the site and in the podcast), after the same privacy check as morning takes; a take that fails it is held back
  and stays private. Takes are opinion: never rewritten by a model, outside the fact check.
- **Queue:** dashboard /deep-dives: Claude adds up to 4 suggestions each morning; queue, reorder, dismiss or add your own. Up next goes first; otherwise the day's best (strength 4+). One a day; Up next is never left empty (the best suggestion is moved up if you queued nothing), and always holds three explainers: when fewer are waiting, the newest strong (4+) explainer suggestions join the end, your order kept (`deepdive.top_up_explainers`, `explainers_ahead` 3; v0.2.73). A day that ends with no deep dive sends a notification and an email and puts its topic back at the top of Up next; topics left "scheduled" for a past day that had none are re-queued the same way (`deepdive.requeue_stranded`).
- **When a day's dive fails** (weekly critic 12-19, 9C; 12-16 the 15:30 draft hit "Can't reach the API server
  (ENOTFOUND)" and 12-17 had none). `deepdive.run_or_next` sorts the failure (`deepdive.transient`):
  - *The line or the subscription* (network, usage limit, timeout): the topic stays scheduled for its day (it is not
    marked failed), no second topic is tried, and a failed record with `transient` (and `advance` for the 15:30 run)
    goes in data/deepdives.jsonl. The evening check (`schedule.preflight`, 21:00 then 23:00) redrafts it once when
    `claude -p` answers (`deepdive.retry_advance`, `deepdive.advance_retries` 1); the draft email goes out then,
    once. Still failing: the 05:00 run writes the same topic.
  - *The topic* (no live sources, failed checks): the topic is marked failed and the top banked explainer in Up next
    is tried once (`deepdive.fallback_topic`; else the top of Up next), through the same checks; the record says
    `fallback_from`. No evening retry: the 05:00 run writes a fresh one.
  - *No usable draft at 05:00*: the run says why (`deepdive_no_draft` on the run record), writes the day's scheduled
    topic (or the top of Up next) with the same fallback, then `_deepdive_missing` alerts if there is still none. A
    draft that exists is never re-held in the morning: it passed the checks at 15:30, and a revision from your notes
    that fails its checks leaves the draft standing. The edition never waits on any of this.
- **Voices:** briefing am_michael ("Michael", ~131 words a minute), deep dive af_bella ("Bella", ~157), changeable on
  the Tuning page. Script length is set from each voice's measured speed (`audio.voice_wpm`).
- **Opens as a page in a browser (12-21):** both feeds (`deepdive.xml`, `podcast.xml`) start with an `xml-stylesheet` instruction pointing at `feed.xsl`, which `pipeline/feedpage.py` writes next to them. A browser shows the show, the feed address with a copy button, Apple Podcasts / Overcast / Pocket Casts links and the latest episodes with a player; podcast apps ignore the instruction and read the same RSS at the same URLs. Chrome no longer runs XSLT (12-21, the live feed showed "This document cannot be formatted as intended"), so every subscribe button and footer link on the site opens `subscribe.html` instead: plain HTML with both shows, the one-click app links and the feed addresses with copy buttons. feed.xsl stays for Safari and Firefox. Since 12-22 the feed address itself is at the top of every page (`site._feed_strip`): the daily show's on briefing pages, the deep dive's on deep-dive pages, both on the home page, each with a Copy button and a "How to" link to the three-step how-to at the top of `subscribe.html`. A deep-dive page opens with "Part of the AI Briefing for <day>" and a button to that day's briefing; the briefing page shows the day's deep dive in a box near the top with "Read or listen".

## Since v0.2.29: drafts, takes, suggestions and the thread (2026-10-28 to 10-30)
- **The advance draft** (v0.2.31): at 15:30 tomorrow's deep dive is written and checked, and saved to Drive as
  "<day> · Deep dive · <title> (draft)" with a nudge and an email. Two boxes at the end: **Steven's take** (read
  verbatim after the episode) and **Notes for the editor** (what to change). At 05:00 the take goes in and notes make
  the writer revise the draft, which is checked again; then it is voiced and shipped. Only the two boxes are read.
- **The draft email mirrors the takes email** (v0.2.63, Steven 11-20): the 15:30 draft email carries the whole draft
  section by section, then two slots — **D** (your take, read after the episode) and **N** (notes for the editor) —
  with "Add" buttons that open a reply with the slot filled in, the same one-page form as the morning takes
  (`action=review&d=<day>`), and the Google Doc link. The 05:00 run reads all three (reply thread, form, the Doc's two
  sections); the latest words win per slot, notes are joined. The Doc stays the route for the car: open it and talk
  it through with Claude, which writes into the two sections. The mail script's `takes` action accepts D and N
  (deploy it after the release: Queue → deploy-mailer).
- **Brief for the editor** (v0.2.65, Steven 12-13): every scheduled, queued or suggested topic has a brief, the
  topic's angle (up to 1,000 characters), which the writer works from (`deepdive.angle_for`, plus the topic's search
  hints as "Look up: …"). Edit it on the dashboard's Deep dives page (a box under each topic, with search hints; saved
  through `/api/deep-dives/<id>/brief`), on the email queue page (a box per topic, op `brief`; the editor's note's
  "✎ Brief the editor" button opens it), or by email: reply **B: <brief>** to the draft email (or, with the
  old morning note, to that note about tomorrow's deep dive; or in the one-page form's B box). At 15:30 `draft_tomorrow` reads the latest B for
  tomorrow (`takes.fetch_dd_brief`) and puts it on the topic it just scheduled, before the draft is written. A B sent
  after the draft makes the 05:00 run revise the draft to follow it (as a note), and the topic keeps it. Emptying the
  brief puts the topic back as the angle. The mail script's `dd` action accepts `brief` and its `takes` action
  accepts B (deploy it after the release: Queue → deploy-mailer).
- **Not relevant, and why** (v0.2.66, 12-14): every deep-dive suggestion and every watchlist mention in the
  editor's note has a "✕ Not relevant" button. It opens the email queue page (op `irrelevant`; a mention travels as
  `m-<mention id>`, its "Company: title" in the topic column), which always asks "Why? e.g. a different company with
  the same name" in a short optional box. The same box is under each suggested or queued topic on that page and on
  the dashboard's Deep dives page (`/api/deep-dives/<id>/irrelevant`, with CSRF) and under each mention on the
  Watchlist page (`/api/watchlist/irrelevant`). A suggestion is dismissed (`not_relevant`, `not_relevant_why` on the
  queue item); a mention is hidden from the note and the dashboard (`watchlist.mentions` leaves it out). Every mark
  is a row of `data/feedback/not-relevant.jsonl` (`pipeline/notrelevant.py`): kind, company or topic, title, url, why,
  at, via. The next morning's suggestion prompt (`deepdive_pick.md`, `{{not_relevant}}`) lists the latest 20
  suggestion marks with their whys; the watchlist news gate learns from the mention marks (`watchgate.py`, in
  docs/ARCHITECTURE.md); the Saturday critic email lists the week's marks by company and, for a company with two or
  more, proposes a watchlist.yaml change (query exclusions, a qualifier) as text for the owner to approve; nothing
  writes watchlist.yaml. Clicks from email apply at the next run (`deepdive.apply_remote`). The mail script's `dd`
  action accepts `irrelevant` (deploy it after the release: Queue → deploy-mailer).
- **Takes edited in the Doc** (v0.2.25): after publication, a changed take in the deep-dive Doc re-records the deep
  dive and re-publishes its episode within 20 minutes; no email is re-sent.
- **Readers suggest topics** (v0.2.29): a link in the email and on every deep-dive page; suggestions enter the queue
  as "suggested by <name>" (or "a reader") and the episode credits them when it runs.
- **In Slack** (v0.2.28): the deep dive is a reply, with its own card, in the thread of the morning post.
- **Rebuilding a shipped dive** (v0.2.36–v0.2.38): the `deepdive-rebuild` queue job (auto tier from v0.2.37) runs
  `./np deepdive DAY --topic "..." --force` on the same topic, keeps the take Steven already gave, records a
  correction and publishes. A topic already in the queue is reused, and `--topic` exits 1 when no dive was written,
  so a failed rebuild records no correction.
- **No sources, asked again (12-22):** when the writer's answer carries no sources at all, it is kept in
  `data/deepdives/raw/` (private) and the writer is asked once more before the source check fails the dive.
