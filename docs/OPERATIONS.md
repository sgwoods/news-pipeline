# Operations: services, restarts, backup, moving to the iMac

## What runs where
| Piece | How it runs | Managed by |
|---|---|---|
| Daily run (fetch → briefing → fact check → deep dive → audio → publish → email) | launchd agent `com.sgwoods.news-pipeline`, at `schedule.times` (05:00, retries 06:30, 07:30; with takes on, also 09:30, 10:30 and 12:00 to send a held edition, `schedule.after_takes`) | `./np service … daily` |
| Evening preflight (is the release approval current? notifies if not; the reminder comes again at 23:00; first, a 15:30 deep-dive draft that failed on the network, usage limit or a timeout is redrafted once, docs/DEEP-DIVES.md) | launchd agent `com.sgwoods.news-pipeline.preflight`, at `schedule.preflight` (21:00, 23:00) | `./np service … preflight` |
| Overnight analysis (fetch and judge new items, no edition; the last slot also checks the deep-dive draft) | launchd agent `com.sgwoods.news-pipeline.overnight`, at `schedule.overnight` (23:30, 01:30, 03:30); keeps the Mac awake until 05:45 (on AC power only: on battery macOS still sleeps in short wakes, so an alert asks for the charger). Stops itself at `schedule.overnight_deadline` (04:30; 12-24); what it did not reach waits for the 05:00 run. The 05:00 run and the morning check stop any older run still going and alert (`late`) | `./np service … overnight` |
| Nightly rehearsal (dev code rebuilds the latest edition and is compared; a pass lets the next ship of that code skip its soak) | launchd agent `com.sgwoods.news-pipeline.rehearsal` queues a `rehearse` job at `schedule.rehearsal` (00:30) | `./np service … rehearsal` |
| Morning check (08:00: first the missing-edition watchdog — no edition, or a stuck or dead run, means an alert and a rebuild from the archived items; then, while the edition is held for takes: light fetch, Claude decides, rebuild with the cutoff extended 20 min if news broke) | launchd agent `com.sgwoods.news-pipeline.morning`, at `schedule.morning` (its own agent: the daily agent is still holding the edition at 08:00); `morning:` in config.yaml (`enabled: false` turns it off) | `./np service install morning` once (Queue page: service-install, kind morning); `./np morning`; log `data/state/morning.jsonl` |
| Dashboard (http://127.0.0.1:8775, ports 8770–8779; README "Local ports") | launchd agent `com.sgwoods.news-pipeline.dashboard`, always on, restarts on crash | `./np service … dashboard` |
| Advance deep dive (tomorrow's draft into Drive, and one email: the draft with the editor's note after it; the note goes alone when no draft email goes out) | launchd agent `com.sgwoods.news-pipeline.advance`, at `schedule.advance` (15:30); `email.editor_note`: `draft` (default), `true` = the old separate note after the morning email, `false` = none | `./np service … advance`; `./np note preview` (HTML in logs/note-preview.html), `./np note send`; log line "Draft email sent to the owner" in logs/cmd-advance-*.txt |
| Run queue (jobs Claude queues; approvals) + Drive takes sync every 20 min | launchd agent `com.sgwoods.news-pipeline.runner`, every minute | `./np runner status` |
| Phone notifications and one-tap approvals | ntfy.sh, private topics in the Keychain (`NP_NTFY_TOPIC`, `NP_NTFY_REPLY`) | `./np ntfy test`; `ntfy-setup` job |
| Morning post in the newsletter channel | Slack bot "AI Briefing", token in the Keychain (`SLACK_BOT_TOKEN`) | `./np slack-post …`; `slack-setup` job |
| Jev shadow filter | TypeSafe API, key in the Keychain (`TYPESAFE_API_KEY`), 400k tokens/day cap | `./np jev report`; `jev-setup` job |
| Local model | Ollama, `brew services start ollama` | `./np service restart ollama` |
| Critical pass, clustering, editorial | Claude Code (`claude -p`) on your subscription | — |
| Public site + podcast feed (+ hub status files under /hub/, docs/HUB.md) | GitHub Pages, repo `publish.repo` (public, single commit) | `./np publish` |
| Site and podcast counts | GoatCounter (`analytics.goatcounter.code`; read-only token `GOATCOUNTER_TOKEN` in the Keychain for the weekly report) and OP3 for feed downloads (`podcast.downloads: op3`); both free, production only | dashboard Readers page; Saturday weekly report |
| Weekly report (Saturday) | with the critic's email; if the critic saves no result, the daily run sends the numbers alone after the edition's email (`weekly_report:`) | `./np critic preview` |
| Subscriber email + your editor's note (15:30 draft email) | Apps Script "AI Briefing mailer" in briefing@example.com (docs/security/MIGRATION-stevenwoods-ai.md) | `./np email …`, `./np note …` |
| Private backup of this repo (code + full archive) | GitHub, repo `archive.remote_repo` (private) | `./np backup` |

How readers are doing is on the dashboard's **Readers** page (http://127.0.0.1:8775/readers, first in the menus,
and as a strip at the top of Today): the week beside the week before, reader replies, sign-ups waiting to confirm,
Slack and site engagement and the quality scorecard. Live counts are kept 15 minutes; "read again" refreshes them.

