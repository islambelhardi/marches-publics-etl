-- Singular test: mart_hhi_by_sector.hhi must be within the theoretical [0, 10000] range.
select notification_year, cpv_section_prefix, hhi
from {{ ref('mart_hhi_by_sector') }}
where hhi < 0 or hhi > 10000