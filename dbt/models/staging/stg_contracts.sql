{{ config(materialized='view') }}

with src as (
    select * from {{ source('raw', 'contracts') }}
),

dedup as (
    -- FR-LO-01: dedup on contract_id; keep most-recent ingested_at.
    select
        contract_id,
        ingested_at,
        row_number() over (
            partition by contract_id
            order by ingested_at desc
        ) as rn
    from src
),

renamed as (
    select
        c.contract_id,
        c.objet,
        c.acheteur_id                                          as buyer_siret,
        c.primary_supplier_siret                               as supplier_siret,
        coalesce(c.montant_normalized, c.montant)               as amount_eur,
        c.montant_reason,
        c.duree_mois                                           as duration_months,
        c.date_notification                                    as notification_date,
        c.date_publication                                     as publication_date,
        c.date_substituted,
        c.date_reason,
        c.cpv_code,
        c.cpv_reason,
        c.procedure_raw,
        c.forme_prix,
        c.lieu_code                                            as execution_location_code,
        c.lieu_type_code                                       as execution_location_type,
        c.nature,
        c.source                                               as publisher,
        c.id_accord_cadre                                      as framework_agreement_id,
        c.primary_supplier_valid                               as is_supplier_siret_valid,
        c.primary_supplier_reason                              as supplier_siret_reason,
        extract(year from c.date_notification)                 as notification_year,
        extract(month from c.date_notification)                as notification_month,
        current_timestamp                                      as dbt_loaded_at
    from src c
    inner join dedup d using (contract_id)
    where d.rn = 1
)

select * from renamed