Everything is also on the dashboard's **Control** page (http://127.0.0.1:8775/control). Jobs for the run queue (ship, release, publish, send-held, approve, correct, remaster, rescue-item, morning-check…) are queued from the **Queue** page (http://127.0.0.1:8775/queue): fill the arguments, type yes. Nothing needs to be pasted into Terminal.

Travelling: set `schedule.timezone: America/Toronto` in config.yaml and the schedule, the takes cutoff and the morning check follow Toronto whatever the Mac's clock says (`pipeline/clock.py`); Home shows a Clock tile while the two differ. Overnight and rehearsal slots that cross midnight in one zone but not the other keep the Mac's date.

## Commands
```
./np service install            # write + load every launchd agent for THIS checkout (or name one: morning, advance, ...)
./np service status             # services, Ollama, Claude Code
./np service restart dashboard  # after code changes to the dashboard
./np service run daily          # run the scheduled job now, same environment as the scheduled run
./np service pause daily        # stop the schedule (keeps the plist); resume daily to restart
./np service restart ollama
./np service remove             # unload + delete every agent (or name one)
```
Tuning and exploring (same as the dashboard Tuning / Threads / Questions pages):
```
./np preview 2026-10-07 calm-10min   # rebuild that day with a profile into briefings/experiments/ (~3-6 min)
./np dive 2026-10-07 2               # deep dive on story 2 of that briefing -> briefings/dives/
```
Selection (dashboard → Editions → Selection shows the same): why each story was picked, what was left out, what the filter kept without the model, rescued or dropped.
```
./np rescue 2026-11-13 <item id>     # analyse a filter-dropped item now; it joins today's edition on a rebuild before the cutoff, else tomorrow's context
./np morning                         # the 08:00 check by hand (only acts while the edition is held)
```
Profiles are `profiles/<name>.yaml`; the daily run uses `tuning.profile` in config.yaml ("Make it the daily profile" on the Tuning page).

