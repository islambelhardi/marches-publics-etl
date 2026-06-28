{{ config(materialized='table', partition_by='notification_year') }}

-- FR-TR-04: Supplier ranking per (year). Aggregates contracts by supplier,
-- counts distinct buyers and CPV sections, then ranks by total amount.

with contracts as (
    select
        contract_id,
        supplier_siret,
        supplier_legal_name,
        supplier_naf_code,
        supplier_naf_section,
        supplier_naf_section_label,
        supplier_region_code,
        amount_eur,
        cpv_section_prefix,
        buyer_siret,
        notification_year
    from {{ ref('mart_contracts') }}
    where supplier_siret is not null
      and amount_eur is not null
      and amount_eur > 0
),

aggregated as (
    select
        notification_year,
        supplier_siret,
        any_value(supplier_legal_name)               as supplier_legal_name,
        any_value(supplier_naf_code)                 as supplier_naf_code,
        any_value(supplier_naf_section)              as supplier_naf_section,
        any_value(supplier_naf_section_label)        as supplier_naf_section_label,
        any_value(supplier_region_code)              as supplier_region_code,
        sum(amount_eur)                              as total_amount_eur,
        count(*)                                     as contract_count,
        count(distinct buyer_siret)                  as distinct_buyer_count,
        count(distinct cpv_section_prefix)           as distinct_cpv_section_count
    from contracts
    group by notification_year, supplier_siret
)

select
    notification_year,
    supplier_siret,
    supplier_legal_name,
    supplier_naf_code,
    supplier_naf_section,
    supplier_naf_section_label,
    supplier_region_code,
    total_amount_eur,
    contract_count,
    distinct_buyer_count,
    distinct_cpv_section_count,
    -- Rank suppliers by total amount within each year (1 = largest).
    dense_rank() over (
        partition by notification_year
        order by total_amount_eur desc
    ) as amount_rank,
    -- Share of total awarded value in the supplier's year.
    total_amount_eur / nullif(sum(total_amount_eur) over (partition by notification_year), 0)
        as year_share
from aggregated