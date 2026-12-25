# Zinnwald Ski Weather Implementation Plan

## Implementation status

The source could not be resolved in the implementation environment, so live field names
and units could not be verified. The implementation therefore uses an isolated, best-effort
HTML extractor with a separate Zinnwald JSON file and API route. It intentionally does not
claim that live Zinnwald values are available, and deployment continues when this source
cannot be fetched.

## Goal

Add current ski-weather information from [zinnwald.de/skiwetter](https://zinnwald.de/skiwetter/)
to the existing Skiwetter app, while preserving Altenberg's current scraper, data contract,
and dashboard behavior.

This document describes the planned implementation; it does not imply that the source has
been inspected or that scraping has been implemented.

## Current project context

- `scraper/scraper.py` downloads an Altenberg PDF, extracts weather fields, and writes
  `data/weather.json`.
- `web/main.py` exposes that data at `/api/data`; `web/templates/index.html` renders the
  Altenberg dashboard.
- `scripts/generate_static_page.py` reads `data/weather.json` and renders the same template
  to `docs/index.html` for GitHub Pages.
- `.github/workflows/scraper.yml` runs the scraper before validating the output and
  generating the static page. This is the current scheduled and deployment path.
- The Zinnwald URL could not be resolved in the environment when this plan was prepared.
  Its page structure, data fields, units, update cadence, and any underlying API therefore
  remain to be verified.

## Design decisions

1. **Keep source data separate.** Store Zinnwald data in `data/zinnwald_weather.json`;
   do not change the shape or meaning of `data/weather.json`, which remains the Altenberg
   record.
2. **Prefer a stable, permitted source.** Before implementing a parser, inspect the live
   page, its network requests and any public data endpoint. Review applicable site terms
   and `robots.txt`. Prefer a documented or clearly intended public endpoint; use
   HTML parsing only if needed. Use a browser only if the required data is rendered solely
   client-side.
3. **Be conservative with collection.** Use the least frequent fetch cadence that provides
   useful freshness and complies with source guidance. Do not collect historical data or
   unrelated page content as part of this change.
4. **Make failures visible without destroying good data.** A failed request, changed page,
   or invalid response must be logged and must not overwrite the last successfully parsed
   Zinnwald record. The dashboard should identify old data rather than present it as current.
5. **Keep existing interfaces compatible.** Leave `/api/data` and Altenberg rendering
   semantics unchanged. Add a Zinnwald-specific data endpoint or equivalent additive
   interface instead of changing the existing response into a different shape.

## Proposed Zinnwald data contract

Confirm the actual fields and units from the source before finalizing this contract. Persist
only fields that the page actually supplies; do not infer missing values.

```json
{
  "source": "https://zinnwald.de/skiwetter/",
  "observed_at": null,
  "fetched_at": "ISO-8601 timestamp",
  "temperature": null,
  "weather_condition": null,
  "snow_depth": null,
  "snow_type": null,
  "last_snowfall": null
}
```

`observed_at` should describe the source's observation/update time, if available;
`fetched_at` records when this application retrieved and validated the data. Represent
unavailable fields as `null`, retain source units (or convert them explicitly and
consistently), and document any conversions. The field list is a starting point based on
the existing dashboard, not a claim about Zinnwald's page.

## Implementation phases

### 1. Verify source and specify parsing

- Reach the page from the implementation environment and record the relevant page/API
  request, response format, required fields, units, and source update timestamp.
- Check terms, `robots.txt`, and any stated rate or reuse requirements.
- Determine whether the content is server-rendered, available from a public endpoint, or
  requires JavaScript.
- Save a small representative response as a test fixture, excluding unrelated content
  and personal data.
- Stop and revisit the approach if there is no clearly permitted, reasonably stable way
  to retrieve the information.

**Exit criteria:** a documented, reproducible fetch and parse strategy; confirmed field
names and units; and an appropriate request cadence.

### 2. Implement an isolated fetcher

- Add a focused Zinnwald scraper module under `scraper/` rather than coupling its
  source-specific parsing to the Altenberg PDF parser.
- Reuse existing HTTP and HTML parsing dependencies where appropriate; avoid adding a
  dependency unless source inspection proves it necessary.
- Set explicit connect/read timeouts, a descriptive user agent where appropriate, and
  bounded retries for transient failures. Do not retry indefinitely or bypass access
  controls.
- Parse into the confirmed typed data contract and reject malformed or incomplete
  responses according to the source's required fields.
- Write to `data/zinnwald_weather.json` only after a successful fetch and validation;
  use the existing project logging conventions and report failures with context.

**Exit criteria:** a successful fixture-backed parse produces the agreed JSON shape, and
fetch or validation failures leave existing saved data unchanged.

### 3. Add the Zinnwald data to app interfaces

- Add a separate Zinnwald API route in `web/main.py`, without changing `/api/data`.
- Update `web/templates/index.html` to clearly distinguish Zinnwald from Altenberg and
  render only the fields available in the confirmed contract.
- Show the source update/fetch time and indicate when data is missing or stale; do not
  silently substitute Altenberg values for Zinnwald.
- Update `scripts/generate_static_page.py` to load both resort records and render the same
  two-resort view for GitHub Pages. A missing Zinnwald record should not hide valid
  Altenberg data, or vice versa.

**Exit criteria:** the API and server-rendered page expose both resorts independently, and
the static page renders either resort when only its data file is available.

### 4. Integrate collection with deployment

- Update `.github/workflows/scraper.yml` to run the Zinnwald fetcher alongside the existing
  Altenberg scraper before output validation and static-page generation.
- Validate the Zinnwald JSON independently (file exists when expected, valid JSON, required
  fields and timestamp shape) so a bad response cannot silently publish malformed data.
- Keep existing schedule, daily de-duplication, deployment permissions, and Altenberg
  verification behavior unless source cadence or operational evidence requires a separately
  reviewed change.
- Ensure a Zinnwald source failure is visible in workflow logs. Decide during implementation
  whether such a failure should fail deployment or allow a deploy using the last known-good
  data; whichever behavior is chosen, make it explicit and test it.

**Exit criteria:** the workflow runs both fetches and generates a deployable page without
changing the existing Altenberg output contract.

### 5. Test, document, and roll out

- Add scraper tests in `tests/` for representative valid data, missing optional fields,
  malformed/changed source markup or payload, request errors/timeouts, and preservation of
  the last good data.
- Add API and page/static-generator tests covering both data sources independently,
  missing data, and stale-data presentation.
- Run the focused tests, then the repository checks (`uv run ruff check .`,
  `uv run ruff format --check .`, `uv run ty check`, and `uv run pytest`).
- Update `README.md` with Zinnwald source attribution, data fields, update behavior, and
  troubleshooting guidance after those details are confirmed.
- Deploy and verify actual source values, units, timestamps, API output, and static page;
  monitor scheduled runs for source changes or rate-limit responses.

**Exit criteria:** tests and checks pass, both resort panels show values traceable to their
own source, and a failed Zinnwald fetch does not misrepresent old or Altenberg data.

## Likely files to change

- `scraper/zinnwald_scraper.py` (new; final name may follow repository conventions)
- `data/zinnwald_weather.json` (runtime output; do not commit fetched live data by default)
- `web/main.py`
- `web/templates/index.html`
- `scripts/generate_static_page.py`
- `.github/workflows/scraper.yml`
- `tests/test_zinnwald_scraper.py` and focused API/page tests
- `README.md`

## Open questions to resolve during implementation

- Which fields does the source actually expose, and what units/time zone does it use?
- Does it provide a public endpoint or server-rendered data that is more stable than
  scraping page markup?
- What request interval is allowed and sufficient, given the source's own update cadence?
- If a Zinnwald scrape fails, should the GitHub Pages deployment proceed with last-known-good
  data, or fail so the issue is immediately visible?
- How should staleness be defined relative to the verified source update and collection
  cadence?