Sources (same as the dashboard Sources page):
```
./np suggest [N]                  # refresh the queue with N new suggestions (default 10, ~2-6 min, Claude + web search)
./np sources                      # list pending / accepted / watch / denied
./np sources find "Name" [note]   # search one person's feeds and queue the result
./np sources accept ID | deny ID [why] | reconsider ID | recheck ID
./np sources remove URL [why] | restore URL
```
Quality and checks:
```
./np quality [DAY|all]            scorecard (targets, ratings); ./np quality pull fetches star ratings
./np review weekly                weekly review against the house rules and benchmarks (The AI Daily Brief, The Batch)
./np factcheck [DAY]              fact-check dry run (docs/FACT-CHECKING.md)
./np verify                       re-verify every source; failures are listed, never silently dropped
./np sources yield [DAYS]         per source over DAYS (30): what reached the published editions, fetch failures
                                  outside outages, and a proposed tier (core / watch / quiet / broken); read-only,
                                  --md FILE writes Markdown. Steven decides any change to the source files.
./np critic preview [DATE]        the Saturday email: critic scores and the week's numbers (docs/QUALITY.md)
```
Email timing: after publishing, the run waits until GitHub Pages serves today's page (and deep dive) before emailing,
checking every 10 seconds for up to `publish.wait_live_seconds` (300). When that runs out the Pages build is looked up
through `gh` (2026-11-09): a build that errored gets one rebuild request and the wait starts over; a build still
running gets one more round. If the page is still not live the email is **held** and Steven is alerted; the next
retry (06:30, 07:30) publishes again. Before 11-09 the email went anyway, and on 11-09 it carried links to a page
whose Pages build had failed; the site served the previous day for nine hours.

Publish retries: in the daily run a publish that fails on the network is retried every `publish.retry_every_minutes`
(10) for up to `publish.retry_minutes` (120). A standalone `./np publish` (a correction, takes, a queue job) retries
the same way for up to `publish.standalone_retry_minutes` (30); on 12-10 one HTTP 408 had made it give up.

Fetch clocks (12-08: the 05:00 run hung 13 hours on a Gmail read): every network read has a timeout
(`fetch.timeout_seconds`, 20), each web source a wall clock with bodies included (`fetch.source_seconds`, 180) and
the whole stage a budget (`fetch.budget_minutes`, 20). Sources not started when the budget is spent are skipped and
listed on the run record (`budget.skipped`, not counted as failing), and the run goes on. Gmail's socket is cut at
the deadline (a lost connection keeps what was read), and Gmail, Bluesky, Slack and X are abandoned if still busy
30 s past the budget, so none of them can fail the run.

Network outages (`network:` in config.yaml, `pipeline/netcheck.py`): with no DNS the 05:00 run re-checks every 10 min
until `network.wait_until` (07:30), then builds the edition from the archive and tells only the owner; overnight
runs and the 08:00 check skip the fetch. More than half the web sources failing with network errors mid-fetch is an
outage: the run waits 10 min and retries the failed ones once. Outage runs are left out of source health.

When something needs you: an "Action needed: AI Briefing …" email (to email.test_to) says what happened and which
commands to run: a pending approval (evening check or morning), a failed release-gate check, a run with no briefing,
a failed publish or email. One email per issue per day; the Mac notification still shows too.

A run that hangs or dies before writing the edition is caught at 08:00 by the morning check's own watchdog
(`pipeline/morning.py`; `morning.watchdog`, `morning.stuck_minutes`): an "Action needed: today's edition was not built
by 08:00" email, the stuck run stopped and closed in data/runs.jsonl, and the edition rebuilt from the archive with no
fetch (the daily flow from the archived items: takes, publish, email); its verdict goes to data/state/morning.jsonl.
Only a run.py process is stopped; one that can't be stopped is only reported. The fetch itself can no longer hang for
long (fetch clocks above). The Mac being off or asleep all
morning is caught from outside: the "AI Briefing watchdog" (a Claude scheduled task in the cloud, daily 08:24
Toronto) checks the public site for today's edition (hub/data/projects/ai-briefing.json and today's page) and, if it
is missing, emails you@example.com with what to do. It only reads the public site; it changes nothing.

Logs: `logs/launchd.*.log` (daily), `logs/dashboard.*.log`, `logs/run-*.log`, `logs/last-report.md`.

