# news-pipeline

The code behind **AI Briefing**: a daily AI briefing for early-stage investors and builders. Each morning it writes
an edition, records a ~10-minute podcast episode with the day's deep dive (a longer two-voice flagship on
Saturdays), publishes a static site and podcast feed, and emails subscribers.

- Live site and podcast: https://sgwoods.github.io/ai-briefing/
- Project page: https://sgwoods.github.io/public/ai-briefing.html
- Release notes: [`CHANGELOG.md`](CHANGELOG.md), the [tags](https://github.com/sgwoods/news-pipeline/tags) (one per
  release) and the site's [release notes](https://sgwoods.github.io/ai-briefing/releases/index.html)
- Architecture, with diagrams: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
- Status: **beta** (`0.MINOR.PATCH`; the current version is in [`VERSION`](VERSION)). It runs every day for a small
  number of outside readers. This repository is updated when a release ships.

This repository is the code only. The working instance's content, its sources, the people it follows, the editor's
perspective, subscribers and the archive live in a separate private repository. They are never published here
(see "What is not here").

## What it does
fetch → filter → summarize and rank → cluster into stories → critique → verify → editorial → write → fact check →
deep dive → audio → publish → email

- **Sources:** RSS and sitemaps, Bluesky lists and accounts, X accounts read through public mirrors (no X API),
  newsletters read from a Gmail label (read-only IMAP), links shared in Slack, and a company watchlist with GDELT
  and Google News search. Source health is tracked, and a source URL is checked as live before it is used.
- **Weighing evidence:** every source has a profile (primary, reporting, analysis, opinion, aggregator, social), so
  "five sources" becomes "1 primary + 1 report + 3 commentaries". A Must read needs primary or reporting evidence.
  See [`docs/SOURCE-PROFILES.md`](docs/SOURCE-PROFILES.md).
- **Fact checking:** figures and quotes are traced to their source, searched for before they are cut, and flagged
  when they can't be confirmed. See [`docs/FACT-CHECKING.md`](docs/FACT-CHECKING.md).
- **Our read:** stories take positions under written house views, and each call is logged so it can be scored later.
- **Deep dives:** one topic a day, chosen from suggestions with a recent hook. See
  [`docs/DEEP-DIVES.md`](docs/DEEP-DIVES.md).
- **Quality:** a daily scorecard and a weekly critic that rates the briefing against leading shows. See
  [`docs/CRITIC.md`](docs/CRITIC.md).
- **Models:** each stage runs on a local model behind an OpenAI-compatible server (Ollama or LM Studio), on Claude
  Code (`claude -p`, on a subscription) or on the Claude API, chosen per stage in `config.yaml`. The working instance
  filters and summarizes locally and uses Claude for clustering, critique, editing and the scripts. Audio is local
  Kokoro TTS.
- **Release gate:** every outbound step (site, email, podcast, backups, this repository) first passes tests, a
  secret scan, privacy invariants and a human approval of security-sensitive changes. See
  [`docs/security/RELEASE.md`](docs/security/RELEASE.md).
- **Operations:** a local dashboard, a run queue that runs one job at a time, and `./np` shortcuts for everything.
  See [`docs/OPERATIONS.md`](docs/OPERATIONS.md).

## Run it yourself
Needs macOS or Linux and Python 3.10 or later.
```
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp owner.example.yaml owner.yaml                    # who runs this instance (keep it private)
cp source_profiles.example.yaml source_profiles.yaml
./np tests                                           # unit tests
./np help                                            # every command
```
You also need a `config.yaml` (models, schedule, site), a `sources.yaml` and a `perspective.md` (your lens: the
people, topics and scepticism that steer the briefing). `.env.example` lists the secrets, which go in `.env` and
are never committed. "Running your own instance" in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) has more.

## What is not here
The instance's private files: `owner.yaml`, `config.yaml`, `perspective.md`, the house views, `author*.md`, the
source and newsletter lists, the watchlist and conflict lists, subscriber data, reader feedback, the archive of
fetched articles, and the working notes (plans, reviews, the session hand-off). The public copy is built from the
private repository by an allowlisted export that strips private blocks, replaces personal details and team channel
names with placeholders, scans for anything private and runs the tests before anything is pushed.

## Licence
MIT. See [`LICENSE`](LICENSE).
