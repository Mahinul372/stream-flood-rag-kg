# Sample data status

No redistributable numeric source sample is committed at the Phase 1 milestone.

Reasons:

- **FFWC/BWDB:** public bulletins and station-page snapshots were inspected, but reuse/redistribution terms were not verified. Snapshot counts and fields are documented in `../../DATA_AUDIT.md`; raw source files are not republished here.
- **NASA GPM IMERG:** public metadata was verified, but numeric granules require Earthdata Login and GES DISC authorization. No rainfall values were downloaded or invented.
- **ReliefWeb:** API access requires a pre-approved `appname`, and report reuse/redistribution is restricted. No report corpus or count was obtained.
- **HDX:** no candidate dataset was downloaded because each resource requires individual licence and coverage verification.

After access is approved, permitted samples should be added only with:

- source name and official URL;
- retrieval timestamp;
- observation/publication timestamps preserved separately;
- product/version and licence/attribution;
- schema and units;
- row/granule/report counts;
- missing-value summary; and
- a note stating whether redistribution is permitted.

Historical replay samples must be labelled as replay, never as live observations.
