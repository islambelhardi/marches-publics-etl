-- Singular test: cpv_code must be 8 digits when present.
select contract_id, cpv_code, length(cpv_code) as len
from {{ ref('stg_contracts') }}
where cpv_code is not null and length(cpv_code) != 8