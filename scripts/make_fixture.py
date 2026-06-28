"""Generate tests/fixtures/decp_sample.json from the full DECP snapshot.

Produces a ~300-record stratified sample covering:
- Top publishers (megalis, data.gouv.fr_pes, data.gouv.fr_atexo, arnia)
- Random sample
- Records with hyphenated codeCPV (e.g. "90500000-2")
- Records with non-standard SIRETs (short, with letters)

Run once: python scripts/make_fixture.py
Output: tests/fixtures/decp_sample.json (~150 KB, safe to commit)
"""

from __future__ import annotations

import json
import random
from pathlib import Path

SRC = Path("decp-2026-06.json")
DST = Path("tests/fixtures/decp_sample.json")
DST.parent.mkdir(parents=True, exist_ok=True)

SEED = 42
SAMPLE_SIZE = 300


def is_non_standard_siret(siret: str) -> bool:
    """Detect SIRETs that aren't 14 digits."""
    cleaned = siret.strip().replace(" ", "")
    return not (cleaned.isdigit() and len(cleaned) == 14)


def main() -> None:
    if not SRC.exists():
        raise FileNotFoundError(f"Source file not found: {SRC}")

    print(f"Loading {SRC} ({SRC.stat().st_size / 1e6:.1f} MB)...")
    data = json.loads(SRC.read_text(encoding="utf-8"))
    marches = data["marches"]["marche"]
    concessions = data.get("marches", {}).get("contrat-concession", [])
    print(f"Found {len(marches)} marchés and {len(concessions)} concessions")

    rng = random.Random(SEED)

    # Stratum 1: 100 random records
    random_sample = rng.sample(marches, 100)

    # Stratum 2: 100 records with hyphenated codeCPV
    hyphenated = [r for r in marches if isinstance(r.get("codeCPV"), str) and "-" in r["codeCPV"]]
    print(f"Records with hyphenated codeCPV: {len(hyphenated)}")
    hyphenated_sample = rng.sample(hyphenated, min(100, len(hyphenated)))

    # Stratum 3: 50 records with non-standard SIRETs in titulaires
    def has_non_standard(record: dict) -> bool:
        tits = record.get("titulaires") or []
        for t in tits:
            inner = t.get("titulaire") if isinstance(t, dict) else None
            if inner and isinstance(inner.get("id"), str) and is_non_standard_siret(inner["id"]):
                return True
        return False

    weird = [r for r in marches if has_non_standard(r)]
    print(f"Records with non-standard SIRETs: {len(weird)}")
    weird_sample = rng.sample(weird, min(50, len(weird)))

    # Stratum 4: 50 records from the largest publishers (publisher diversity)
    by_source: dict[str, list[dict]] = {}
    for r in marches:
        src = r.get("source") or "unknown"
        by_source.setdefault(src, []).append(r)
    top_sources = sorted(by_source, key=lambda s: -len(by_source[s]))[:4]
    print(f"Top 4 publishers: {[(s, len(by_source[s])) for s in top_sources]}")
    diverse: list[dict] = []
    per_source = 50 // len(top_sources)
    for src in top_sources:
        diverse.extend(rng.sample(by_source[src], min(per_source, len(by_source[src]))))

    # Dedup while preserving order
    seen: set[str] = set()
    final: list[dict] = []
    for rec in random_sample + hyphenated_sample + weird_sample + diverse:
        cid = rec.get("id")
        if cid and cid not in seen:
            seen.add(cid)
            final.append(rec)

    # Trim to SAMPLE_SIZE
    if len(final) > SAMPLE_SIZE:
        final = rng.sample(final, SAMPLE_SIZE)

    # Always include at least one concession for shape coverage
    if concessions:
        final.append(concessions[0])

    out = {"marches": {"marche": final, "contrat-concession": concessions[:5]}}
    DST.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {len(final)} marché records + {len(concessions[:5])} concessions to {DST}")
    print(f"File size: {DST.stat().st_size / 1024:.1f} KB")


if __name__ == "__main__":
    main()
