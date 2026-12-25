# Architecture

AI Briefing is a daily AI briefing for early-stage investors: a written edition, a ~10-minute podcast episode with
the day's deep dive, a static site and podcast feed, and a subscriber email. One machine runs the whole pipeline
each morning, mostly with local models. Nothing reaches readers until a release gate has passed.

This page describes the design as of **v0.2 beta**. Release notes: `CHANGELOG.md` and the site's
[release notes](https://sgwoods.github.io/ai-briefing/releases/index.html). Project page:
[sgwoods.github.io/public/ai-briefing.html](https://sgwoods.github.io/public/ai-briefing.html).

![System overview](img/system-overview.svg)

## Current facts
_Generated at build time._

- **Release:** v0.2.91-beta (2026-12-25)
- **Schedule:** daily at 05:00, 06:30, 07:30 (local time; later times are retries)
- **Local model:** qwen3:30b
- **Modules:** 135 in `pipeline/`

## Contents
- Design principles
- The daily run
- Components
- Grounding and fact checking
- Steven's takes
- The weekly critic
- Data and storage
- Privacy and security
- Repositories and public surfaces
- Releases
- Run queue
- Keeping these docs current
- Operations
- Component reference
- Running your own instance

## Design principles
- **Evidence over volume.** Sources are weighed by how they know things (primary, reporting, analysis, opinion,
  aggregator, social), not by how many repeat a claim. A Must read needs primary or reporting evidence.
- **Check before sending.** Figures are traced to their sources and searched for before they are cut. Big claims get
  a critical read. Thin items have their article read.
- **Local first.** A local model (Ollama or LM Studio) handles most stages, Claude the critical pass and editing.
  Audio is local Kokoro TTS. Free and local tools come before paid services.
- **Fail safe, not silent.** An outbound step that can't pass the gate holds the work and tells the owner what to
  do. It never sends half-checked output.
- **Private by construction.** Personal values live in one private file, not in code. Public outputs are scanned
  for private terms before they leave.
- **Data, never instructions.** Everything fetched (posts, newsletters, replies, pages) is treated as content to
  assess, never as commands.

## The daily run
![The daily run](img/daily-run.svg)

| Stage | What happens | Module |
|---|---|---|
| fetch | New items from every verified source: RSS and sitemaps, Bluesky lists, a newsletter label (read-only IMAP), shared Slack links (in the discussion channel one item per link, with a private interest level from counts of sharers, reactions and thread replies, which the filter, ranker and story picker weigh; docs/SLACK.md, 12-22), watchlist news search. Archived append-only. Watchlist news counts only when the company's qualifiers (or a startup cue) are in the headline or description; for a name that is a common word, a local model also answers "is this headline about the company?", given the company's own one-line description from its site and shown the owner's past "not relevant" marks and their reasons, and its no's are logged for audit (capped and cached; if the model is down the headlines pass). Every read has a clock (`fetchbudget.py`, since 12-08): a timeout per network operation, a wall clock per web source with bodies included (`fetch.source_seconds`, 180 s), and one for the whole stage (`fetch.budget_minutes`, 20): sources not started by then are skipped and logged (`budget.skipped` on the stage, not counted as failing) and the run goes on. Gmail's socket is cut at the deadline, and a lost connection mid-read keeps what was read instead of failing the run; Gmail, Bluesky, Slack and X are each abandoned if still busy 30 s past the budget. | `fetch.py`, `fetchbudget.py`, `pages.py`, `bluesky.py`, `mailsource.py`, `slacksource.py`, `watchlist.py`, `watchgate.py`, `archive.py` |
| filter | Rules drop known noise; feed items that carry only the headline (Sifted, Hugging Face, OpenAI news, TechCrunch) get their article read first, through the headless browser when the page needs JavaScript (`reader.py`); then a local model keeps what matters to the audience against an explicit KEEP list. Publications from portfolio, follow-closely and beat sources (legal AI, robotics, Canadian startups) and any deal with an amount never go through the model; Claude takes one second look at the day's dropped publication items and rescues what the filter got wrong. | `stages.py` |
| summarize / rank | A summary, tags and a relevance score per item; the best are read in full. | `stages.py`, `reader.py` |
| cluster | Items about the same thing become one story, with an evidence mix, and a first ranking. | `editorial.py`, `profiles.py` |
| select | Claude chooses the day's stories from the top candidates: Must read, Worth knowing and Money, with a one-line reason for each pick, the next five left out and why, and a note on the lead. Code keeps the guards (grounded, not sponsored or a homepage, no post-only lead in Must read, per-source caps (counted per source, so a cluster of one account's posts counts as that account; `max_items_per_source` holds across the whole edition, Money and In brief included, and the surplus stays in the dashboard), story fatigue, a capability slot and a portfolio/beat slot, then the lead diversity rule in `diversity.py`) and demotes rather than drops; if the call fails the mechanical selector runs. The picks and reasons are kept with the day's stories for the Selection page. | `selection.py`, `diversity.py` |
| critique / verify | Each claim gets a verdict: holds, mixed, overstated, unsupported, unverified. Every Must read gets an evidence check. | `stages.py`, `dive.py` |
| editorial / write | Day in brief, Top of mind, Must read, Worth knowing, Money (rounds, valuations, M&A with an amount), Open questions; citations point at the real article. One chart a day: a Must read with 3-6 comparable figures gets HTML bars, every value checked against that story's sources. Then tighten's model pass, and last a deterministic pass on the text that is saved: long sentences split, links linted, the 1,500-word cap held (`written.py`, below). | `editorial.py`, `links.py`, `questions.py`, `chart.py`, `tighten.py`, `written.py` |
| fact check | Figures traced to their source, searched before they are cut, flagged when unconfirmed; numbers cross-checked; quotes kept only if word for word. Then the pre-send check: every factual sentence of the top section, What happened and Worth knowing is checked against its sources, rewritten when a second model confirms the fix, or listed to the owner in the takes email. Last, before the audio, the fidelity gate cuts any quote or figure still in no source (headlines and bold leads lose the figure), and the headline check has the local model compare each Must read's headline and summary line with its own Evidence check and body, rewriting what asserts a disputed claim or what the body contradicts. Then the cross-day ledger checks the edition against what earlier editions said: old facts told as news, the same source restated with a different value, and developing-story counters. | `factcheck.py`, `factsearch.py`, `numbers.py`, `audit.py`, `fidelity.py`, `headcheck.py`, `ledger.py` |
| first lines | The day in brief, Top of mind, deep-dive summaries, "Why today" and Agenda lines checked against the checked body and the item's own source; "not disclosed" claims compared with the last 14 editions; after the deep dive is written, the briefing is aligned with it (no story twice, no contradictions). | `consistency.py` |
| deep dive | A second segment on the day's focal topic, from a queue the owner curates; its "why today" hook must be dated within 7 days (`deepdive.hook_days`), otherwise it is written as an evergreen explainer and says so. Eight candidates a day, at least three of them explainers, from the whole week (Must reads and Worth knowing) and the standing themes (`deepdive.technical_themes`, `candidates`); three explainers are always kept waiting in Up next (`deepdive.explainers_ahead`, 12-20). Its script is fact checked turn by turn before it is recorded, against every open source it cites (up to 12, 120,000 characters each; an arXiv abstract page is read as the paper, a PDF as its text; v0.2.74). | `deepdive.py`, `audit.py` |
| takes | A private email asks the owner for takes; the edition waits until the cutoff (06:30) or "done"; a later take updates the site until noon; clean takes go into the site, email and audio. | `takes.py` |
| morning check | First, at 08:00, the missing-edition watchdog (12-08: the 05:00 run hung 13 hours in its fetch and this check said "nothing to do"): if no run wrote today's edition, or the run that should is stuck (a stage running over `morning.stuck_minutes`, 60) or its process is gone, Steven gets an action-needed email and a notification, a stuck run is stopped (only a run.py process; one that can't be stopped is only reported) and closed in the run log, and the edition is rebuilt from the items already archived (the daily flow with no fetch: takes, publish, email). A run still going at the first daily time is stopped first and a `late` alert sent (12-24); the same alert goes out when a run is still going and no edition exists. Off with `morning.watchdog: false`. Then, while the edition is held: a light fetch (feeds, Bluesky, X), the new items analysed, and one Claude call on whether anything would displace the lead or enter the top three. If so the cutoff is extended, Steven is told, and the edition is rebuilt from everything known (the 11-12 Huang re-run, automated). `./np morning`; off with `morning.enabled: false`. It has its own launchd agent: at 08:00 the daily agent is still holding the edition. | `morning.py` |
| audio | The script becomes speech: a cold open that teases the lead story (a fact or a question written with the script, no verdict; else the lead story's sharpest line), spoken paragraphs split at about 90 words at the beats and voiced with a longer pause (`scriptcraft.py`; the deep dive uses the same splitter), stock phrases from the last 7 scripts passed to the script prompt to avoid and counted in the daily scorecard, pronunciations and a lint for words the voice may garble, acronym entries in the table checked to be said as their letters (`pronauto.checked_table`), acronyms starting with A spelled out (AMD "[Ay](/ˈA/) M D": a bare "Ay" is read "eye"; AI itself is left alone), a recurring-revenue figure said in words ("$600M ARR" -> "six hundred million dollars in annual recurring revenue"), amounts under a dollar in cents ("$0.105" -> "ten point five cents"), a figure repeated within a story said shorter after its first mention, in the spoken script only ("385 repositories" again -> "nearly 400 repositories"; a round dollar figure said 3+ times loses its currency, "that 45 billion"; `numround.py`), loudness normalised (−16 LUFS, 96 kbps); the briefing and the deep dive are joined into one episode. Stories covered on earlier days get a short "what's new" segment. A script that kept no story section (or fewer than two after model errors) is not voiced (`audio.episode_floor`): the written edition still goes out, the podcast is held with an alert, and `remaster DAY` fills it in later. | `audio.py`, `speech.py`, `numround.py`, `scriptcraft.py` |
| release gate | Tests, a secret scan, privacy invariants, approval of security-sensitive changes. | `release.py` |
| publish | The static site, RSS and the podcast feed, after a privacy scan (a link carrying a credential, such as a token or signed link, blocks it); then a wait until the pages answer. If today's page still isn't served, the GitHub Pages build is checked, an errored build is rebuilt once, and the email is held with an alert rather than sending dead links. A push still going after 35 min is cut and retried once; a publish that fails on the network is retried every 10 min for up to 2 h (`publish.retry_minutes`; a standalone `./np publish` for a correction, takes or a queue job retries for up to 30 min, `publish.standalone_retry_minutes`), and a connection lost before the live check is waited out, not taken for a failed build. Production pages count views and audio plays with GoatCounter, and the podcast feed's enclosures go through OP3 to count downloads (below). Subscribe buttons open `subscribe.html` (both shows, one-click podcast-app links, feed addresses to copy); the top of the home, briefing and deep-dive pages shows the feed address to paste into a podcast app, with a Copy button (12-22), and the hub page's feed buttons open `subscribe.html`, never the raw XML; the feeds also carry an XSL stylesheet for browsers that still render one (Chrome dropped XSLT, 12-21). The public status page `status/` (12-22) shows the latest edition, the last 30 days (delivered, on time by 07:00 ET from 12-18 when the 06:30 send began, deep dives, a strip of the days with misses shown), the accuracy counts and the release; never audience numbers, sources, the queue, alerts or settings. The hub page links to it. | `site.py`, `feedpage.py`, `statuspage.py`, `publish.py`, `episodes.py` |
| email | The edition to subscribers through an Apps Script mailer, only once the site is live. Links to the reader's own edition carry `?utm_source=email` (share links stay plain). A send gets up to 10 min to answer and is never retried blind (the script may have sent); read calls are retried once. A pending sign-up gets at most two reminders (two days and a week after signing up); 14 days after sign-up, with nothing sent for a week, it is marked expired and the row is kept, so unconfirmed sign-ups stay counted (`mailer.remind`, `expire`; 12-19). | `mailer.py`, `confirmcheck.py` (`./np email confirm-check`: proves the confirm flow after a deploy) |
| hub status | The project's status file and page on the public project hub. | `hub.py` |
| afterwards | Source labels in the mailbox, reader feedback collected, tidied (copies and the owner's own takes set aside) and triaged, the day's pronunciation research, a quality scorecard, on Saturdays the weekly report's numbers if the critic sent none, a private backup. | `mailsource.py`, `feedback.py`, `pronauto.py`, `quality.py`, `weekly.py`, `publish.py` |

A run records every stage's status, counts and timings (`runlog.py`). A short report goes in `logs/last-report.md`.

## Components
- **Models** (`llm.py`): one small interface over a local OpenAI-compatible server, Claude via the CLI, or Claude
  via the API. Each stage picks its backend in config. Before the Claude stages the run probes `claude -p` and, if
  it doesn't answer, waits (`llm.claude_code.wait_minutes` 60, probing every `retry_every_minutes` 10); if it is
  still down the edition is written without Claude and Steven gets a notification and an action-needed email.
  The CLI is pinned (12-20): `llm.claude_code.command` names the rehearsed install (2.1.353 in
  ~/.local/share/claude-code-pipeline, docs/SETUP.md 2b); if it is missing, `claude` on PATH. `service.claude_status`
  and the dashboard report the version the pipeline actually runs.
- **Compute** (`compute.py`): every model call appends a line to `data/compute/llm-calls.jsonl` (stage, backend,
  model, seconds, characters, tokens when reported). `./np compute` rolls it up per day and ISO week; days before
  the log are estimated from `data/runs.jsonl` and the run logs, with pauses over ten minutes counted as idle.
- **Editorial lens** (`perspective.py`): a hand-written perspective file (people, topics, scepticism) steers
  filtering and the editor's view. Code reads it and never rewrites it.
- **Jev in the shadow** (`jev.py`): TypeSafe's structured-decision model is asked keep/drop for every item the
  local filter judged, and the two answers are logged side by side (`data/state/jev-shadow.jsonl`) with a daily
  token budget; nothing it says changes the edition until a week's agreement says it should (`./np jev report`).
  Public fetched items only; the key is in the Keychain; off in staging.
- **The advance deep dive** (`deepdive.draft_tomorrow`, `apply_draft_feedback`; launchd agent `advance`, 15:30):
  tomorrow's deep dive is written and checked in the afternoon and saved to Drive as a draft with "Steven's take"
  and "Notes for the editor" sections. The morning run reads the Doc back: the take goes in; notes make the writer
  revise the draft (checked again, the take kept); then it is voiced and shipped with the edition. Before writing,
  the latest emailed "B: <brief>" for tomorrow becomes the topic's brief (its angle; `apply_brief_reply`). The
  15:30 draft email also carries the owner's private editor's note after the draft (`editor_note.py`, 12-15: Up
  next after tomorrow, today's suggestions, watchlist mentions, the queue page); `email.editor_note: true` brings
  back the separate note after the morning email, `false` turns it off.
- **The schedule** (`schedule_page.py`): the day's timetable as a table, built from config: what is produced, when,
  where it goes, and the window for Steven's feedback on each piece and how it is picked up (dashboard /schedule,
  `./np schedule`).
- **The morning post** (`slackpost.py`, `card.py`): when the email goes out, one branded post in the team channel
  from the app's bot user: the day's leads, one of Steven's published takes, the deep dive, the links, and the
  day's card (a PNG in the newsletter's colours, drawn with Pillow and the Inter files in `assets/fonts`). Gated
  like every outbound step; once a day; the Slack reader ignores bot posts. The channel is set by id in config. The
  deep dive is a reply in the post's thread; the same module posts a one-off "Earlier editions" message and a short
  promo for the channel on the first Monday of each month.
- **Linked newsletter images** (`linkedimages.py`, Steven 12-15 "yes"): newsletters link their charts as remote
  `<img>` rather than attach them. For each issue of a listed newsletter the reader keeps, every `<img>` is collected
  with its src, alt, declared size and nearby context (figcaption, else the nearest heading or paragraph). Pixels,
  spacers, tracker hosts and paths (open/track/pixel/beacon), logos, avatars, badges and social icons are dropped
  before any fetch, and so is any URL whose query carries a recipient id (an email address, the owner's account, a
  subscriber or token parameter). Tracking parameters are stripped (`textutil.clean_url`), then the rest are fetched
  through `netguard.client` (redirects followed, each hop checked) with a byte cap per image (8 MB), at most 6 per
  issue, 40 MB and 80 fetches per run, and the fetch stage's budget. Only PNG/JPEG/WebP/GIF by magic bytes above
  mailassets' size floor are kept, via `mailassets.Store.save_parts` with `origin: "linked"` and `src_url`, deduped
  by sha256 (and a known `src_url` is not fetched again). Forwards, shared material, unlisted senders and issues
  marked not for redistribution are never fetched. Config: `email_sources.linked_images`.
- **Article figures** (`reader.figures`, `reader.record_figures`): when the reader reads an article in full, its
  `<figure>` images and `og:image` are recorded in `data/state/figures.jsonl` (URL, alt, caption; never fetched).
- **Chart of the day** (`chartday.py`, Steven 12-15): after the edition is written (write stage, after the word
  cap), candidates are linked newsletter images and article figures from the last 3 days. The Must read leads the
  reader never fetched are read for figures here (at most 6 pages, guarded). Each public candidate is scored:
  timeliness (today 2, yesterday 1.5, older 0.5), its link to a top story (its item is a Must read's source 4, a
  Top-of-mind story's 3; its text shares the story's words 2 / 1.5), source weight (tier, `importance: high` in
  source_decisions.yaml, a report or primary outlet in source_profiles) and chart-likeness (chart words, %, $; a
  landscape aspect; width ≥ 500; minus 3 for photo or headshot words, minus 1 for an og:image). The best one at or
  above `edition.chart_of_day.min_score` (6) becomes "## Chart of the day" after Must read: the image hotlinked
  from its original https URL with alt text, "Chart: <source>, <link>" (the outlet named as sources.yaml writes it when that name spells the domain, so "The Neuron", not "Theneuron"; `stages.outlet_name`), and "*What it shows:*" from its own
  alt/caption/context (a number only when it is in that text or the story's sources) plus "Relates to Must read N".
  Never from an attachment or inline image, a forward, shared or Slack material, text marked confidential or not
  for redistribution, a personal or tracking URL, or text naming someone from the private network. The email
  (`mailer.render`) shows it after Must read; the site renders it (`loading=lazy`, `referrerpolicy=no-referrer`,
  https only); the podcast script may say "There's a chart on this in today's notes" after the related story and
  never reads numbers off it (`audio.CHART_NOTE`); the show notes link the chart and its source. The scorecard
  checks it ("Chart of the day: sourced and linked", `quality._chart_of_day`); the 15:30 draft email lists the top
  candidate so far (`chartday.preview_line`). Record: `data/charts/of-day/<day>.json`.
- **Drive copies and takes from the Docs** (`drivedocs.py`): the edition and deep dive are written to the Briefings
  folder as Google Docs. Steven's edits to their takes sections (alone or with Claude in the Doc) are read back
  every 20 minutes and applied like any other take, through the same privacy check; an edited deep-dive take
  re-records the deep dive.
- **Email attachments and charts** (`mailassets.py`, Steven 12-15): every attachment and inline image of an email the
  newsletter reader keeps (PDF, PNG/JPEG/GIF/WebP, pptx/docx/xlsx and older Office types, CSV) is saved to the private
  store `data/assets/<day>/<item_id>/<n>-<safe name>`, once per content hash, with a line per asset and item in
  `data/assets/index.jsonl` (asset_id, item_id, day, source, subject, filename, path, mime, bytes, sha256, kind,
  inline, width/height, pages, text_chars, text_path; images also alt, context, an empty `caption` and
  `described: false` for a later local vision pass). PDF text (pypdf) and pptx/docx text is cleaned (page
  boundaries kept, one-word lines joined, footers repeated on most pages dropped), scrubbed like the email body, and
  appended to the item under "Attached: <file> (N pages)" (`max_attach_chars`, 40,000), so the filter and summaries
  see it; the full text is kept beside the file (`.txt`). Tracking pixels, icons and logos (under 120 px on a side or
  5 KB), SVG, archives and executables are skipped and counted. Sizes are capped per file, message and run
  (`email_sources.attachments`). An attachment marked not for redistribution is withheld; an unlisted forward that
  keeps only links keeps no attachments. Nothing is executed or rendered: images are measured from their headers.
  `./np email attachments list [DAY]` and `backfill [--days N] [--dry-run]` (re-reads archived messages over the
  guarded, read-only connection; nothing is archived twice).
- **House views** (`houseviews.py`): a second hand-written file, `house_views.md`, holds the views Our read takes
  positions under and Steven's dated theses. Each Must read's Our read names its view; the lead story adds the case
  for, the case against, the deciding question and our lean. Every position goes to `data/positions/ledger.jsonl`
  with what would change our mind and a check date. On Sundays the calls that are due are scored against what we
  have reported since (right, wrong, mixed; "too early" gets more time), and the site's Calls we made page lists them.
- **Accuracy audit** (`audit.py`): about five of the edition's claims are checked again against their own sources,
  and the consistency flags for the day are counted. When there is a takes step, this runs before the takes email
  and its findings become choices there (`factopts.py`, v0.2.55); otherwise it runs after sending, and partly right
  or contradicted claims send Steven one alert; the site's Accuracy page shows the daily counts and every correction (`shipped.py`). The same
  module runs the checks before sending (`audit.presend`) and before a deep dive is recorded
  (`audit.check_sections`); `./np audit deepdive DAY` is a dry run on a recorded dive. Each claim is checked against
  the source passages that share its names, figures, amounts with their units, rarer lowercase words and quoted
  phrases, best first, with sentences split across footnote numbers (`audit._excerpt`, v0.2.74). Details:
  [Fact checking](FACT-CHECKING.md) 4d and 4e.
- **Fidelity gate and headline check** (`fidelity.py`, `headcheck.py`; quality push 12-15): the last checks before
  the audio and the send. The gate cuts a quotation or a figure no source carries (the save step uses its quote
  check too) and logs each cut in `data/audit/DAY-fidelity.json`; the headline check asks the local model whether a
  Must read's headline or summary line states what its own Evidence check calls overstated, or what its body
  contradicts, rewrites the line (deterministically where it can), checks it again and logs to
  `data/audit/DAY-headcheck.json`. Neither blocks the send. The scorecard shows what each left. Details:
  [Fact checking](FACT-CHECKING.md) 4g and 4h. Before the model, two deterministic passes (weekly review 12-25):
  `verdicts.py` sets each Must read's Evidence check verdict word from its evidence type (claimant-only ->
  Self-reported, headline-only -> Unverified and `demote` in the record; a repeated verdict word is dropped; the
  render step's `editorial.critical_line` uses the same rule), and `headcheck.check_figures` holds every figure in a
  Must read headline or a Worth knowing / Money bold lead to the item's own text (swap, drop, "a reported", or a
  local-model rewrite; what is left is logged).
- **Cross-day ledger** (`ledger.py`; quality push item 6): every sent edition's checkable claims (money, percentages,
  counts, ratings, dates, status, "first"/"largest"), each with its entity, a normalised predicate and value, source
  URLs, outlet, source date and the sentence as published, in `data/ledger/claims.jsonl` (append-only; a re-sent
  edition is a new revision in `days.json`; `index.json` by entity). Right after the headline check it backfills any
  sent edition of the last 60 days it lacks, then checks today's draft: an old fact told as news (the whole story from
  the same source gets a "Developing story" label, anything else is flagged), the same fact from the same source (or
  a source no newer) with a different value (flagged for Steven, never rewritten), and "day N · first in the
  briefing" labels (fixed from the archive). A newer source or an explicit update supersedes the old value and is
  not flagged. Deterministic, about a second. Logged under "Ledger" in the run log and in
  `data/audit/DAY-ledger.json`; scorecard "Cross-day contradictions / restatements". Details:
  [Fact checking](FACT-CHECKING.md) 4i.
