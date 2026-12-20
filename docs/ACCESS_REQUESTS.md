# External access checklist

These steps require Mahi's own accounts or registration. Do not paste
passwords, tokens, Earthdata credentials, or a ReliefWeb `appname` into GitHub
issues, source files, or chat transcripts. Configure secrets only through a
local `.env` file or an approved secret manager.

## 1. FFWC/BWDB developer registration

Contact/registration route identified in the audit: https://api.ffwc.gov.bd/
and `api.support@bwdb.gov.bd`.

Ask for:

- endpoint paths, methods, authentication, and response schema;
- historical start date, depth, granularity, and update cadence;
- station coordinates for the 10 Jamuna stations, reconciled by station ID;
- timezone and exact observation-time convention;
- danger-level history, effective dates, and datum definitions;
- warning/alert payload schema and severity taxonomy;
- rate limits and retry guidance;
- storage, redistribution, publication, attribution, and derived-data terms;
- whether rainfall observations are exposed by the API.

## 2. NASA Earthdata / GES DISC

- Create a free Earthdata Login.
- Authorize **NASA GESDISC DATA ARCHIVE** for the account.
- After authorization, the project will download only a small Jamuna/upstream
  bounding-box subset of IMERG Final and Late daily data for schema, unit,
  timestamp, completeness, and distribution-shift validation.
- Record dataset DOI, product version/run, subset bounds, and access date.

## 3. ReliefWeb API

- Request a pre-approved API `appname` for read-only research use.
- After approval, run verified Bangladesh flood count queries before harvesting.
- Preserve original publication date, ReliefWeb created/changed dates, source
  organization, canonical URL, original URL, and derived Jamuna-relevance
  evidence separately.
- Do not publish a restricted full-text/PDF corpus without rights review.

## 4. Docker-capable integration environment

Provide one of:

- Mahi's computer with Docker Desktop/Engine and Docker Compose;
- a cloud VM with enough CPU/RAM/disk for Kafka, PostgreSQL/PostGIS/pgvector,
  Neo4j, dbt, and Streamlit; or
- approved managed equivalents that still satisfy the specified stack.

The clean-environment test must start from an empty volume set, run health
checks and migrations, execute integration tests, restart consumers/services,
and verify persistence and failure recovery.

## Draft messages (not submitted)

### FFWC/BWDB

Subject: Developer API registration for Jamuna River flood-intelligence research

Hello,

I am developing a research project on evidence-grounded river flood
intelligence for the Jamuna River Basin. Please advise how to register for
developer API access and obtain documentation covering endpoints,
authentication, response schema, historical depth/granularity, station
coordinates, timezone, danger-level history/datum, warnings, rate limits, and
licence/attribution terms.

Thank you.

### ReliefWeb

I request a pre-approved ReliefWeb API `appname` for read-only academic
research on Bangladesh/Jamuna flood reports. The project will preserve source
attribution and canonical/original URLs, use report evidence for citation, and
will not redistribute restricted full text without rights review.
