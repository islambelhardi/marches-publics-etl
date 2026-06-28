{{ config(materialized='view') }}

-- One row per unique SIRET that appears as a titulaire in raw.contracts.
-- Falls back to `Inconnu (SIRET)` when SIRENE lookup failed (status != 'ok').

with all_sirets as (
    select distinct unnest(titulaires) as siret
    from {{ source('raw', 'contracts') }}
    where titulaires is not null
),

sirene as (
    select * from {{ source('raw', 'sirene_responses') }}
)

select
    s.siret,
    coalesce(sr.legal_name, 'Inconnu (' || s.siret || ')')         as legal_name,
    sr.naf_code,
    -- The NAF section is the first character of the NAF code (e.g. '62.02A' -> '6' -> 'M').
    case
        when sr.naf_code is null then null
        else upper(substr(regexp_replace(sr.naf_code, '[^A-Za-z]', ''), 1, 1))
    end                                                           as naf_section,
    sr.legal_form_code,
    sr.employee_bracket,
    sr.creation_date,
    sr.is_active,
    sr.department_code                                            as address_department_code,
    sr.region_code                                                as address_region_code,
    sr.status                                                     as sirene_status,
    case when sr.siret is not null then true else false end        as has_sirene_data,
    current_timestamp                                             as dbt_loaded_at
from all_sirets s
left join sirene sr on s.siret = sr.siret