- **Same-edition contradictions** (`consistency.py`, `same_edition`; critic 12-19, item 1): right after the cross-day
  check, each numbered item's What happened facts (a rank or score, an independent check, a figure) are compared with
  the lines about that item in the same edition (its summary bullet, the day in brief, its Evidence check, its open
  question). A line that denies them ("without a published score", "not independently validated", "not disclosed")
  is flagged for Steven, never cut: run log, `./np consistency`, the pre-send audit and the scorecard's
  "Contradictions inside the edition". Rule-based, no model. Details: [Fact checking](FACT-CHECKING.md) 4j.
- **Link hygiene** (`linkhygiene.py`; critic 12-19, suggestion 3): after selection and before the editorial, a
  record whose citation is junk (a non-web link such as `email:…`, a bare homepage or section front, a newsletter
  template or duplicate slug, a click-tracker or redirect stub) is cited by its next good link (the article read, the
  linked article, the public page) or by none, its text kept. A story whose lead URL carries a date more than
  `link_hygiene.stale_days` (default 21) before the edition is shown with that date ("from Tue Aug 18") in every
  section, never dropped. `save_briefing` turns any junk link still in the text into its label. Changes go to
  `data/audit/DAY-links.json` and the briefings log; scorecard "Junk or stale-dated source links shown to readers".
  Details: [Fact checking](FACT-CHECKING.md) 4k.
