// 003_queries.cypher
// Multi-hop read queries. All values are $parameters; see
// knowledge_graph.cypher for the builders that produce these with params.
// Synthetic unit-test conditions are excluded from every query.

// Stations above the EA typical range: latest condition at/before $as_of
// whose margin above typical_range_high_m is >= $min_margin_m. This is a
// derived margin, not an official EA warning threshold.
MATCH (c:ObservedCondition)-[:OBSERVED_AT]->(s:RiverStation)
WHERE c.observed_at <= $as_of
  AND c.margin_above_typical_high_m IS NOT NULL
  AND c.margin_above_typical_high_m >= $min_margin_m
  AND coalesce(c.ingestion_mode, 'unknown') <> 'synthetic_test'
WITH s, c ORDER BY c.observed_at DESC
WITH s, head(collect(c)) AS latest
RETURN s.station_id AS station_id, s.station_name AS station_name,
       latest.observed_at AS observed_at,
       latest.water_level_m AS water_level_m,
       latest.typical_range_high_m AS typical_range_high_m,
       latest.margin_above_typical_high_m AS margin_above_typical_high_m,
       latest.evidence_ref AS evidence_ref
ORDER BY margin_above_typical_high_m DESC
LIMIT $limit;

// Nearby historical conditions via verified NEARBY_STATION edges only
// (straight-line haversine distance from EA API coordinates).
MATCH (s:RiverStation {station_id: $station_id})
      -[near:NEARBY_STATION]-(other:RiverStation)
WHERE near.distance_km <= $radius_km
  AND near.coordinates_verified = true
MATCH (c:ObservedCondition)-[:OBSERVED_AT]->(other)
WHERE c.observed_at >= $start AND c.observed_at <= $end
  AND coalesce(c.ingestion_mode, 'unknown') <> 'synthetic_test'
RETURN other.station_id AS station_id, near.distance_km AS distance_km,
       near.distance_method AS distance_method,
       c.observed_at AS observed_at, c.water_level_m AS water_level_m,
       c.margin_above_typical_high_m AS margin_above_typical_high_m,
       c.evidence_ref AS evidence_ref
ORDER BY c.observed_at ASC, distance_km ASC
LIMIT $limit;

// Reports documenting flood events that affected a named location.
MATCH (loc:Location {location_name: $location_name})
      <-[:LOCATED_IN]-(event:FloodEvent)
      <-[:DOCUMENTS_EVENT]-(report:FloodReport)
WHERE event.started_at >= $start AND event.started_at <= $end
RETURN report.report_id AS report_id, report.title AS title,
       report.source_org AS source_org,
       report.published_at AS published_at,
       event.event_id AS event_id, event.started_at AS event_started_at,
       report.evidence_ref AS evidence_ref
ORDER BY event_started_at DESC
LIMIT $limit;

// Station context: river, catchment, flood areas, neighbours, events.
MATCH (s:RiverStation {station_id: $station_id})
OPTIONAL MATCH (s)-[:STATION_ON_RIVER]->(river:River)
OPTIONAL MATCH (s)-[:LOCATED_IN]->(loc:Location)
OPTIONAL MATCH (s)-[near:NEARBY_STATION]-(other:RiverStation)
OPTIONAL MATCH (s)-[:EXPERIENCED_FLOOD]->(event:FloodEvent)
OPTIONAL MATCH (s)-[:ASSOCIATED_FLOOD_AREA]->(area:FloodArea)
OPTIONAL MATCH (s)-[:UPSTREAM_OF]->(down:RiverStation)
OPTIONAL MATCH (up:RiverStation)-[:UPSTREAM_OF]->(s)
RETURN s.station_id AS station_id, s.station_name AS station_name,
       river.river_name AS river_name, loc.location_name AS location_name,
       collect(DISTINCT {station_id: other.station_id,
                         distance_km: near.distance_km}) AS nearby_stations,
       collect(DISTINCT event.event_id) AS flood_event_ids,
       collect(DISTINCT area.flood_area_id) AS flood_area_ids,
       down.station_id AS downstream_station_id,
       up.station_id AS upstream_station_id
LIMIT $limit;
