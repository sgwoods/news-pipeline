# Public project hub (sgwoods.github.io/public)

Steven's hub lists his projects from per-project status manifests. The contract lives in the hub repo
`sgwoods/public`: `AI-BRIEFING-EXPORT.md` (this project's handoff: fields, page, credentials),
`PUBLIC_STATUS_INTERFACE.md` (the 15 base fields), `PROJECT-STATUS-CONTRACT.md` (the four source fields, the
observer, notifications) and `PUBLIC-OPERATING-MODEL.md`. This project is an **exporting standalone project**
there, id `ai-briefing`; the hub observes its public code repo (`code_repo`, sgwoods/news-pipeline).
Last checked against the contract: 2026-12-15 (contract files last changed 2026-10-22 / 10-27).

## What this project owns in the hub (and nothing else)
- `data/projects/ai-briefing.json`: status manifest, schema 1.0, 19 keys in this order: the 15 base keys
  `schema_version, project_id, active, display_name, description, project_page_path, repo_url, dashboard_url,
  experience_url, repo_pushed_at, status_generated_at, status_label, status_value, focus_label, focus_value`,
  then `source_commit, source_commit_at, source_ref, source_dirty`. Two-space indent, UTF-8, trailing newline,
  ISO 8601 UTC times ending in `Z`, `null` for missing URLs, no other keys (never `status_sync` or
  `source_build_at`: those are Star Swarm's importer).
- `ai-briefing.html`: the top-level project page, exporter-owned (the hub never rewrites it). Hub structure:
  `assets/public-site.css`, `assets/project-freshness.js`, `shell shell--narrow`, `hero` / `heroTop` / `eyebrow` /
  `heroHomeLink` → `index.html`, `links` / `button`, `panel` sections, and the freshness panel
  (`id="repository-freshness"`, `data-project-freshness="ai-briefing"`, `data-source-commit` and
  `data-source-dirty` from the same payload as the JSON, `aria-live="polite"`, the fallback link to
  `index.html#repository-activity`). A small inline style for this page only (author photo, tagline, teal
  from `brand/brand.yaml`, v0.2.44); the hub's shared CSS is never changed.

Never edit the hub's `index.html`, other projects' files, card order, homepage wording, the shared "Repository
work last updated" line, observations or generated indexes. Portfolio judgment (priority, next step, drift)
lives in the hub's `PROJECT-SUITE-OVERVIEW.md` and is the hub session's to write.

## Values
- `repo_url` = `https://github.com/<code_repo>`; `dashboard_url` = `null` (the operations dashboard is local and
  private); `experience_url` = `publish.site_url`.
- `source_*` = the released public code: the VERSION tag (e.g. `v0.2.66-beta`) in the public code repo, its full
  SHA and its real committer time in UTC, `source_dirty` `false`. `repo_pushed_at` = `source_commit_at` (not the
  publish time). `status_generated_at` = when the payload was built.
- `status_label` "Current release", `status_value` "vX.Y.Z-beta · edition YYYY-MM-DD (+ deep dive)" (release plus
  edition, which the contract allows). `focus_value` from `hub.focus` in config.yaml; overrides
  `hub.display_name`, `hub.description`, `hub.active`.
- The export **refuses** (it never falls back to today's date or to public `main`) when the tag is missing
  locally or on GitHub, GitHub's tag points elsewhere, or the code running here is not the tagged release.

## How the files are produced and handed over (push, not copy)
`pipeline/hub.py`:
- `./np hub status`: builds both files and prints the manifest; writes nothing.
- `./np hub push` (called after every `./np publish`, the daily run's publish and `./np ship`): builds both files,
  runs the same private-term scan as the public code export, then in `.hub/` (a clone of `sgwoods/public`):
  fetch and hard-reset to current `origin/main`, write the two files, commit **only if they changed apart from
  the export time**, stage the two literal paths, refuse if anything else is staged, commit
  "Update public status manifest for ai-briefing" (no skip-CI marker) and push without force; a rejected push
  reconciles with `main` and retries (3 times). A failure is logged and never blocks the briefing.
- After a push (or a no-op), `hub/data/projects/ai-briefing.json` and `hub/ai-briefing.html` in this repo are
  set to exactly what the hub holds, as the record (committed with the archive).
- The push to hub `main` triggers the hub's `render-public-index.yml` (observer, index, Pages build); no
  separate dispatch is needed. Credential: Steven's normal git credential for `sgwoods/public` (Contents write);
  the two-file allowlist is enforced here because GitHub cannot scope it to paths.

## The quality story on the page
`pipeline/hubquality.py` (Steven, 12-15: quality, not traffic, leads the page) adds two panels above the release
notes:
- **Quality, measured**: the strategy and goals, the weekly critic score as a chart (ours against the field
  median; other shows are never named or scored one by one, only the median and our rank leave the module), numbered
  markers for what moved the score with when it was or will be fixed, and the daily checks (share passed per edition,
  release lines, the most frequent misses with what addresses each).
- **Roadmap**: the planned improvements by area, each shipped, planned or under consideration.

- **Effort and compute**: goals are levels held two weeks, not dates (Steven, 12-15), so the page shows what the
  improvement costs instead: development tokens per week, agent-hours second (`pipeline/deveffort.py`, totals from
  the Claude Code transcripts on this Mac, kept in `data/compute/dev-effort.json` at every hub push because Claude
  Code deletes old transcripts; weeks before the first transcript estimated from code commits), and the daily
  pipeline's own model and voice minutes (`pipeline/compute.py`). The owner's own time is not counted.

The words come from `docs/public/quality-timeline.yaml` (public text, edited on dev); the numbers from
`data/critic/*.json` and `data/quality/*.json`. Charts are inline SVG, a `<title>` on each mark and a table under
each chart.

The site's old `/hub/` copy (sgwoods.github.io/ai-briefing/hub/...) was retired in v0.1.1 and is gone (404).

## Public facts only
No subscriber counts or details, addresses, source lists, private names, board seats, settings, the local
dashboard, or operational identifiers (config keys, channel ids, paths) in either file. The page's release-notes
panel therefore shows each of the last two releases as its item titles only (the leading bold text or a short
"Label:"; parentheses, `code` and the owner's first name dropped) and links to the full notes on the site.

## Not done here (needs Steven)
- **Working activity** (hub `WORKING-ACTIVITY-INTERFACE.md`, `REPOSITORY-HANDOFFS.md`, 10-22): the hub asks for a
  separate owner-approved daily export of `data/activity/ai-briefing.json` (commit counts by category, no hashes or
  messages). The hub still shows the 10-22 hub-assisted baseline, flagged stale after eight days. Adding it means a
  third hub path, which needs Steven's decision (and a classification policy) first.
