# Release process: nothing outbound without the gate

"Outbound" = the public site and podcast feed, the subscriber email, Steven's private note, Gmail label
writes, the private backup push. Each of these calls `release.require()` first; it refuses unless
`./np release-check` passed for the exact code that is running (a fingerprint of every code file, prompt,
template and the Apps Script). If the code changed since the last pass, the gate re-runs automatically; if it
fails, the outbound step is skipped, the briefing still exists locally, and a macOS notification says why.

## What the gate checks
1. **Tests**: the whole suite (security tests included: mailbox guard, model isolation, SSRF guard, forward
   privacy, personal links, release gate).
2. **Secrets**: every tracked file, against token patterns and the real secret values (Keychain / .env);
   `.env` untracked and mode 600; `.gitignore` lists `.env` and `data/inbox/`.
3. **Invariants**, as code: mailbox only through the guard; `claude -p` with no tools (web stages: search and
   fetch only), no MCP servers, no secrets in its environment; web stages never receive mailbox text; the
   briefing's output gates (verified quotes, private names, personal links); site scan before publish; backup
   only to a private repo; dashboard localhost-only; Apps Script recipient limit; the private people list read
   in one place only.
4. **Outputs**: privacy scan of the last three editions (written, spoken, deep dives).
5. **Approval**: if a security-sensitive file changed (since 2026-10-18 H4: every code file, prompt, template, the Apps
   Script, every test, `.gitignore`, `config.yaml`, `author*.md`, `newsletters.yaml`, `conflicts.yaml`,
   `source_profiles.yaml`), a human records that they reviewed it:
   `./np release-check approve "reviewed: <what changed and why it is safe>"` (stored in
   `docs/security/approvals.json`, committed).
6. `live` (on the Mac): the installed Claude CLI supports the isolation flags.
7. **Dependencies (advisory, 2026-12-17)**: `pip-audit` lists known vulnerabilities in the installed Python packages.
   It is reported in every full release check and ship log as WARN, never blocks: the gate also runs before the
   morning send, and an advisory published overnight must not hold the edition. Fix by pinning the fixed version in
   `requirements.txt` on dev and shipping it (`./np setup` installs it).

## Workflow for any change
1. Change code (Claude or Steven) → commit (the pre-commit hook scans the staged files for secrets).
2. `./np release-check` → fix anything failing.
3. If it asks for approval: read the diff of the sensitive files (`git diff <last approved commit> -- <files>`),
   then approve with a note.
4. Push (the pre-push hook runs the full gate).

Evening check: the preflight service runs `./np preflight` at 20:30 and notifies if an approval is pending, so the
morning run isn't held. If a morning's outbound steps were held anyway, the run after the next approval sends them
(`_retry_outbound`).

**Action-needed emails (2026-10-19):** when the gate blocks the morning (or the evening check sees a pending
approval), a run produces no briefing, or the publish or email step fails, `pipeline/alerts.py` emails Steven once per
issue per day with what happened and the exact commands to run. This is the one email that does not wait for the gate
(the gate being blocked is its main reason to exist). It can only go to the owner address (`mailer.call(_alert=True)`
refuses any other recipient or action; Code.gs limits recipients too), and its text comes from fixed templates plus
the pipeline's own error messages, defused and privacy-checked.

Approvals need Steven, never Claude, a scheduled task or the dashboard. Claude says when an approval is needed and
what to look at, then queues a mac-tier job. Steven answers it one of three ways, each tied to that job and that day
by a key only the Mac's Keychain holds (pipeline/runner.py):
- **a tap on the phone** (ntfy, v0.2.24, the usual way): Approve or Reject on the notification sends a one-time
  token over a private topic; the runner checks it on its next tick;
- **the Mac dialog** (shown for 90 seconds when the phone link for that job went out today; otherwise the long
  19-minute dialog. A failed phone send is retried each tick and its reason kept in the job file's `phone_check`
  ("phone link not sent: ..."), shown on the home page's Needs you line. 12-20: a silent ntfy failure left only
  the 90 s dialog for 6 hours);
- **the approval page with a passphrase** (v0.2.22, fallback): the page sends a proof made on the phone from the
  passphrase, checked against the Keychain.
None of the email, the mail script's records or the job files can stand in for these, so Claude, which can read all
of them, cannot approve.

**Approval up front in chat (Steven, 2026-10-31; v0.2.37).** Taps that arrived 10–20 minutes after a task started,
when Steven was away from the Mac, were the interruption. For `ship` and `release` only, Steven's yes in chat (asked
by Claude when the task starts; answerable in the Claude iOS app) is the approval: Claude quotes it in the job's
`chat_approval`, and the runner releases on its own once tests and the soak on today's edition pass, then notifies
him. The trade-off, accepted by Steven: this rests on Claude quoting him faithfully, like the chat tier always has,
not on a key only the Mac holds. Failed tests, a soak that needs review, a run in progress or an unsent edition, and
the slot rules still stop it. `rollback`, `push-code`, `approve` and every secrets setup keep the tap.

