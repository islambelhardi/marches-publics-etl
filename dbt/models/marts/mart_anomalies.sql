{{ config(materialized='table', partition_by='notification_year') }}

-- FR-TR-06: Flag contracts matching any anomaly rule.
--
-- Flags (a contract can carry multiple):
--   new_supplier       -> supplier creation_date within 90 days of notification_date
--   round_amount       -> amount_eur divisible by 10 000 with no remainder
--   single_bid         -> procedure is MAPA and amount_eur > 90 000
--   ceased_supplier    -> supplier is_active = false
--   duration_outlier   -> duration_months > 120
--
-- Flags are stored as a VARCHAR[] column so a single row carries all hits.

with contracts as (
    select * from {{ ref('mart_contracts') }}
),

procedure_codes as (
    select
        procedure_raw,
        procedure_code
    from {{ source('seeds', 'procedure_taxonomy') }}
),

with_proc as (
    select
        c.*,
        p.procedure_code as procedure_code
    from contracts c
    left join procedure_codes p
      on c.procedure_raw = p.procedure_raw
),

flagged as (
    select
        contract_id,
        notification_year,
        notification_date,
        buyer_siret,
        buyer_name,
        supplier_siret,
        supplier_legal_name,
        amount_eur,
        duration_months,
        cpv_section_prefix,
        cpv_section_label,
        supplier_creation_date,
        supplier_is_active,
        procedure_raw,
        procedure_code,
        supplier_naf_section_label,

        -- Per-flag booleans (handy for filtering in the dashboard).
        (supplier_creation_date is not null
            and notification_date is not null
            and date_diff('day', supplier_creation_date, notification_date) between 0 and 90)
            as is_new_supplier,

        (amount_eur is not null and amount_eur > 0
            and (cast(amount_eur as bigint) % 10000) = 0)
            as is_round_amount,

        (procedure_code = 'MAPA' and amount_eur is not null and amount_eur > 90000)
            as is_single_bid,

        (supplier_is_active = false)
            as is_ceased_supplier,

        (duration_months is not null and duration_months > 120)
            as is_duration_outlier
    from with_proc
)

select
    *,
    -- Aggregate active flags into a single array column.
    array[
        case when is_new_supplier      then 'new_supplier'     end,
        case when is_round_amount      then 'round_amount'     end,
        case when is_single_bid        then 'single_bid'       end,
        case when is_ceased_supplier   then 'ceased_supplier'  end,
        case when is_duration_outlier  then 'duration_outlier' end
    ] as anomaly_flags
from flagged
where
    is_new_supplier
    or is_round_amount
    or is_single_bid
    or is_ceased_supplier
    or is_duration_outlier