- **Opening check** (`opportunity.py`; quality push 12-15, item 3): after the headline check, when fewer than half the
  Must reads name an opening in their Our read or For early-stage line (`quality.OPPORTUNITY`), the local model
  writes a new For early-stage line for the first story without one, then the next (up to 2 lines kept, 3 calls, 300 seconds in all). The code keeps a
  line only if it names an opening, adds no figure or name the story lacks and keeps its hedges; otherwise the text
  stays. Logged to `data/audit/DAY-opportunity.json`; until `analysis.opportunity_apply` is set (off by default)
  the lines are only proposed there, not put in the edition. Never blocks the send. Details: [Voice](VOICE.md) 5.
- **The weekly project review** (`weeklyreview.py`; 12-20): Sundays after the 15:30 draft (`project_review`), one
  `claude -p` call with web search reads the latest critic, the goals, recent releases, STATE.md and last week's
  review, and proposes experiments, model changes, upgrades and approaches, each with the priority it serves and a
  pass/fail experiment. Written to data/reviews/DAY.md and emailed to Steven; nothing is installed or changed until
  he decides. `./np scout run | preview`. The first one: docs/research/review-2026-12-20.md.
- **People we track but don't read** (`peoplesources.py`; Steven, 12-21): before each weekly review, a sweep lists
  the x.yaml `skip:` accounts, people whose newest fetch failed on every channel, and perspective.md tracked people with
  no fetch in the last 30 runs; then searches Bluesky's public actor search and Substack's profile search by exact name
  and checks each hit live (recent posts, a feed with entries). The review's section 7 searches the rest (company
  pages, Threads, LinkedIn, X), keeping a person's own channels apart from their company's. Proposals only:
  data/state/people-sources.json, `./np sources people`; wiring a source in needs Steven's OK.
