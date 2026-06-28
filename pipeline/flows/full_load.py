"""Full-load Prefect flow: extract → validate → load raw → enrich SIRENE.

Phase 2 splits the work into:
1. Extract DECP records into raw.contracts (Phase 1 path).
2. Enrich unique SIRETs via SIRENE (skipped if no INSEE token).
3. Ingest the SIRENE SQLite cache into raw.sirene_responses.
4. dbt run builds stg_contracts, stg_suppliers, stg_buyers (Phase 2.6).
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import date
from pathlib import Path

from prefect import flow, task

from pipeline.config import get_settings
from pipeline.extract.sirene import enrich_siretes, sirene_session
from pipeline.flows._dbt import dbt_run_and_parse
from pipeline.load.duckdb_io import (
    bulk_insert,
    create_raw_schema,
    create_sirene_schema,
    get_connection,
    ingest_sirene_cache,
    validate_record,
)
from pipeline.logging import configure_logging, get_logger
from pipeline.observability import (
    create_observability_schema,
    finish_run,
    log_quality_issues,
    start_run,
)
from pipeline.sources import build_source

logger = get_logger("full_load")
FLOW_NAME = "marches-publics-full-load"


@task(name="extract-validate-load")
def extract_validate_load(
    *,
    since: date | None = None,
    until: date | None = None,
    run_id: str | None = None,
) -> dict:
    """Pull all contracts from the configured DataSource, validate, and load.

    Returns a stats dict with counts and timings.
    """
    settings = get_settings()
    run_id = run_id or str(uuid.uuid4())

    source = build_source(settings)
    logger.info(
        "extracting",
        source=source.name(),
        since=str(since) if since else None,
        until=str(until) if until else None,
        run_id=run_id,
    )

    conn = get_connection(settings.duckdb_path)
    try:
        create_raw_schema(conn)
        create_sirene_schema(conn)
        create_observability_schema(conn)
        start_run(conn, run_id=run_id, flow_name=FLOW_NAME)

        total_in = 0
        total_out = 0
        total_siret_invalid = 0
        total_cpv_normalized = 0
        total_amount_normalized = 0
        total_date_substituted = 0
        total_quality_issues = 0
        all_sirets: set[str] = set()
        error_count = 0

        try:
            for batch in source.contracts(since=since, until=until, batch_size=2_000):
                total_in += len(batch)
                rows = [validate_record(r, run_id=run_id) for r in batch]
                total_out += bulk_insert(conn, rows, run_id=run_id)
                total_siret_invalid += sum(1 for r in rows if not r["primary_supplier_valid"])
                total_cpv_normalized += sum(1 for r in rows if r["cpv_reason"] == "cpv_normalized")
                total_amount_normalized += sum(
                    1 for r in rows if r["montant_reason"] == "cents_converted"
                )
                total_date_substituted += sum(1 for r in rows if r["date_substituted"])
                total_quality_issues += log_quality_issues(conn, rows, run_id=run_id)

                # Collect unique SIRETs for SIRENE enrichment.
                for raw in batch:
                    all_sirets.add(raw.acheteur_id) if raw.acheteur_id else None
                    all_sirets.update(raw.titulaires)
                logger.info(
                    "batch_loaded",
                    batch_size=len(batch),
                    cumulative=total_in,
                    run_id=run_id,
                )
        except Exception as exc:
            error_count += 1
            finish_run(
                conn,
                run_id=run_id,
                records_in=total_in,
                records_out=total_out,
                error_count=error_count,
                status="failed",
            )
            conn.commit()
            raise exc

        conn.commit()

        # SIRENE enrichment (skipped if no token configured).
        sirene_stats = asyncio.run(_enrich_siretes(all_sirets, settings))
        ingested = ingest_sirene_cache(conn, settings.sirene_cache_path)
        conn.commit()

        finish_run(
            conn,
            run_id=run_id,
            records_in=total_in,
            records_out=total_out,
            error_count=error_count,
            status="success",
        )
        conn.commit()
    finally:
        conn.close()

    stats = {
        "run_id": run_id,
        "source": source.name(),
        "records_in": total_in,
        "records_out": total_out,
        "siret_invalid": total_siret_invalid,
        "cpv_normalized": total_cpv_normalized,
        "amount_normalized": total_amount_normalized,
        "date_substituted": total_date_substituted,
        "quality_issues_logged": total_quality_issues,
        "unique_sirets": len(all_sirets),
        "sirene_lookups": sirene_stats["looked_up"],
        "sirene_cache_hits": sirene_stats["cache_hits"],
        "sirene_ingested": ingested,
    }
    logger.info("full_load_complete", **stats)
    return stats


async def _enrich_siretes(
    sirets: set[str],
    settings,
) -> dict[str, int]:
    """Look up SIRETs via SIRENE. Skipped when no token configured.

    Returns stats: looked_up (cache misses requiring API call), cache_hits
    (served from cache without an HTTP request).
    """
    if not settings.insee_api_token:
        logger.warning(
            "sirene_skipped",
            reason="no INSEE_API_TOKEN configured; buyer/supplier names will fall back to 'Inconnu (SIRET)'",
        )
        return {"looked_up": 0, "cache_hits": 0}

    from pipeline.extract.sirene import SireneCache

    cache = SireneCache(settings.sirene_cache_path)
    cache_hits = 0
    to_fetch: list[str] = []
    for s in sirets:
        cleaned = (s or "").strip()
        if len(cleaned) != 14 or not cleaned.isdigit():
            continue
        if cache.get(cleaned) is not None:
            cache_hits += 1
        else:
            to_fetch.append(cleaned)

    looked_up = 0
    try:
        if to_fetch:
            logger.info("sirene_enriching", to_fetch=len(to_fetch), cache_hits=cache_hits)
            async with sirene_session(
                settings.insee_api_token, settings.sirene_cache_path
            ) as client:
                if client is not None:
                    await enrich_siretes(client, to_fetch, concurrency=5)
                    looked_up = len(to_fetch)
    finally:
        cache.close()

    return {"looked_up": looked_up, "cache_hits": cache_hits}


@flow(name="marches-publics-full-load")
def full_load_flow(*, run_dbt: bool = True) -> dict:
    """End-to-end full load flow.

    Args:
        run_dbt: When True (default), rebuild the dbt staging + mart models
            and persist dbt_run_results lineage rows (FR-6.3). Set False for
            unit-testing the extract-validate-load task in isolation.
    """
    configure_logging(level=get_settings().log_level)
    settings = get_settings()
    settings.duckdb_path.parent.mkdir(parents=True, exist_ok=True)
    Path(settings.duckdb_path.parent).mkdir(parents=True, exist_ok=True)
    stats = extract_validate_load()
    if run_dbt:
        dbt_stats = dbt_run_and_parse(run_id=stats["run_id"])
        stats["dbt"] = dbt_stats
    return stats


if __name__ == "__main__":
    full_load_flow()