## One-time setup on a Mac
The numbered, top-to-bottom version (including the dev worktree and secrets) is **docs/SETUP.md**; keep both in step.
```
brew install python@3.12 ffmpeg espeak-ng ollama gh
brew services start ollama && ollama pull qwen3:30b
git clone https://github.com/sgwoods/news-pipeline.git ~/Developer/news-pipeline   # NOT under ~/Documents (see below)
cd ~/Developer/news-pipeline && ./np setup --rebuild && ./np doctor
claude --version                 # Claude Code installed + logged in; ANTHROPIC_API_KEY unset
gh auth login
./np service install
```
**Keep the project outside ~/Documents, ~/Desktop, ~/Downloads and iCloud Drive.** macOS privacy protection (TCC)
blocks launchd background jobs from those folders ("Operation not permitted", exit 126) unless you give /bin/bash
Full Disk Access, which would apply to every bash script. Use `~/Developer/news-pipeline` (~/Developer is the standard macOS home for projects; Finder gives it its own icon). The iCloud copy of the MP3
is optional for the same reason; the podcast feed doesn't need it.

## Claude usage (Steven, 2026-12-20)

The pipeline's `claude -p` runs and the Claude Code sessions that build it share one subscription, so a session that
burns the weekly allowance can stall the 05:00 edition. The 12-15 `/usage` snapshot
(docs/research/claude-code-usage-2026-12-15-1753.md: session 31%, week 23%, about $164 of Opus in one 4-day session)
put 88% of usage on sessions active over many hours and 49% on general-purpose subagents. The rules (CLAUDE.md,
"Session hygiene"): a fresh terminal session each day with STATE.md as the hand-off, one session per major task,
routine subagents on Sonnet, at most 3 parallel threads. Each Sunday Steven pastes a `/usage` snapshot as
docs/research/claude-code-usage-DAY-HHMM.md; the weekly project review (`./np scout`, pipeline/weeklyreview.py)
reads the latest two and reports the trend and the risk to the pipeline's runs before the reset.

## X (Steven, 2026-12-21)
X accounts are read through a local reader (xsukax X RSS Generator, launchd `com.sgwoods.xrss`, 127.0.0.1:8787,
code and cache in ~/Developer/xrss) that scrapes the logged-out x.com profile page. Since 2026-12-18 06:01 x.com
serves no posts to logged-out readers, so the reader answers from its cache with "Source refresh failed; serving
cached items." From v0.2.79 that counts as a failure (`xsource.STALE`): the account is failing in source health, and
when the first account is stale the whole X fetch fails and Steven gets one "X is not being read" alert a day.
Check: `curl "http://127.0.0.1:8787/?x=simonw&l=3"`. A failed account means the reader failed; it says nothing about
whether the person posts (the four `skip:` accounts had never been read once). A way to read X with Steven's own
session without risking his account: docs/research/x-reading-2026-12-21.md; X is never paid for.