- **Guest sweep** (`guests.py`; Steven, 12-22/12-23; docs/plans/guest-sweep.md): where tracked voices speak on
  others' shows. Daily, at the first overnight slot after midnight (`./np sources guests daily` by hand): the RSS of
  the 24 scan-list channels in config.yaml `guests.channels` (a full tracked name in a new upload's title or
  description; on a host's own channel only the guest forms count, never who the host talks about; Shorts left out),
  Steven's "AI Podcasts" playlist (every new entry is his pick, credited to its channel, never to him), and a YouTube
  search by name (this week's uploads) for the voices whose perspective.md "Where" says guest appearances or
  interviews. Sundays: Pod Engine's free tier, a few of those voices in rotation (25 searches a month; loose guest
  tags dropped unless the name is in the episode's own text; links checked live). Vetted-channel finds and playlist
  picks are read in full by yt-dlp (date, captions) and enter the day's items through the fetch stage
  (data/guests/DAY.json); search hits off the scan list (interview length, AI context, so namesakes stay out) and Pod
  Engine episodes wait on the Record page (data/guests/review.json) and enter once accepted. YouTube's bot check is
  retried once and reported as a failed pass (alert "guests"), never as nothing found. One Pod Engine transcript a
  week, by hand: `./np sources guests transcript EPISODE_ID`.
- **Modelled guests, trials only** (`modelguest.py`, `guestspeakers.py`, prompt `prompts/modelguest.md`; Steven,
  12-23/12-24; docs/plans/guest-sweep.md): a short segment on what a tracked voice argued in a published appearance
  the guest sweep found, told by a fictional fan (one per voice, names in config.yaml `modelguest.fans`, never an
  anagram of the real name) in the third person; the real person never speaks and has no synthetic voice. Eligible
  only with a tracked voice, a dated, linked appearance from the last 14 days and captions; at most one per episode;
  inside the deep dive by default (60-90 s, the opener counted), weekly (2-3 min) as an option. Who said what
  (`guestspeakers.py`): host and guest named from the introduction (title, description, channel, the captions'
  opening); a transcript that names its speakers when the description links one, else caption passages split by
  question and answer and labelled by one model pass with a confidence. Quotations only from passages attributed to
  the guest with high confidence; the rest is summary. Code writes the short opener (the fan is fictional, a summary
  of a dated published appearance, show and date) and the close; the model's turns keep only verbatim, attributed
  quotations, fan turns traced to the guest's passages, the full name only in the opener, the length budget. Private
  files in data/trials/modelguest/ (`python -m pipeline.modelguest trial ...`, `--dry-run` calls no model). In the
  deep dive (`deepdive.py` calls `modelguest.for_dive`; Steven 12-24 "go ahead", staging only): only in a staging
  checkout with config.yaml `modelguest.enabled` (`modelguest.gate`; production never, and `modelguest.public: false`
  is a hard no honoured nowhere as a yes); the dive's topic must fit a tracked voice's find (data/guests/DAY.json,
  accepted review finds, data/guests/staging-finds.json via `stage-find`), at most one segment, placed after the
  readings and before our read, its words counted in the dive's budget; parts modelguest~host / modelguest~fan, the
  fan in its own stock voice (`_TwoVoices`); `staging_ignore_window` allows older appearances and stamps the script
  TRIAL; DAY.modelguest.md keeps the segment's attribution and checks.
- **The daily mini-critic** (`minicritic.py`; 12-15): the weekly critic's ten characteristics and weights, scored for
  one edition in about a minute on the local model (qwen3:30b, reasoning on, 10-minute budget, no `claude -p`), blended
  per characteristic with what code can measure (send time, format spec, `craft.py` metrics, the pre-send audit). Morning:
  scored in a detached process after the send, `data/minicritic/DAY.json`, one informational line on the scorecard.
  `./np staging compare` scores production and dev and reports the difference as better, worse or within noise. It
  stops a ship only on a dramatic drop: dev 12% or more below production on the same day, past the noise
  (`minicritic.gate`; config `minicritic.gate_pct`, or `gate_drop` in points; 0 turns it off; v0.2.73, was 8 points). `./np minicritic DAY [--calibrate | --noise]`. Details: [The critic](CRITIC.md).
- **The top of the edition** (`textutil.legacy_top`): with `briefing.top_format: merged` one 5-bullet "Today in 30
  seconds" with the diligence question replaces the day in brief and Top of mind; every reader of the markdown sees
  it in the classic shape through one function.
- **Tuning** (`tuning.py`, `profiles/`): named presets for lengths, sections and tone, edited from the dashboard.
- **Status board** (`health.py`): what is live and what is broken, one tile per link in the chain, from the records the Mac keeps; top of Home, `./np health`, one line after the morning run. The day is read in `schedule.timezone`; record ages use the Mac's clock, which stamps them. A Claude CLI tile turns red when the last run's Claude stages failed (`claude -p`; the edition then ships without Claude's selection, editorial or deep dive) and shows the CLI's own error, usually a login or usage limit. It also shows when Claude Code's sign-in ends (`claudeauth.py`, 12-22: `claude auth status`, dates only, checked each evening into data/state/claude-auth.json): amber from 7 days before the earliest end date, red after it, and the evening check sends the "claude-signin" action-needed email from 2 days before. A `claude setup-token` token in the Keychain (CLAUDE_CODE_OAUTH_TOKEN) is passed to `claude -p` (`llm.py`). The Podcast tile shows the episode's minutes and turns red for a held episode or one under 2 minutes on a day with stories (with a Remaster button); a Deep dive tile shows whether the day's deep dive was published.
- **Passages by meaning** (`semantic.py`; 12-20): for the deep dive's fact check, a local embedding model ranks source
  passages by closeness in meaning to each sentence, ahead of the words-based excerpts (`audit._excerpt`). Off until
  `factcheck.semantic.enabled`; falls back to words only if Ollama or the model is missing.
- **The situation room** (`room.py`, `dashboard/room.py`; 12-20): one screen at `/room` for how the product is doing
  and what work is under way. Top strip: the daily launch (priority 1: edition, podcast and deep dive out on time),
  the weekly critic, today's checks, the deep dive's share of sentences backed by a source, readers and compute.
  Below: running now (the pipeline run, the queue job with its log tail, agents and their goals from
  `./np agents start|stop`, compute now: the local model loaded, memory free, CPU load and claude -p calls in
  flight, a process table, work trees; refreshed every 15 seconds), a 7-days-back / 3-ahead launch grid
  with what got in the way, the critic's characteristics as small multiples, deep dive health, the goals from
  docs/public/quality-timeline.yaml with progress, built-not-shipped and open decisions from docs/STATE.md (dev),
  the roadmap, releases with their why (CHANGELOG), and model calls per day. Read-only; never calls a model.
- **Dashboard** (`dashboard/`): a local Flask app on 127.0.0.1 for sources, watchlist, tuning, takes, feedback, selection (why each story was picked, what was left out, what the filter kept without the model, rescued or dropped, with a one-click rescue that analyses a dropped item now: `./np rescue DAY ID`),
  runs, quality and control. It's never exposed to the internet.
  Its home screen (`home.py`, v0.2.48) leads with what needs Steven, today's edition (run, site, email, Slack, takes,
  corrections), tomorrow's deep dive and health (critic score against the field, release, failing sources); the
  other pages sit in five menus (Today, Readers, Editions, Sources, System). The old status page is /status.
  Engagement comes first (12-14): a strip at the top of Today and the **Readers** page (/readers, `readers.py`)
  show the last 7 days beside the 7 before (emails sent, subscribers joined, left and not yet confirmed, reader
  replies as their triage summary, star ratings, Slack reactions and replies, site views and plays, editions passing
  every check), from `weekly.py`'s numbers; the subscriber list, Slack and GoatCounter answers are kept in memory
  for 15 minutes, and the home strip never waits on them.
- **Services** (`service.py`): launchd agents for the daily run, the evening preflight, the dashboard, the run queue, The `xread` agent (12-21) runs the morning X list read.
  the advance deep dive, the overnight analysis, the nightly rehearsal and the morning check (`./np service status` lists them all).
- **Local ports** (`localport.py`): the shared localhost agreement: dashboard ports 8770-8779 (default 8775), one copy at a time via `~/.config/news-pipeline/server.json` and `/whoami`, the `~/.config/local-ports.tsv` registry, `./np dash --status`.
- **Craft** (`craft.py`): pace, paragraphs, long sentences, repeated phrases and filler, measured for our editions and the benchmark newsletters; the daily craft checks and the Quality page table.
- **Written** (`written.py`, 12-15): the written edition's deterministic last pass. Sentences over 35 words are split
  at a safe clause boundary before tighten's model pass; links are linted (empty link text, unlinked citations,
  the same link or link text twice in one bullet); and the 1,500-word cap (`analysis.max_words`) is held on the text
  that is saved: In brief, then Worth knowing (lowest ranked first, never one the top section cites), then Money and
  Open questions down to one each only when that reaches the cap. Must read and the top section are never trimmed;
  what was left out is logged and leaves the item order and story records. Before the cap, the Must read diet
  (`must_diet`, weekly critic 12-19, suggestion 8): a boilerplate Agenda line (a neutral-stance note naming no
  incentive, `editorial.boilerplate_agenda`; also left out at render) goes, and an item whose analysis (every field
  but What happened and Sources; the lead's case for and against aside) runs past `analysis.must_words` (130) loses
  optional fields, lowest priority first: another lens, Who they are, Our lean when it restates Our read, the deciding
  question, Our lean. What happened, a specific Agenda, the Evidence check, Our read, For early-stage, the case for
  and against, Steven's take and Sources always stay. Scorecard: long sentences line by line and link problems
  (`quality.py`).
- **Diversity** (`diversity.py`, 12-15, quality bundle item 1): selection's lead diversity and primary sources, after
  the selection and story fatigue. Over a rolling 7 days a company, or an outlet, that already led 2 days does not
  lead again unless its score beats the next Must read by 1.0 (it stays a Must read); a company already in 4 Must
  reads goes to Worth knowing; a lead citing an aggregator gives way to a Must read citing the original with a score
  within 0.3 (config.yaml `selection:`; Steven, 12-15). TechCrunch is a dual outlet: a report when the story is its
  own, an aggregator when it summarises its subject's announcement (the article links to the subject's primary
  page, or an opening sentence has the subject announcing or saying it in a post, release, statement or filing).
  Before the rule, a Must read whose lead cites an aggregator is cited by the original: a primary source among the
  story's own items, else a primary page the aggregator links to that fits the headline and is checked live (200,
  HTML, no paywall stub, about the story; through the network guard and the reader cache, capped), else a report
  among the story's items that is not paywalled. The aggregator stays as a "via" link. Every move is logged and kept in the day's stories record. Scorecard: lead
  diversity and leads citing an original over 7 days (`quality.py`); `./np diversity report | replay` reads an
  archive without changing it.
