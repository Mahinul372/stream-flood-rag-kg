# Knowledge Graph (Neo4j)

Static artifacts + in-memory implementation: Neo4j is unavailable in the
audit VM (`DATA_AUDIT.md` §8), so the Cypher has not been executed against a
live database. The Python layer enforces the same schema/guards the Cypher
assumes, and the in-memory graph mirrors the query semantics for unit tests.

## Layout

```text
knowledge_graph/
├── schema.py     # node labels, relationship types, allowed endpoints, provenance
├── guards.py     # reject unsupported / unprovenanced / invented graph facts
├── cypher.py     # parameterized constraint/MERGE/query builders
├── graph.py      # in-memory graph + traversal + query mirrors (unit tests)
└── cypher/
    ├── 001_constraints_indexes.cypher
    ├── 002_merge_templates.cypher
    └── 003_queries.cypher
```

## Schema

Nodes: `RiverStation`, `River`, `Location`, `FloodEvent`, `FloodReport`,
`ObservedCondition` — each with a unique identity property
(`station_id`, `river_id`, `location_id`, `event_id`, `report_id`,
`condition_id`).

Relationships (only these endpoint pairs are permitted):

| Type | From → To |
|---|---|
| `STATION_ON_RIVER` | RiverStation → River |
| `LOCATED_IN` | RiverStation / FloodEvent / FloodReport → Location |
| `OBSERVED_AT` | ObservedCondition → RiverStation |
| `EXPERIENCED_FLOOD` | RiverStation / Location → FloodEvent |
| `DOCUMENTS_EVENT` | FloodReport → FloodEvent |
| `NEARBY_STATION` | RiverStation → RiverStation |

## Evidence rules (enforced by `guards.py`)

- **Every edge requires provenance:** `source_id`, a timezone-aware
  `source_timestamp` (when the source observed/published the fact, not when
  it was ingested), an `evidence_ref` to the exact record/document, and an
  `ingestion_mode` (replay is labelled replay; synthetic is unit-test only).
- **Unsupported endpoint pairs and self-edges are rejected.**
- **`NEARBY_STATION` is gated on coordinates:** it requires a positive
  `distance_km`, a `distance_method`, `coordinates_verified = true`, and
  provenanced coordinates on both stations. Audited station coordinates are
  unverified/conflicting, so no nearby edge can honestly be created yet —
  the nearby-conditions query returns nothing until coordinates are
  reconciled. That is by design, not an omission.
- **Station coordinates** must be a pair or absent, in range, and carry
  `coordinate_evidence`; they are never required and never seeded.
- **`ObservedCondition.margin_to_danger_m`** may exist only with a water
  level, a contemporaneous danger level, and a known datum (`mMSL`/`mPWD`).
- **`FloodReport` Jamuna relevance** is derived: `relevant` requires
  `relevance_method` + `relevance_evidence`; it is never an official tag.
- **Flood events** require `started_at` + `evidence_ref`; no historical
  event series is invented.

## Cypher safety

Builders return `(query, params)`; user values travel only in `params`.
The only interpolated tokens are labels, relationship types and identity
property names from the schema whitelists (Cypher cannot parameterize
those). Multi-hop queries provided: stations approaching danger (latest
condition per station within a margin), nearby historical conditions,
reports for affected areas, and station context. Synthetic unit-test
conditions are excluded from every query.

## Integration blockers

1. Run `cypher/001_constraints_indexes.cypher` on a real Neo4j and verify
   constraint/index syntax for the deployed version.
2. Loader from silver/gold warehouse tables remains gated on verified
   station/river/location relationships and the ReliefWeb report corpus.
3. `NEARBY_STATION` population remains gated on reconciled station
   coordinates with provenance.
