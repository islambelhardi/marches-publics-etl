-- Singular test: notification_date must not be in the future.
select contract_id, notification_date
from {{ ref('stg_contracts') }}
where notification_date > current_date