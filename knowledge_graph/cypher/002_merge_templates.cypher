// 002_merge_templates.cypher
// Parameterized MERGE templates. Values are always passed as $parameters
// (see knowledge_graph.cypher.merge_node / merge_relationship, which also
// enforce the guards); labels/types below are schema whitelist tokens only.
// Every relationship property set MUST include provenance_source_id,
// provenance_source_timestamp, provenance_evidence_ref and
// provenance_ingestion_mode -- the Python guard rejects edges without them.

// Node template (example label; identity property per schema.NODE_ID_PROPERTY)
MERGE (n:RiverStation {station_id: $node_id})
SET n += $properties
RETURN n;

// Relationship template (example type; endpoints per RELATIONSHIP_ENDPOINTS)
MATCH (a:RiverStation {station_id: $start_id})
MATCH (b:River {river_id: $end_id})
MERGE (a)-[r:STATION_ON_RIVER]->(b)
SET r += $properties
RETURN r;

// NEARBY_STATION additionally requires $properties to contain distance_km,
// distance_method and coordinates_verified = true, with provenanced
// coordinates on both stations. Until station coordinates are reconciled,
// no NEARBY_STATION edge may be created.