**X-Relay (v0.2.87, 12-23; Steven: "2. yes on list feeds first. 3. backup current yes"; brief
docs/plans/x-relay-brief.md).** Steven's lists are the source of truth. Every fetch reads each of his lists (all of
data/state/x-lists.json, or `x_relay.lists`) as one list-RSS request to a public Nitter instance
(`{instance}/i/lists/<id>/rss`): no account, no cookies, free. Each list is read at most every 3 hours, the first
read keeps 36 hours of posts and later reads only what is newer, 600 posts a day at most (times on the Sources page are local). The pool is x.yaml
`instances` (Steven's) plus the instances status.d420.de shows healthy with RSS that answer our own test request
(data/state/x-instances.json, once a day). Lists are spread over the pool and a failing instance falls through to the
next. Reads land in data/raw/x-pulls/DAY-list-relay-HHMM.json and are imported like a capture; the members of a list
read this way are not read again one account at a time. Health: data/state/x-relay.json, the X-Relay block on the
Sources page. Every list failing sends one "X-Relay could not read any X list" alert a day. `./np x relay [--force]`
reads now. 12-23 trial: 6 lists, 365 posts in 36 hours, over 4 instances. Paid backup (Steven, 12-23: "1 yes"):
SocialData (api.socialdata.tools, $0.0002 a post, failed requests free; key SOCIALDATA_API_KEY in the Keychain, $10
balance 12-23). A list goes to it only after every free instance failed for that list, at most once per 12 hours, up to 3
pages of 20; caps in config.yaml `x_relay.socialdata` (300 posts a day, $1.50 a month). The Sources page shows today's
paid posts and the month's cost; the run log says "paid backup" when it was used. The balance is checked once a day
(free call; again after a backup read) into data/state/socialdata.json and shown on the Sources page with its history.
At a week or less left at the last 30 days' rate, the "socialdata-low" alert goes out, every 3 days while it lasts
(Steven, 12-23: "send an alert if we get down to a week left based on historical"). Top up at socialdata.tools.

Before X-Relay (Steven, 12-21: "B, and A plus C"):
- **B, the morning list read (off from 12-23, `x_browser.enabled: false`; how to turn it back on safely:
  docs/plans/x-browser-fix.md)** (`pipeline/xbrowser.py`, service `xread`, `x_browser` in config.yaml): at the 04:00
  tick, after a random wait of up to 20 minutes, a dedicated Chrome profile that Steven logged in to (`./np x login`)
  opens each of his lists in one tab, scrolls with 3-8 s pauses and 45-120 s between lists, and saves the posts on
  screen to data/raw/x-pulls/DAY-list.json. At most 6 page loads and 400 posts a day, stop at 04:45, once a day,
  never a click, a like or a typed key. It stops at once (and alerts, "The morning X list read stopped") if the page
  leaves the list (logged out, an account check), X shows a warning, or two lists come back empty; two stops in 7
  days turn it off for a week (data/state/x-browser.json). `./np x browser-read --test` reads one list now.
  It reads both X page layouts (the new one from 12-22 has no post times on the page: a post is dated from its id),
  and Steven's lists come from data/state/x-lists.json in that order (AI-Briefing-Discover and AI-Briefing-Build first).
- **A, the manual capture:** `./np x bookmarklet` prints a bookmarklet; on an open list page (scroll first) it saves
  the posts on screen to ~/Downloads/x-pull-DAY-list.json. The next run (or `./np x pulls`) moves and imports it.
- **C, the same people elsewhere:** Bluesky, Substack and blogs, and the weekly people sweep (`./np sources people`).
The 05:00 fetch imports today's pull files once (fetch stage `x_lists`); the "X is not being read" alert only goes
out when the reader is stale and no list pull came in.

## Moving from the MacBook to the iMac (planned once the pipeline is stable)
1. MacBook: `./np backup` (push everything), then `./np service remove`.
2. iMac: the one-time setup above (clone from the private backup repo).
3. iMac: secrets are in the MacBook's Keychain, not in git: `./np secrets set NAME` for each one `./np secrets status`
   lists (GMAIL_APP_PASSWORD for the briefing account, EMAIL_SCRIPT_KEY, GOATCOUNTER_TOKEN); the others come from their
   setup jobs (slack-setup, jev-setup, ntfy-setup, phone-setup; docs/SETUP.md step 8). Good moment to rotate the
   email key: `./np email key new`, then paste it as the SECRET script property.
4. iMac: `./np release-check` then approve, `./np service install`, then `./np service run daily` to test.
Only one machine should have the services installed, or both will publish and email.

## Pronunciations (Steven, 2026-10-29)
Quality page → "Names the voice may have garbled": what the transcript heard in place of each name over the last week, an *audition* button and an *add* box that writes the entry (it takes effect at the next render and is committed with the next run). Acronyms that start with A are spelled "Ay-…" automatically.

`pronunciations.yaml` is the table of how the voice says names, acronyms and abbreviations (NYT is "New York
Times", Qwen is "Kwen", METR is "meter"). It is live content (since 2026-12-12): edited in production from the
dashboard or by the operator, never through a release, and committed with the run's archive commit. A wrong entry
changes only how a word is spoken; the lint and the listen check catch it. Keeping it current:

- Every audio render lints the spoken text for tokens the table doesn't cover (mixed letters and digits, long
  all-caps runs, camelCase names) and logs them as "pronunciation: check these". `./np pronounce lint` lists the
  ones seen in the last 14 days with counts.
- New ones are researched (how the person or company says it, the org's own site, interviews) and added with a
  comment giving the source and date; an uncertain one is marked `# uncertain` and tuned by ear with
  `./np say "..."`.
- Outlets and organisations are said by name where people say the name, as letters where people say the letters.

**Automatic (pipeline/pronauto.py, Steven 12-14: fix what can be verified, ask only what has no source).**
- *Before voicing* (the daily edition in `run.make_audio`, the deep dive in `deepdive._render`), the spoken text is
  checked with the voice's own dictionary (misaki). Prefix compounds written solid that misaki reads with a reduced
  prefix (a known misaki fault: "pretraining" → "pre-training", each written form that appears) are added on their
  own, under a dated `# --- auto (pipeline/pronauto.py), DAY: verified by misaki ---` comment, and the same voicing
  uses them. The run log says "pronunciation: auto-added …" and the audio stage of the run record lists them.
- Unknown words that split into two known words ("Anyscale" → "Any-scale"; CamelCase at the capital) are only
  *proposals*: misaki can't tell a wrong espeak guess from a right one (Microsoft is said right today; "Micro-soft"
  would change it). A split is proposed only if the hyphenated form is fully known, keeps the consonants of
  espeak's guess and changes more than stress; name endings and suffixes ("-man", "-berg", "-able") don't count.
- *After the email* (the last step of `cmd_daily`, only once the day's email is sent), up to
  `pronunciation.research_max` (8) of the week's remaining unknown proper nouns and split proposals ("is X said as
  <split>?"), most frequent first, are put to Claude with web search. A sourced answer whose page loads is added with `# source: <url>, <date>`; "fine" (espeak
  already says it right) is recorded; anything without a source becomes a numbered question in the Saturday critic
  email. Claude down or no network: skipped, tried again the next day.
- Every decision is in `data/pronunciation/decisions.jsonl`; a word is never researched twice, and an auto entry you
  delete is not added again. To change one, edit its line in pronunciations.yaml.
- `./np pronounce auto [DAY] [--dry] [--no-research]` runs both by hand on DAY's spoken texts (it adds entries for
  the next voicing; it does not re-voice). Config: `pronunciation: {auto, research, research_max}` (defaults in code).
