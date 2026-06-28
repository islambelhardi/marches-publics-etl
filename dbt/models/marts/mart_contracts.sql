{{ config(materialized='table') }}

-- FR-TR-03: Joined mart that adds supplier + buyer enrichment and CPV/NAF labels.
-- Grain: one row per contract (same as stg_contracts).

with contracts as (
    select * from {{ ref('stg_contracts') }}
),

suppliers as (
    select
        siret                       as supplier_siret,
        legal_name                  as supplier_legal_name,
        naf_code                    as supplier_naf_code,
        naf_section                 as supplier_naf_section,
        creation_date               as supplier_creation_date,
        is_active                   as supplier_is_active,
        address_department_code     as supplier_department_code,
        address_region_code         as supplier_region_code,
        has_sirene_data             as supplier_has_sirene_data
    from {{ ref('stg_suppliers') }}
),

buyers as (
    select
        buyer_siret,
        buyer_name,
        naf_code                    as buyer_naf_code,
        naf_section                 as buyer_naf_section,
        department_code             as buyer_department_code,
        region_code                 as buyer_region_code,
        has_sirene_data             as buyer_has_sirene_data
    from {{ ref('stg_buyers') }}
),

-- CPV section = first 2 digits of the 8-digit code (e.g. '72' -> IT services).
cpv_section as (
    select
        cpv_section_prefix,
        cpv_section_label
    from {{ source('seeds', 'cpv_section_labels') }}
),

-- NAF section labels from the A..U mapping.
naf_labels as (
    select
        naf_section,
        naf_section_label
    from {{ source('seeds', 'naf_section_mapping') }}
),

joined as (
    select
        c.contract_id,
        c.notification_date,
        c.publication_date,
        c.notification_year,
        c.notification_month,
        c.amount_eur,
        c.duration_months,
        c.cpv_code,
        substr(c.cpv_code, 1, 2)                 as cpv_section_prefix,
        cpv.cpv_section_label                    as cpv_section_label,
        c.procedure_raw,
        c.lieu_code                              as execution_location_code,
        c.lieu_type_code                         as execution_location_type,
        c.publisher,
        c.id_accord_cadre                        as framework_agreement_id,
        c.is_supplier_siret_valid,
        c.supplier_siret_reason,
        c.date_substituted,
        c.date_reason,
        c.montant_reason,
        c.cpv_reason,

        -- Buyer enrichment
        b.buyer_siret,
        b.buyer_name,
        b.buyer_department_code,
        b.buyer_region_code,

        -- Supplier enrichment
        s.supplier_legal_name,
        s.supplier_naf_code,
        s.supplier_naf_section,
        naf.naf_section_label                    as supplier_naf_section_label,
        s.supplier_creation_date,
        s.supplier_is_active,
        s.supplier_department_code,
        s.supplier_region_code,

        -- Derived metrics
        case
            when c.notification_date is not null
                 and c.publication_date is not null
            then date_diff('day', c.notification_date, c.publication_date)
        end                                       as days_to_award
    from contracts c
    left join buyers     b on c.buyer_siret    = b.buyer_siret
    left join suppliers  s on c.supplier_siret = s.supplier_siret
    left join cpv_section cpv on substr(c.cpv_code, 1, 2) = cpv.cpv_section_prefix
    left join naf_labels naf on s.supplier_naf_section   = naf.naf_section
)

select * from joined