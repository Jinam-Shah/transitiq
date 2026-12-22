select
    stop_id,
    stop_name,
    parent_station,
    coalesce(parent_station, stop_id) as station_id,
    platform_name,
    stop_lat as lat,
    stop_lon as lon,
    location_type,
    wheelchair_boarding,
    municipality,
    vehicle_type,
    in_current_feed as in_current_gtfs
-- every stop of every GTFS feed ingested, so history at closed stops keeps its stop (D-030)
from {{ ref('stg_gtfs_stops_history') }}