**No-ask jobs (same day):** re-recording after an agreed correction (`remaster`) and rebuilding a broken deep dive
on its topic (`deepdive-rebuild`) are auto tier; checks, previews, probes and the daily X-list refresh already were.
Each is logged and notified.

**Releases go when ready (Steven, 2026-11-05; v0.2.58).** The 08:30–20:00 release window is gone. A ship or release
waits only while a run is in progress, or while today's edition is between the morning run and its send (from 04:30
until it is sent, at most until 11:00). Evenings and nights are fine. A waiting approval is signed for one day and
lapses at 23:30 (was 20:00); no Mac dialog is shown if its answer would land after 23:30.

**The daily launch comes first (Steven, 2026-12-20; v0.2.75).** Protected files changed outside a release no
longer hold the morning edition. Before the morning run (and before a later retry of a held send),
`release.restore_released` sets the changed files aside in `data/state/held-changes/<time>/`, puts back the last
release's versions (the tag in data/state/releases.jsonl) and removes protected files the release didn't have; the
approval then matches and the edition runs on released code. Steven gets a notification and the action-needed
email naming the files. Nothing is lost: ship the change through dev, or copy it back and approve it. Off with
`release.restore_for_launch: false`. A failing test or a secret still holds the edition, as before.

## Release rules for day-to-day stability (2026-10-30)
The newsletter matters more than the next feature. From v0.2.33:
- **One slot a day.** Feature work batches into one `ship` per weekday, from 13:00 (`release.slot`): after the
  edition and the takes, before the 15:30 advance draft. A second slot ship the same day, or a slot ship at a
  weekend, is refused with the reason ("expired"), not held.
- **The fix lane.** `ship` with `lane: fix` is for something that is broken (a failed run, a wrong page, a lost
  input). It goes at any time and doesn't use the slot. Claude says in chat why it is a fix.
- **The soak.** Every ship rebuilds today's edition in dev with the new code (`./np staging run`, outbound off) and
  compares it with what went out (`./np staging compare`: sections, counts, length, links, audio, privacy). A compare
  that needs review stops the ship before Steven is asked; it goes only with `accept: "accepted: <Steven's words>"`.
  Since v0.2.44 the soak also rewrites the day's deep dive on production's topic (`--deepdive`), and the compare
  reports it (status, words, sources, checked / held); a dive that does not complete in dev needs review.
  The Approve shows the lane and the soak verdict.
- **The release window (Steven, 2026-12-19; v0.2.72).** For weekends and focus days: `./np release-window open
  "why"` queues a `release-window` job that only Steven can approve (phone tap, passphrase page or the Mac dialog;
  never a chat yes, Claude or a schedule). The approval writes `data/state/release-window.json`, signed with the
  Keychain key, so a file written by hand is not a window. Until 20:00 that day, up to 3 slot ships go on any day and
  before 13:00. A window ship never starts 14:50-16:15 (around the 15:30 `claude -p` run; the morning rules still
  hold), and after each one the runner queues a canary (`rehearse`: a no-send rebuild and compare); the next window
  ship waits until that passes. `./np release-window status | close`. The fix lane is unchanged.
- **The mini-critic gate (12-19; a % since 12-20, v0.2.73).** The compare reports the mini-critic score of dev
  against production; it stops a ship only when dev is 12% or more lower on the same day and the drop is past the
  noise (`minicritic.gate_pct`; `gate_drop` in points if set; 0 = off). It was 8 points in v0.2.72.
- `release` (no tests, no soak) is only for finishing a ship whose release step failed.

Baseline: the first approval is Steven's, after reading `REVIEW-2026-10-15.md`. Until then every outbound
step is blocked (the morning briefing is still produced locally).


## Rules for tests (2026-10-23)
- Tests describe the code, never the machine: no reading of real processes, the clock (pass `now`), the network,
  or files outside a temp folder. Test runs set `NP_ENV=production` and `NP_TESTING=1`.
- The full gate runs at release time and in the evening preflight. Mornings only confirm that the running code
  is code that already passed and is approved (`release-passed.jsonl`), so a test can never block a send.

## Protected files change only through a release (since v0.2.46)
On 2026-11-01 a house-views edit was committed straight to production the evening before; the morning run built
the edition but the gate held the publish, the email and the backup until the change was approved. Since then:
- Every security-sensitive file (the `SENSITIVE` list in pipeline/release.py: code, tests, config.yaml, owner.yaml,
  author.md, house_views.md, newsletters.yaml, conflicts.yaml, source_profiles.yaml) changes on dev and reaches
  production in a release, with Steven's approval. That includes Claude's edits.
- `pronunciations.yaml` left the list on 2026-12-12: it is live content, edited in production from the dashboard and
  by the operator, checked by `./np pronounce lint` and the listen check, and committed with the run's archive commit.
  A wrong entry changes only how a word is spoken.
- The pre-commit hook refuses a commit on production's `main` that touches one of them, unless the release tool
  makes it (`NP_RELEASE=1`).
- The run queue checks every pass for protected files that no longer match the last approval (uncommitted edits
  too). On a new change it notifies Steven and queues an `approve` job, so the approval prompt reaches his phone at
  once; when a ship or release is already queued it only notifies, because that release approves them.
