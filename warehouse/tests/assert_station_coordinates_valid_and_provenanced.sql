-- Coordinates: paired, in range, and provenanced -- or absent entirely.
select station_id, latitude, longitude
from {{ ref('stations') }}
where (latitude is null) <> (longitude is null)
   or latitude < -90 or latitude > 90
   or longitude < -180 or longitude > 180
   or (latitude is not null
       and (coordinate_source_id is null or coordinate_evidence is null))