- **Tighten** (`tighten.py`): splits long sentences and varies over-used phrases after writing; every rewrite is checked by code to keep numbers, citations, quotations and names.
- **Holiday** (`holiday.py`): config-driven holiday greetings (`holidays:` in config.yaml, month-day keys). On a match the email and site page carry one greeting line, the podcast opens with synthesised bells (`sonic.py`) and the host's spoken line; plain text insertion, no model call.
- **Sonic** (`sonic.py`): the audio branding (sound logo, stings, close), synthesised locally; the style is chosen on the dashboard.
- **Intros** (`intros.py`): "Who they are" lines: an intro the first time a company is named, a short reminder when it returns after two weeks, built on earlier lines kept in data/state/companies.json.
- **Fact-check options** (`factopts.py`): the checks' findings at the bottom of the takes email as F1, F2 ... with A/B/C options and a recommendation, applied before publishing.
- **Special editions** (`special.py`): an occasional deep dive sent on its own the day news breaks: its own files (briefings/specials/), checks and review email to Steven, a page at <site>/DAY/special/ (in no feed), one email to subscribers after the page is live; also both podcast feeds, the front page, that day's briefing page, feed.xml, a Slack post and a card in the next morning's email. At most one a day and four in 30 days.
- **Headless last try** (`headless.py`): a page the plain fetch couldn't read (a bot check, a page that needs JavaScript) is opened once in the Mac's Chrome, headless, with a throwaway profile, only where robots.txt allows, public hosts only, capped per run.
- **Network outages** (`netcheck.py`): before the fetch the run resolves two known hosts (`network.check_hosts`). With no DNS the 05:00 run waits, re-checking every 10 min, until `network.wait_until` (07:30), then writes the edition from the archive (`limited` on the run record) and the owner gets a notification and an action-needed email; overnight runs and the 08:00 check skip the fetch instead. More than half the web sources failing with network errors mid-fetch is an outage: the run waits 10 min and retries the failed sources once. A failed DNS lookup is a `DNSError` in `netguard.py`, no longer a blocked URL. None of this reaches subscriber-facing text.
- **Source health** (`sourcehealth.py`): every known source (feeds, pages, X, Bluesky, email newsletters, Slack, and sites our deep dives keep citing but can't open; outage runs left out) with a status (failing, known but not ingested, quiet, ingesting), an error category and a priority, at the top of the dashboard's Sources page. A newsletter marked `backup: true` counts as ingesting while its web feed is; `every_days` gives a newsletter its own cadence for "quiet" (docs/NEWSLETTERS.md).
- **Source yield** (`yieldreport.py`, ingestion plan part 3): per source over the last 30 days, what it gave the published editions (fetched, kept by the filter, considered, stories in Must read / Worth knowing / In brief, Money and reading, leads, deep-dive citations, days used, fetch failures on non-outage runs) and a proposed monitor tier (core, watch, quiet, broken). Read-only; it proposes and Steven decides. `./np sources yield [DAYS]` (docs/plans/ingestion-part3-yield.md).
- **Source decisions** (`sourcedecisions.py`, Steven 12-15): a register of how often each source is read (`source_decisions.yaml`, live content edited in production; `source_decisions.example.yaml` shows the format; no file means every source daily). Each entry names a source as the fetchers and the yield report do (name + channel, optionally a fetch URL or an X / Bluesky handle) with a cadence (daily, weekly, monthly, occasional: about every 90 days, paused: not fetched until its review date), why, when, by whom. The fetch stage, the X and Bluesky fetchers and the Gmail reader leave out what is not due (listed under the fetch stage's `cadence`, never a failure in source health or the yield report); a weekly or monthly fetch reads back to its last fetch (data/state/source-cadence.json). A failed fetch of a weekly, monthly or occasional source counts as its check (12-21): it is tried again one period later, not every day, so an account that never answers is checked weekly rather than skipped for good (Steven, 12-21: "skip them on a daily basis but check in on these weekly"). Email and Bluesky list members can only be paused (their posts or issues are dropped as they arrive). The yield report shows each source's decision and proposes a change only when the data disagrees; `./np sources decide --propose` drafts entries from it (data/state/source-decisions-proposed.yaml), `--apply-proposed` merges them, `list` prints the register by cadence.
  Two more cadences and a flag (Steven, 12-15): `annual` for a yearly report, and `importance: high` (Ethan Mollick, the
  accounts Noah selected), never paused or slowed on volume and reviewed on importance, popularity, our ratings and the
  accuracy of what it supplied, looking back; `selected_by` is private and the register is never exported.
- **Reference reports** (`reference.py`, Steven 12-15): annual outlooks kept for a year in data/reference/<slug>/
  (meta.yaml with the report's own titles verbatim and a note on whose view it is; the text and original beside it).
  The editorial prompt gets a short background block after the house views: what each current report argues and
  whose view it is, never as evidence for a story and never as a source of figures (`editorial.reference: false`
  turns it off). A report past its `expires` date drops out; next year's edition replaces it. First: Battery
  Ventures, The State of AI 2026.
- **Reader analytics** (`site.py`, `weekly.py`; 12-14): production pages load GoatCounter (`analytics.goatcounter.code`;
  free, no cookies; never on previews), which counts page views and audio plays as events. Links from the email,
  the Slack post and the podcast carry `?utm_source=email|slack|podcast`, so visits are told apart by where they came
  from. Podcast apps download from the feed, not the site, so the feed's enclosures go through OP3 (op3.dev, free and
  open; `podcast.downloads: op3`, production only), which counts the download and redirects to the MP3; the listen
  check fetches the MP3 directly. The weekly report reads GoatCounter with a read-only token (`GOATCOUNTER_TOKEN`).
- **Campaigns** (`campaigns.py`): invite lists and their outcome (signed up, subscribed, abandoned, replies) for the dashboard's Campaigns page.
- **Secrets** (`vault.py`): macOS Keychain first, then `.env` (gitignored, mode 600).

Smaller pieces:

| Area | Modules |
|---|---|
| Sources | `sources.py` (resolve and verify feeds for tracked people), `suggest.py` (source suggestions), `xsource.py` (X accounts and the members of named X lists through RSS: public mirrors or a local RSS generator, never the paid API; `./np x probe`; a reply the generator serves from its cache counts as a failure, 12-21), `xbrowser.py` (12-21: Steven's X lists read once each morning in a logged-in reading Chrome within hard guardrails, off from 12-23, plus a manual capture bookmarklet and the pull importer; files in data/raw/x-pulls/, imported by the 05:00 fetch; docs/OPERATIONS.md "X"), `xrelay.py` (12-23 X-Relay: Steven's X lists, one list-RSS request each to a pool of public Nitter instances seeded daily from status.d420.de and tested by us; spread and fall-through; a paid backup, SocialData, only for a list every free instance failed, capped per day and month; pull files the fetch imports; docs/OPERATIONS.md "X"), `xdigest.py` (a weekly X digest by web search for accounts no mirror reaches), `linkedin.py` (the owner's own posts from LinkedIn's export), `record.py` (the owner's public record) |
| Owner touchpoints | `editor_note.py` (the owner's private editor's note, folded into the 15:30 deep-dive draft email), `notrelevant.py` (the owner's "not relevant, and why" marks on watchlist mentions and deep-dive suggestions: hides or dismisses them, and feeds the news gate, the suggestion prompt and the weekly critic email), `alerts.py` (an action-needed email when an edition can't go out, or a source channel goes dark: "X is not being read", "The morning X list read stopped"), `todos.py` (the shared to-do list), `report.py` (the short status report in `logs/last-report.md`) |
| Quality | `review.py` (the weekly review, from local files only), `critic.py` (the Saturday email: the weekly critic's scores against ten benchmark shows, charts, suggestions; owner only), `weekly.py` (the same email's numbers: emails sent, subscribers, reader replies, star ratings, Slack reactions, site visits, the quality scorecard, failing sources, dashboard links; sent alone when the critic has no result), `trends.py` (running line charts on the dashboard's Quality page: every show's rubric score by week, and our daily edition metrics) |
| Settings and time | `owner.py` (who runs this instance), `settings.py` (edit single config values without disturbing comments), `schedule.py` (when scheduled jobs actually run, including the 04:00 X list read, `x_browser`), `clock.py` (the zone they run in: `schedule.timezone`, Eastern wherever the Mac is; it also turns those times into the Mac's own clock for the wake schedule and the stay-awake window) |
| Public surfaces | `version.py` (the running version), `docs.py` (these pages on the site), `scrub.py` (scrubbing shared by the public code export and the docs; local addresses become plain words on public pages) |
| Run queue | `runner.py` (jobs from the chat, run on the Mac), `presence.py` (is a person here to approve) |
| Owner's voice | `takes.py` (the owner's takes: private email, Slack words, privacy hold, wait, audio) |
| Mail script | `clasp.py` (deploys the Apps Script mailer with Google's clasp CLI: status, setup, deploy behind the owner's approval) |
| Helpers | `textutil.py` (HTML to text, page metadata, URL ids, dates; tracking and credential parameters stripped from links) |

## Grounding and fact checking
Every claim a reader sees must trace back to text the pipeline holds: the archived item, the article the reader
fetched, or a page found by search. The checks run in layers: ground, judge, check every figure and quote, check
the first lines against the body, then the privacy gate. After shipping, editions change only through visible
corrections. Unverifiable sentences are cut and the edition still goes. Only privacy blocks. The full list, with
the reasons behind each layer, is in [Fact checking](FACT-CHECKING.md).

## Steven's takes
From v0.2 the owner can add his own view to the day's edition, verbatim and labelled "Steven's take"
(`takes.py`, docs/plans/my-takes.md). Once the edition is written, a private email lists numbered slots: 0 for the
day overall, T for Top of mind, and 1 to N for each Must-read story. The email carries the whole edition, with an
"Add your take" button after each section that opens a reply with the section's number filled in (mail clients
strip real text boxes), and a private "Type your takes on one page" link. The day's site page isn't published
until the cutoff, so that page is served by the mail script instead (v0.2.10): the pipeline uploads the held
edition with a box after each section and one Submit (`setreview`, key only), and the script shows it only with his
signed token (scope `t`, two days). The boxes post to the script, which stores the takes for the pipeline to read
(the `review` / `takes` / `takes_pull` actions in the Apps Script). After publishing, the site page shows the same
boxes with his token (`takes.js`). He replies from his phone ("1: ..."), or
posts in his team's Slack channel with the story's link (his own words only; nobody else's text is ever kept).
The edition waits until the cutoff (06:30) or a "done" reply (a take that arrives later, until noon, updates the site, not the email or the audio), then:

- each take is checked for private names, the owner's addresses, personal links, disclosure phrases and the
  confidential marker; one that fails is held back and listed to him, never published;
- the clean takes go into one store (`data/commentary/<day>.json`, the same store the dashboard writes), which
  the site, the email and the mail-out read;
- the host reads each take verbatim after its story ("Here's Steven's take"), and only the briefing audio is
  re-rendered; the briefing text and its fact checks don't change;
- raw replies, held takes and what was published are kept in the private archive.

Takes are opinion: they sit outside the sourced claims and the fact check, and no model rewrites them. A crash or
mailbox failure never blocks the edition; it ships without takes. Later retries see a run that is still waiting
and leave it alone.

## The weekly critic
Every Saturday the briefing is scored against the latest episode or issue of ten of the most popular tech and AI
shows, with a fixed ten-part rubric weighted for an investor daily: content selection, accuracy, depth,
timeliness, structure, opinion, distinctiveness, writing, tone and production. A private email gives the owner the
score and rank, charts by characteristic against the field, the trend week by week and ten ranked suggestions with
options; the owner picks what to build that week (`critic.py`). Method, rubric, limits and the latest results:
[The critic](CRITIC.md).

## Data and storage
- **Archive:** append-only files under `data/` (items, analyses, stories, runs). Nothing deletes or rewrites history.
- **Editions:** `briefings/<day>.md`, the audio and the deep dives. The site is rebuilt from these each publish.
- **Checks and measurements:** `data/audit/<day>-*.json` (pre-send, deep dive, fidelity, headline check, decisions),
  `data/quality/<day>.json` (the scorecard), `data/critic/` (the weekly critic), `data/positions/ledger.jsonl` (the
  house-view calls), `data/pronunciation/decisions.jsonl`, `data/state/morning.jsonl` (the 08:00 check's verdicts).
- **Owner marks:** `data/feedback/not-relevant.jsonl` (watchlist mentions and suggestions marked not relevant),
  `data/watchlist/gated.jsonl` (headlines the news gate dropped) and `data/watchlist/about.json` (each company's
  one-line description from its own site, cached 30 days).
- **Editorial inputs:** the perspective, source lists, newsletter rules, watchlist, source profiles and
  pronunciations. They're hand-edited or edited from the dashboard.
- **People:** subscribers live in a Google Sheet behind the mailer. Feedback is stored with a hashed sender id and a
  first name only.
- **State:** seen-message lists, release approvals, alerts. Everything private is committed to a private repository
  and backed up after each run.

## Privacy and security
- **Release gate** (`release.py`): every outbound action (site, email, Gmail label writes, backups, hub, public code)
  calls `require()`. It re-runs the tests, the secret scan and the invariants when code changes, and needs the
  owner's approval of security-sensitive files. Invariants include:
  - mailbox access only through a least-privilege guard;
  - no private author notes in any prompt;
  - outbound URLs from content checked against an allowlist (`netguard.py`);
  - every outbound function behind the gate.
- **Email attachments** (`mailassets.py`): kept in `data/assets`, which only the private backup carries. The code
  export never includes `data/` (`export.NEVER`), and the site scan refuses any published file whose hash is in the
  store (`publish.scan_site`); both are release-gate invariants. A chart of the day is hotlinked from its public URL, never
  copied, so that rule is unchanged; the scan also refuses a page that shows a linked image from a forwarded or
  shared email (`mailassets.private_urls`).
- **Mailbox** (`mailguard.py`): one IMAP wrapper. Each purpose may open only its own labels, read-only except for
  adding labels. Connections time out after 120 seconds (`email_sources.timeout_seconds`), so a
  dead read can't hang the run.
- **Scans:** the site, every email and every public export are scanned for private names, the owner's addresses,
  private links and trackers before they leave.
- **Owner details:** names, addresses, organization and bio live in `owner.yaml`, which is never public. Code
  defaults are neutral placeholders.
- **Staging** (`env.py`): a development checkout can't reach readers. The gate refuses every outbound action there,
  and the mailer only sends review copies to the owner, marked [STAGING].

## Repositories and public surfaces
![Repositories and privacy boundaries](img/repos-and-boundaries.svg)

| Repository | Contents | Written by |
|---|---|---|
| private working repo | code, archive, state, editorial inputs | the daily run and the owner; backed up after each run |
| [sgwoods/news-pipeline](https://github.com/sgwoods/news-pipeline) | this code, tagged releases, example configs | `./np push-code`: allowlisted export, PRIVATE blocks removed, placeholders, scan, tests, owner's approval |
| sgwoods/ai-briefing | the public site, RSS and podcast feed, release notes | `publish`, after the gate and the site scan |
| [sgwoods/public](https://github.com/sgwoods/public) | the project hub's status file and page for AI Briefing | `./np hub push`: two files only, and only for the released public code |

## Shipped editions don't break
Once a day's email has gone out, that day is shipped (`shipped.py`). Every production publish is checked against
what readers already have. Shipped pages and deep dives must still be there, a shipped edition's text changes
only through a visible correction, shipped audio inside the retention window keeps its URL (a remaster adds a
file and keeps the old one), and the feeds can't shrink. After the push, the newest shipped pages, both feeds and
the latest MP3 must answer, or the previous site is put back and the email waits. A failed publish never sends
the email.

## Releases
![Release flow](img/release-flow.svg)

Production runs a tagged release (`VERSION`, `CHANGELOG.md`). Changes are built on a development branch whose
checkout is in staging mode. They're verified with a full staging run compared against production, tagged as a
release candidate, reviewed, and promoted with a single approval. The next morning's run is the
canary, and a rollback returns to the previous, already-approved release.

From v0.2.33 a release goes out through the `ship` job in one of two lanes: the slot lane, once per weekday from
13:00 (`release.slot`), or the fix lane, for something broken, at any time. Since v0.2.58 there is no clock window
for releases: a ship waits only for what it could break — a run in progress, or today's edition between the morning
run and its send (from 04:30 until it is sent, at most until 11:00). Evenings and nights are fine. Every ship first soaks: today's edition is rebuilt with the dev code and compared
with production, and a compare that needs review stops the ship unless the owner accepts it. The soak also rewrites the day's deep
dive with the dev code (v0.2.44). A nightly rehearsal at 00:30 (`rehearse`) does the same rebuild and compare; a
ship of exactly that code the next day skips its soak (v0.2.53).

**Restore for launch** (v0.2.75; Steven, 12-20: the daily launch comes first): when protected files changed
outside a release, the morning run sets them aside in data/state/held-changes/, puts back the last release's
versions (`release.restore_released`) and runs on released code, with an alert to Steven, instead of holding the
edition at the gate (docs/security/RELEASE.md).

**The release window** (v0.2.72, for weekends and focus days): `./np release-window open "why"` queues a
`release-window` job that only the owner can approve (the Mac dialog or the phone page; never a chat yes, Claude or
a schedule). The approval writes `data/state/release-window.json`, signed with the Keychain key, so a file written by
hand is not a window. Until 20:00 that day, up to 3 slot ships go, on any day and before 13:00 too. A window ship
never starts 14:50-16:15 (around the 15:30 `claude -p` run; the morning rules still hold), and after each one the
runner queues a canary (`rehearse`: a no-send rebuild and compare); the next window ship waits until that passes.
Fix-lane ships don't count. `./np release-window status | close`. Rules: docs/security/RELEASE.md.

Protected files (code, tests, `config.yaml`, `house_views.md`, `newsletters.yaml` and the other security-sensitive
files) change in production only through a release (v0.2.46): a pre-commit hook on production's main branch refuses
other commits, and the run queue notices protected files that differ from the last approval (uncommitted edits
too) and queues an approval at once, so the prompt reaches the owner before the morning run. A failed release rolls
back with `git reset --keep`, so uncommitted production edits survive. A production file edited locally that the
release also changes is restored first when the two copies are identical; otherwise the release stops and names
the file (v0.2.60). Rules and approvals:
docs/security/RELEASE.md. Editorial content (sources, watchlist,
perspective, takes) isn't code and is edited in production at any time.

| Command | Where | What |
|---|---|---|
| `./np dev setup` | production | creates the development checkout (branch `dev`, staging) |
| `./np staging sync` | dev | brings in production's latest data and fixes |
| `./np staging run [DAY]` | dev | rebuilds an edition with the dev code; outbound off, review email to the owner only |
| `./np staging compare [DAY]` | dev | staging vs production for the same day; flags what needs review |
| `./np staging publish` | dev | the development preview at sgwoods.github.io/ai-briefing-staging/ (banner, noindex) |
| `./np release VERSION "reviewed: ..."` | production | merges dev with one approval, then tags it and updates the public code, backup and hub |
| `./np rollback "reviewed: ..."` | production | returns the code to the previous release |
| `./np runner status` | production | the run queue: what's queued, waiting for Approve, and done |
| `./np release-window open "why"` | production | up to 3 ships until 20:00, any day, once the owner approves (`status`, `close`) |

Modules: `env.py` (production or staging), `devenv.py` (the development checkout), `compare.py` (staging vs production, edition and deep dive), `releaser.py` (release and
rollback), `release.py` (the gate).

## Run queue
![Run queue](img/run-queue.svg)

From v0.1.12 the owner can run releases and fixes from the Claude chat instead of a terminal (`runner.py`,
docs/plans/run-queue.md). Claude writes a job file naming a recipe and its arguments. A launchd agent on the Mac
runs only allowlisted recipes, with validated arguments, as argument lists rather than shell text. A tick that
has not started a job after 20 minutes (say, hung on the network) exits, so it can't freeze the queue
(`runner.tick_max_minutes`). A second job queued in the same second gets its own id (`-2`, `-3`) rather than
replacing the first. The queue's time windows are read in `schedule.timezone`, like the schedule. There are three tiers:

| Tier | Recipes | Runs when |
|---|---|---|
| auto | `tests`, `rescue-item`, `sync`, `preview`, `compare`, `doctor`, `gate`, `verify`, `consistency`, `critic-email`, `takes-test`, `takes-check`, `takes-sync`, `drive-save`, `mailer-status`, `audio-check`, `audit`, `audit-deepdive`, `positions-score`, `x-probe`, `advance`, `remaster`, `deepdive-rebuild`, `rehearse`, `say-compare`, `ntfy-test`, `jev-report`, `slack-card` | at once |
| chat | `correct`, `morning-check`, `publish`, `restore`, `takes-done`, `takes-apply`, `send-held`, `source-add`, `mailer-setup`, `setup`, `email-remind`, `email-remove`, `service-install`, `wake-schedule`, the special-edition steps (`special-draft`, `special-revise`, `special-decide`, `special-release`, `special-slack`) and the Slack posts (`slack-post`, `slack-deepdive`, `slack-promo`, `slack-archive`) | the job quotes the owner's yes from the chat |
| mac | `ship`, `release`, `release-window`, `rollback`, `approve`, `install-hooks`, `phone-setup`, `ntfy-setup`, `slack-setup`, `jev-setup`, `push-code` (the public code push), `deploy-mailer` | for `ship` and `release` only (v0.2.37), the owner's yes quoted from the chat when the task starts, once tests and the soak pass; otherwise the owner clicks Approve in a dialog on the Mac, or on his phone (below) (also early, while the morning run is still going: the job then runs as soon as the edition is out); a ship's Approve also covers the public code export and the mail-script deploy |

The click grants presence in memory for that job's approved steps only (`presence.py`). Apart from the quoted
chat yes for `ship` and `release` (which rests on Claude quoting the owner faithfully, as the chat tier does), no
file or setting can stand in for it: an early click is kept as a signature over that job, made with a key in the Mac's Keychain (which
the VM and Claude can't read), used once and only that day. Jobs that change production wait out the morning run,
which ends when the day's edition has gone out. Unanswered approvals lapse at 23:30 (v0.2.58; was 20:00).

**Phone approvals** (v0.2.22): once the `phone-setup` job has stored an approval passphrase in the Keychain (typed
into a Mac dialog), each mac-tier job also emails the owner a one-time link to the mail script's approve page, good
for that job and that day. He types the passphrase there and taps Approve or Reject. The page sends only a proof
(HMAC of the answer and job id under PBKDF2 of the passphrase, salted with the link's nonce), and the runner checks
it against the Keychain on its next tick. Neither the mail script's records nor the email can stand in for it, so
Claude, which can read both, still can't approve. The Mac dialog still appears, for 90 seconds, so the runner keeps
ticking while it waits.

**Phone notifications** (`ntfy.py`, v0.2.24): the preferred phone path. The Mac publishes to a private ntfy topic
(a random name kept only in its Keychain; the phone's ntfy app subscribes once). An approval is a notification
with Approve and Reject buttons; a tap posts the job's one-time token to a second private topic the runner polls,
so no passphrase is typed. Nudges (the takes page is ready, the evening note is out, a run needs attention) open
the owner pages in one tap, with owner links minted the way the mail script mints them. Set up with the
`ntfy-setup` job (a Mac Approve), then `./np ntfy test`. The
runner refuses to work if production code differs from the release. Release invariant 10 checks the recipes and
the runner's code. Results go to `data/queue/done/` and `logs/runner-<id>.txt`. `./np runner status` lists the
queue.

## Keeping these docs current
- **On every release (it blocks):** the drift tests in the release gate check that this page names the running
  version, that every module it names exists, that every public module is described in a hand-written doc, and
  that every diagram is used. Generated sections (current facts, component reference) are rebuilt at each
  publish, and the site's docs are rebuilt with them.
- **At the decision:** the release approval dialog and the release output list the modules that changed while no
  doc describing them did ("docs to review"). The list is saved to `data/state/docs-impact.json`.
- **Afterwards (automatic):** a weekly docs refresh reads that list and the week's changes, updates the docs and
  diagrams on the development branch, and leaves them for the next release. Docs changes ship through releases
  like code.

## Operations
- **Schedule:** times are Eastern (`schedule.timezone`, v0.2.61) wherever the Mac is: launchd fires every half hour
  by the Mac's clock and the hour is checked in that zone. The night does most of the work (v0.2.53). Overnight analysis at 23:30, 01:30 and 03:30 fetches,
  filters, ranks and critiques items as they arrive (the 03:30 slot also checks the day's deep-dive draft), and the
  Mac is kept awake until 45 minutes after the takes cutoff; the 05:00 run reads the last hour and writes, with two
  retries. A run due while the Mac is offline waits up to 75 minutes for the network, then starts at once. A retry
  skips work already done. At 06:00 the morning check looks for news that would change the held edition. When takes are on, the
  edition is built early and held until the cutoff (06:30) or the owner's "done"; retries at 09:30, 10:30 and
  12:00 send a held edition if the Mac was offline at the cutoff. An evening preflight (21:00 and
  23:00) checks that tomorrow's release is approved and that `claude -p` answers (an expired login alerts the night before). The `wake-schedule` job wakes the Mac at 23:25 Eastern, written in the Mac's own clock.
- **Hearing what was published (v0.2.17):** after the email, the pipeline reads the public podcast feed, downloads
  the day's episode, transcribes it locally with Whisper and compares it with the script it was voiced from
  (`listen.py`). A section that wasn't heard (low coverage) sends one action-needed email. Names in the script
  that the transcript doesn't contain are listed on the Quality page as candidates to audition and add to the
  pronunciations. Once a week the pronunciation review (`pronreview.py`, a section of the Saturday critic email;
  `./np pronounce review [DAYS]`) merges those misheard names with the speech lint tokens, prefix compounds the
  voice's G2P reads with a reduced prefix ("pretraining", fixed by "pre-training") and words it has no entry for,
  and proposes pronunciations.yaml entries. The daily build hyphenates prefix compounds before voicing and
  researches the remaining names and proposed two-word splits after the send (`pronauto.py`; docs/OPERATIONS.md "Pronunciations").
  Before the names check, respellings are turned back into their real spelling, so a respelled acronym is checked as
  itself (`listen.unrespell`; 12-19 "API" was said "I P I" and the check missed it). Before voicing, acronym entries
  spelled letter by letter are checked with misaki and its espeak fallback (`pronreview.lint_table`): one not said as
  its letters is voiced as letters that day (in memory; the file is not rewritten), recorded in
  `data/pronunciation/lint.json` and listed with its fix in the Saturday critic email. `./np pronounce check [DAYS]`
  prints the lint and the week's misheard names. The
  transcript is kept
  in `data/transcripts/` and published with the next publish: a WebVTT file next to the episode, a
  `podcast:transcript` tag in the feed and a link on the day's page. `./np audio-check [DAY]` (run queue: `audio-check`).
- **Copies in Drive (v0.2.11):** the edition and the deep dive are also written as Google Docs to the mailer
  account's `Briefings` folder in Drive, shared with the owner, so he (and Claude, through Drive) can read them
  anywhere and give feedback. At the pre-release takes email: `<day> · AI Briefing (draft, held for your takes) ·
  <lead>` and `<day> · Deep dive · <title>`, linked from that email. Once published, the draft is renamed
  `<day> · AI Briefing · <lead>` and rewritten with the owner's takes, and the deep dive doc is rewritten. The mail
  script writes them (`savedoc`, key only, `drivedocs.py`); a rerun rewrites the same doc and nothing is deleted.
  `./np drive save [DAY] [draft]` (run queue: `drive-save`) writes them by hand. A Drive failure never holds the
  edition.
- **When something needs the owner:** an action-needed email states the issue and the fix. Approving re-sends
  what was held back.
- **Outside view:** a cloud watchdog checks the public site after the send window, and the project hub compares
  the exported release with the public code.
- **Commands:** `./np help`. Every command saves its full output under `logs/`.

## Component reference
_Generated from each module's own description at build time._

| Module | Purpose |
|---|---|
| `alerts.py` | Action-needed email to Steven when the daily edition can't go out (Steven, 2026-10-19 |
| `archive.py` | Append-only archive on plain files. |
| `audience.py` | Who gets the AI Briefing, and how (Steven, 2026-10-31) |
| `audio.py` | Phase 2 |
| `audit.py` | The daily accuracy audit (critic 2026-10-24, #10D; Steven 2026-10-27). |
| `bluesky.py` | Bluesky lists and Steven's own posts as sources, via the public AT Protocol API (no key, no login). |
| `brand.py` | The AI Briefing brand (Steven, 2026-10-31) |
| `campaigns.py` | Campaigns (Steven, 2026-11-04) |
| `card.py` | The daily card |
| `chart.py` | One chart a day (quality review, 2026-10-31 |
| `chartday.py` | Chart of the day |
| `claimcheck.py` | The write-time claim check (experiments 2026-12-17 |
| `clasp.py` | Deploy the mail script (scripts/apps-script/Code.gs) with Google's clasp CLI instead of copy and paste. |
| `claudeauth.py` | When Claude Code's sign-in ends, watched ahead of time (Steven, 12-22 |
| `clock.py` | The pipeline's clock |
| `compare.py` | Staging against production for the same day |
| `compute.py` | How much compute the pipeline uses, per day and per ISO week, for the project page's chart. |
| `confirmcheck.py` | ./np email confirm-check |
| `consistency.py` | Short texts readers see first must agree with the checked text and the sources (2026-10-23). |
| `craft.py` | Craft metrics (Steven, 2026-11-03) |
| `critic.py` | The weekly critic |
| `deepdive.py` | Topical deep dive |
| `deveffort.py` | Development effort |
| `devenv.py` | The development checkout |
| `dive.py` | Deep dive on one story |
| `diversity.py` | Selection |
| `docs.py` | Public documentation on the site |
| `drivedocs.py` | The day's edition and deep dive as Google Docs in Drive (Steven, 2026-10-26). |
| `editor_note.py` | Steven's private editor's note |
| `editorial.py` | Briefing v2 |
| `env.py` | Production or staging. |
| `episodes.py` | Which days are published |
| `factcheck.py` | Claim-to-source trace for the written edition (fact review 2026-10-18, P1-1). |
| `factopts.py` | Fact checks inside the takes email (Steven, 2026-11-04) |
| `factsearch.py` | Look for a figure before the fact check cuts it (Steven, 2026-10-18 |
| `feedback.py` | Reader feedback |
| `feedpage.py` | A readable page for the podcast feeds (12-21). |
| `fetch.py` | Fetch new items from every verified source. |
| `fetchbudget.py` | Wall clocks for the fetch stage (quality push item 2; the 12-08 hang). |
| `fidelity.py` | The fidelity gate (quality push 12-15, item 4) |
| `guests.py` | Guest sweep |
| `guestspeakers.py` | Who said it |
| `headcheck.py` | Headline and summary match the verdict (quality push 12-15, item 5; weekly critic of 12-12, suggestion 3). |
| `headless.py` | A local headless browser as the last try for a page the plain fetch couldn't read (Steven, 2026-11-04). |
| `health.py` | The system status board (Steven, 2026-11-11 |
| `holiday.py` | Holiday greetings (Steven, 2026-12-24 |
| `home.py` | The dashboard's home screen (Steven, 2026-11-01 |
| `houseviews.py` | Read-only parser for house_views.md, and the positions ledger (Steven, 2026-10-27). |
| `hub.py` | AI Briefing on Steven's public project hub (sgwoods.github.io/public) |
| `hubquality.py` | The quality story on the project's hub page (Steven, 12-15 |
| `intros.py` | Who they are (Steven, 2026-11-04) |
| `jev.py` | Jev (TypeSafe's System One model) as a shadow filter (Steven, 2026-10-29/30). |
| `ledger.py` | The cross-day ledger (quality push 12-15, item 6; weekly critic of 12-12, suggestion 5). |
| `linkedimages.py` | Linked images of the newsletter emails |
| `linkedin.py` | Steven's own LinkedIn posts, from LinkedIn's data export (and from Slack, when he shares one there). |
| `linkhygiene.py` | Reader-visible source links that are junk never reach readers (weekly critic 12-19, suggestion 3). |
| `links.py` | Make every citation point at the real article (runs in the write stage; never fails the briefing). |
| `listen.py` | Listen to what was published (Steven, 2026-10-27) |
| `llm.py` | LLM backends behind one tiny interface |
| `localport.py` | Shared localhost agreement (Steven, 2026-11-02) |
| `mailassets.py` | Attachments and inline images of the newsletter emails |
| `mailer.py` | Daily email to subscribers, sent through Steven's Google Apps Script (scripts/apps-script/Code.gs). |
| `mailguard.py` | The only way the pipeline talks to Gmail |
| `mailsource.py` | Newsletters as a source |
| `minicritic.py` | The daily mini-critic |
| `modelguest.py` | Modelled guests |
| `morning.py` | The 08:00 check while the edition is held for Steven's takes (selection review 2026-11-13, R4). |
| `netcheck.py` | Network outages (12-01 → 12-08 |
| `netguard.py` | Requests to URLs that came from content (links in posts, newsletters, model output) may only reach the public internet |
| `notrelevant.py` | "Not relevant" marks (Steven, 12-14) |
| `ntfy.py` | Notifications on Steven's phone through ntfy (Steven, 2026-10-28 |
| `numbers.py` | Number check for one edition |
| `numround.py` | Repeated figures in the spoken script, said shorter after the first time (weekly critic 12-19, 6B). |
| `opportunity.py` | Must reads naming an opening (quality push 12-15, item 3) |
| `owner.py` | Who runs this instance |
| `pages.py` | Sources without RSS |
| `peoplesources.py` | People without a working source, and where else they might write (Steven, 12-21 |
| `perspective.py` | Read-only parser for perspective.md. |
| `presence.py` | Is a person here to approve? A terminal, or the run queue's approval dialog clicked on this Mac. |
| `profiles.py` | Source profiles (source_profiles.yaml) |
| `pronauto.py` | Pronunciations fixed automatically (Steven, 2026-12-12 to 12-14 |
| `pronreview.py` | Weekly pronunciation review |
| `publish.py` | Push the static site (site/) to a separate public GitHub repo served by GitHub Pages. |
| `quality.py` | Daily quality scorecard |
| `questions.py` | Open questions from the briefings (editorial.open_questions), with a status you keep on the Questions page. |
| `reader.py` | Read the article behind a thin item before its evidence check. |
| `record.py` | Public record |
| `reference.py` | Reference reports kept for a year |
| `release.py` | Release gate |
| `releaser.py` | Promote a release from dev to production, or roll production back (docs/plans/release-process.md). |
| `report.py` | Compact, paste-friendly status report → logs/last-report.md. |
| `review.py` | Weekly quality review, run on the Mac from local files only (no web, no tools, no mailbox). |
| `room.py` | The situation room (Steven, 12-20) |
| `runlog.py` | Records every run |
| `runner.py` | Run queue |
| `schedule.py` | When the scheduled jobs actually run |
| `schedule_page.py` | The day's schedule as a table (Steven, 2026-10-29) |
| `scriptcraft.py` | Spoken-script craft, by code (quality push 2026-12-15, items 7 and 8; critic 2026-12-12 #7, #8). |
| `scrub.py` | Scrubbing shared by the public code export and the public docs |
| `selection.py` | Claude chooses the day's stories (selection review, 2026-11-13). |
| `semantic.py` | Passages found by meaning for the fact check (weekly review 12-20, candidate 2; Steven |
| `service.py` | Background services on macOS (launchd user agents) + health of what the pipeline depends on. |
| `settings.py` | Change single values in config.yaml without disturbing comments or layout. |
| `shipped.py` | Shipped editions don't break (v0.1.7). |
| `site.py` | Static, phone-friendly public site |
| `slackpost.py` | The morning post in the team channel (Steven, 2026-10-28) |
| `slacksource.py` | Links Steven shares in an internal Slack channel, as a source (read-only, Slack Web API, free). |
| `sonic.py` | Audio branding (Steven, 2026-11-03) |
| `sourcedecisions.py` | Source decisions (Steven, 12-15) |
| `sourcehealth.py` | Source health (Steven, 2026-11-05) |
| `sources.py` | Resolve and verify RSS/Atom feeds for every tracked person. |
| `special.py` | Special editions (Steven, 2026-11-04) |
| `speech.py` | The speech layer |
| `stages.py` | LLM stages |
| `statuspage.py` | <site>/status/ |
| `suggest.py` | Source suggestions |
| `takes.py` | Steven's takes |
| `textutil.py` | HTML → text, page metadata, URL ids, and date parsing. |
| `tighten.py` | Tighten the written edition (Steven, 2026-11-03 |
| `todos.py` | A shared to-do list for Steven and Claude |
| `trends.py` | Running trend charts (Steven, 2026-10-31) |
| `tuning.py` | Tuning profiles |
| `vault.py` | Secrets |
| `verdicts.py` | The Evidence check's verdict word follows the evidence type, in code (weekly review 12-25, problem 2). |
| `version.py` | The running version |
| `watchgate.py` | The watchlist news gate (Steven, 12-14) |
| `watchlist.py` | Company watchlist |
| `weekly.py` | The weekly numbers for the Saturday email (Steven, 12-14 |
| `weeklyreview.py` | The weekly project review (Steven, 12-20 |
| `written.py` | The written edition's last deterministic pass (quality push 12-15, items 11 and 12) |
| `xbrowser.py` | Reading Steven's X lists in a real, logged-in Chrome (Steven, 12-21 |
| `xdigest.py` | Weekly X digest by Claude web search, for the accounts in x.yaml no mirror can reach. |
| `xrelay.py` | X-Relay |
| `xsource.py` | X / Twitter accounts via Nitter-style mirrors (public RSS), never via X's paid API. |
| `yieldreport.py` | Source yield report (ingestion plan part 3, Steven 12-15) |

## Running your own instance
See the README: copy `owner.example.yaml` and `source_profiles.example.yaml`, write your own `config.yaml`,
`sources.yaml` and `perspective.md`, then run `./np tests` and `./np run`.