- `speech.pronounce` leaves text inside `[word](/phonemes/)` markup alone, so a shorter entry never nests inside a
  longer one's markup (12-14: "Marietje Schaake" / "Schaake").

## Late runs and double sends (12-24)
- 12-23 23:30 overnight run: the Mac was on battery (42% to 10%), so caffeinate -s held nothing and macOS ran it in 21 s dark wakes every ~16 min (the summarize log gaps match `pmset -g log` DarkWakes). 9.5 h instead of 25 min; the 05:00 run waited behind it for the model.
- Overnight runs stop at `schedule.overnight_deadline` (04:30; "off" = none): filter, summarize, critique and the Jev shadow stop at the next item. The 05:00 run (and the 06:00 morning check) stops an older run still going (SIGTERM, then SIGKILL; its record is closed as error) and sends the `late` alert. The morning check also sends `late` when a run is still going and no edition exists. An overnight run on battery sends the `power` alert.
- The subscriber send runs under `data/state/email-send.lock` (fcntl): a second process waits, then sees "already emailed". `./np release-check approve` records the approval but sends nothing while a daily run process is alive.
- Git pushes (the site, `previous`, backups) time out and kill their whole process group.

## Holidays (Steven, 12-24)
A holiday is one block in config.yaml, keyed by month-day so it recurs every year:

    holidays:
      "12-25": {name: Christmas, greeting: "...", spoken: "...", sound: bells}

On that day: `greeting` is the first line of the email (text and HTML) and the edition's site page; `spoken` is
said by the host before the usual opening of the briefing and the deep dive; `sound: bells` plays a short bell
motif (opening phrase of Jingle Bells, public domain, synthesised in pipeline/sonic.py, cached in data/sonic/holiday/)
before the sound logo. To add a holiday, add a block like the one above (config.yaml is protected: change it on dev
and ship). With no block for the day, every output is unchanged. Code: pipeline/holiday.py.
