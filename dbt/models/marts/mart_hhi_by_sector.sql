{{ config(materialized='table', partition_by='notification_year') }}

-- FR-TR-05: Herfindahl-Hirschman Index per CPV section + year.
--
-- HHI = SUM((supplier_share * 100)^2) where supplier_share is the
-- supplier's fraction of total value awarded in that CPV section + year.
--
-- Classification (per US DOJ):
--   HHI < 1500   -> 'competitive'
--   1500 <= HHI <= 2500 -> 'moderate'
--   HHI > 2500   -> 'concentrated'

with contracts as (
    select
        contract_id,
        notification_year,
        cpv_section_prefix,
        cpv_section_label,
        supplier_siret,
        amount_eur
    from {{ ref('mart_contracts') }}
    where cpv_section_prefix is not null
      and supplier_siret is not null
      and amount_eur is not null
      and amount_eur > 0
),

sector_totals as (
    select
        notification_year,
        cpv_section_prefix,
        any_value(cpv_section_label)        as cpv_section_label,
        sum(amount_eur)                     as sector_total_eur,
        count(distinct supplier_siret)       as distinct_supplier_count,
        count(*)                            as contract_count
    from contracts
    group by notification_year, cpv_section_prefix
),

supplier_shares as (
    select
        c.notification_year,
        c.cpv_section_prefix,
        c.supplier_siret,
        sum(c.amount_eur)                                                   as supplier_total_eur,
        sum(c.amount_eur) / nullif(t.sector_total_eur, 0)                   as supplier_share
    from contracts c
    join sector_totals t
      on c.notification_year    = t.notification_year
     and c.cpv_section_prefix   = t.cpv_section_prefix
    group by c.notification_year, c.cpv_section_prefix, c.supplier_siret, t.sector_total_eur
),

hhi_calc as (
    select
        notification_year,
        cpv_section_prefix,
        sum(pow(supplier_share * 100, 2))      as hhi
    from supplier_shares
    group by notification_year, cpv_section_prefix
)

select
    s.notification_year,
    s.cpv_section_prefix,
    s.cpv_section_label,
    s.distinct_supplier_count,
    s.contract_count,
    s.sector_total_eur,
    round(h.hhi, 2)                              as hhi,
    case
        when h.hhi < 1500 then 'competitive'
        when h.hhi <= 2500 then 'moderate'
        else 'concentrated'
    end                                          as concentration_class
from sector_totals s
join hhi_calc h
  on s.notification_year    = h.notification_year
 and s.cpv_section_prefix   = h.cpv_section_prefix