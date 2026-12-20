// 001_constraints_indexes.cypher
// Uniqueness constraints + lookup indexes. Generated to mirror
// knowledge_graph.cypher.constraint_statements(); keep the two in sync.
// Static artifact: not yet executed against a live Neo4j in this VM.

CREATE CONSTRAINT riverstation_station_id_unique IF NOT EXISTS FOR (n:RiverStation) REQUIRE n.station_id IS UNIQUE;
CREATE CONSTRAINT river_river_id_unique IF NOT EXISTS FOR (n:River) REQUIRE n.river_id IS UNIQUE;
CREATE CONSTRAINT location_location_id_unique IF NOT EXISTS FOR (n:Location) REQUIRE n.location_id IS UNIQUE;
CREATE CONSTRAINT floodarea_flood_area_id_unique IF NOT EXISTS FOR (n:FloodArea) REQUIRE n.flood_area_id IS UNIQUE;
CREATE CONSTRAINT floodevent_event_id_unique IF NOT EXISTS FOR (n:FloodEvent) REQUIRE n.event_id IS UNIQUE;
CREATE CONSTRAINT floodreport_report_id_unique IF NOT EXISTS FOR (n:FloodReport) REQUIRE n.report_id IS UNIQUE;
CREATE CONSTRAINT warninglevel_warning_level_id_unique IF NOT EXISTS FOR (n:WarningLevel) REQUIRE n.warning_level_id IS UNIQUE;
CREATE CONSTRAINT observedcondition_condition_id_unique IF NOT EXISTS FOR (n:ObservedCondition) REQUIRE n.condition_id IS UNIQUE;
CREATE INDEX observed_condition_observed_at IF NOT EXISTS FOR (n:ObservedCondition) ON (n.observed_at);
CREATE INDEX flood_event_started_at IF NOT EXISTS FOR (n:FloodEvent) ON (n.started_at);
CREATE INDEX flood_report_published_at IF NOT EXISTS FOR (n:FloodReport) ON (n.published_at);
CREATE INDEX location_name IF NOT EXISTS FOR (n:Location) ON (n.location_name);
CREATE INDEX river_station_name IF NOT EXISTS FOR (n:RiverStation) ON (n.station_name);
CREATE INDEX flood_area_name IF NOT EXISTS FOR (n:FloodArea) ON (n.flood_area_name);
