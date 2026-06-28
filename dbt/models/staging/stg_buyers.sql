{{ config(materialized='view') }}

-- One row per unique buyer SIRET (acheteur.id) in raw.contracts.
-- Reuses the SIRENE enrichment already populated for stg_suppliers.

with distinct_buyers as (
    select distinct acheteur_id as buyer_siret
    from {{ source('raw', 'contracts') }}
    where acheteur_id is not null
),

sirene as (
    select * from {{ source('raw', 'sirene_responses') }}
)

select
    b.buyer_siret,
    coalesce(sr.legal_name, 'Inconnu (' || b.buyer_siret || ')')   as buyer_name,
    sr.naf_code                                                    as naf_code,
    case
        when sr.naf_code is null then null
        else upper(substr(regexp_replace(sr.naf_code, '[^A-Za-z]', ''), 1, 1))
    end                                                             as naf_section,
    sr.legal_form_code                                             as legal_form_code,
    sr.employee_bracket                                            as employee_bracket,
    sr.creation_date                                               as creation_date,
    sr.is_active                                                   as is_active,
    sr.department_code                                             as department_code,
    sr.region_code                                                 as region_code,
    sr.status                                                      as sirene_status,
    case when sr.siret is not null then true else false end        as has_sirene_data,
    current_timestamp                                              as dbt_loaded_at
from distinct_buyers b
left join sirene sr on b.buyer_siret = sr.siret