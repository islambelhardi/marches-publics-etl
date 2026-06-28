-- Singular test: amount_eur must be > 0 for stg_contracts.
select contract_id, amount_eur
from {{ ref('stg_contracts') }}
where amount_eur is not null and amount_eur <= 0