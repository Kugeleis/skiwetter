# Skiwetter Altenberg

[![CI](https://github.com/Kugeleis/skiwetter/actions/workflows/ci.yml/badge.svg)](https://github.com/Kugeleis/skiwetter/actions/workflows/ci.yml)
[![Scrape & Deploy](https://github.com/Kugeleis/skiwetter/actions/workflows/scraper.yml/badge.svg)](https://github.com/Kugeleis/skiwetter/actions/workflows/scraper.yml)

A modern, automated ski weather dashboard that scrapes daily "Tages-News" PDFs from [altenberg.de], extracts temperature, snow depth, snow type, weather condition, last snowfall, and update time, and displays them in a responsive Milligram interface.

## 🎯 Project Intention

Automatically fetch the resort's PDF report, parse key metrics, and serve fresh data so skiers always see up-to-date conditions.

## ✨ Features

- Automated PDF scraping & extraction
- Independent Zinnwald page scraping with last-known-good data preservation
- Milligram UI with both resort reports and a webcam visible on mobile
- Fully Dockerized (scraper, web, analysis)
- Animated snowflakes
- Built with `uv`, `ruff`, `pytest`

## 🚀 Quick Start

### Prerequisites

- Docker & Docker Compose (optional local `uv`)

```bash
git clone <your-repo-url>
cd skiwetter
docker compose up -d
docker compose logs -f
```

App at `http://localhost:8000`.

## 📦 Deployment

1. Clone → `cd skiwetter`
2. Optional `.env` (`DATA_FILE=/data/weather.json`)
3. `docker compose up -d`
4. Reverse proxy (Nginx example) + Let's Encrypt SSL via Certbot.

Update: `git pull && docker compose down && docker compose up -d --build`.

## ⏰ Scraper Schedule

Default: every **4 hours** (`interval: 4, unit: hours`) in `data/schedule.yaml`.
Override via `data/schedule.yaml`:

```yaml
hourly:
  interval: 1
unit: hours
specific_times:
  times: ["07:00","11:00"]
```

Apply: `docker compose restart scraper`.

### Trigger from an external service

Send an authenticated GitHub `repository_dispatch` event to start the same scrape-and-deploy workflow:

```bash
curl --fail-with-body --request POST \
  --header "Accept: application/vnd.github+json" \
  --header "Authorization: Bearer $GITHUB_TOKEN" \
  --header "X-GitHub-Api-Version: 2022-11-28" \
  https://api.github.com/repos/Kugeleis/skiwetter/dispatches \
  --data '{"event_type":"scraper"}'
```

Set `GITHUB_TOKEN` to a fine-grained token with **Contents: write** permission for this repository. Keep the token secret; the event runs the workflow on the default branch.

## 🛠️ Development

```bash
uv sync
uv run pytest
uv run ruff check .
uv run ruff format .
```

Tasks: `task check`, `task format`, `task clean`, `task bump-patch|bump-minor|bump-major`, `task dev`. `duty.py` removed; commands inlined in `Taskfile.yml`.

## 🧪 Tests

```bash
uv run pytest
uv run pytest --cov=scraper --cov=web
BROWSER_PATH=$(pwd)/vivaldi_wrapper.sh uv run python tests/visual_test.py
```

## 🔄 CI (GitHub Actions)

The **CI** workflow runs on pushes and pull requests targeting `main`:

- **check**: `ruff check`, `ruff format --check`, `ty check`, `pytest -v` (Playwright Chromium)
- **build-and-push** (matrix: web, scraper, analysis): builds & pushes to GHCR **only on `push` to `main`** after `check` passes (`github.event_name == 'push' && github.ref == 'refs/heads/main'`). Caches GHA layers (`cache-from: type=gha`, `cache-to: type=gha,mode=max`).

The **Scrape & Deploy** workflow runs on schedule, manual or external dispatch, and pushes to `main`. Its separate **Scrape & Validate** and **Deploy to GitHub Pages** jobs make scraping and publishing status visible independently in Actions.

## 📄 Tooling

- `pyproject.toml`: single `[dependency-groups].dev` (merged `dev` groups), `requires-python >=3.15`, `pre_commit_hooks = ["uv lock"]` for bump-my-version.
- Pre-commit (via `prek.toml`): builtin, ruff, ruff-format, ty, pytest, plus `uv lock`.
- Container images: `Dockerfile.web`, `Dockerfile.scraper`, `Dockerfile.analysis`.

## 📁 Layout

```bash
skiwetter/
├── scraper/ ... │ web/ ... │ tests/ ... │ scripts/ ...
├── data/ (schedule.yaml, weather.json, tages_news.pdf)
├── Dockerfile.* ...
├── pyproject.toml, Taskfile.yml, uv.lock
```

## 📝 License

Educational & personal use – respect altenberg.de TOS.

## 🤝 Contributing

Fork → feature branch → change → `uv run pytest` → push PR.

## 🐛 Troubleshooting

- Scraper not finding PDF → website structure changed; verify URL.
- "Data not available" → ensure scraper ran; check logs.
- Docker build fails → `docker compose build --no-cache`.

## 📧 Contact

Open an issue on GitHub.
