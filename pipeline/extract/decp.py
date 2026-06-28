"""DECP record parser.

Reconciles the actual JSON schema (observed in `decp-2026-06.json`) with the
field names used in the requirements document:

- `codeCPV` (often hyphenated like "90500000-2")  → `code_cpv` (raw, hyphenated)
- `acheteur.id` only (no `nom` field)            → `acheteur_id`
- `titulaires[].titulaire.id` (nested)           → `titulaires` (flat list)
- `procedure` is plain French text               → `procedure_raw`
- `lieuExecution.code` + `typeCode`              → `lieu_code`, `lieu_type_code`

The parser is intentionally **tolerant of missing/malformed fields** — it never
raises on individual record problems. Downstream validators handle field-level
quality issues.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any


@dataclass(frozen=True)
class RawContract:
    """Vendor-neutral normalized contract record.

    Every downstream component consumes this — never a raw dict. The `raw`
    field carries the original JSON for audit.
    """

    contract_id: str
    objet: str | None = None
    montant: float | None = None
    date_notification: date | None = None
    date_publication: date | None = None
    acheteur_id: str | None = None
    titulaires: list[str] = field(default_factory=list)
    code_cpv: str | None = None  # raw, may include hyphen
    duree_mois: int | None = None
    procedure_raw: str | None = None
    forme_prix: str | None = None
    lieu_code: str | None = None
    lieu_type_code: str | None = None
    nature: str | None = None
    source: str | None = None
    id_accord_cadre: str | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    def primary_supplier_id(self) -> str | None:
        """First titulaire SIRET, or None if absent.

        The DECP schema allows multiple titulaires per contract. For ranking
        and anomaly logic, we treat the first listed as the "primary" supplier.
        """
        return self.titulaires[0] if self.titulaires else None


def parse_decp_record(raw: dict[str, Any]) -> RawContract:
    """Parse a single DECP JSON record into a `RawContract`.

    Accepts both `marche` and `contrat-concession` records, but concession
    records lack many fields and will produce a partially-populated RawContract.
    """
    acheteur = raw.get("acheteur") or {}
    lieu = raw.get("lieuExecution") or {}

    return RawContract(
        contract_id=str(raw.get("id")) if raw.get("id") is not None else "",
        objet=raw.get("objet"),
        montant=_to_float(raw.get("montant")),
        date_notification=_parse_date(raw.get("dateNotification")),
        date_publication=_parse_date(raw.get("datePublicationDonnees")),
        acheteur_id=_clean_id(acheteur.get("id")),
        titulaires=_extract_titulaires(raw.get("titulaires")),
        code_cpv=raw.get("codeCPV"),
        duree_mois=_to_int(raw.get("dureeMois")),
        procedure_raw=raw.get("procedure"),
        forme_prix=raw.get("formePrix"),
        lieu_code=_clean_id(lieu.get("code")),
        lieu_type_code=lieu.get("typeCode"),
        nature=raw.get("nature"),
        source=raw.get("source"),
        id_accord_cadre=raw.get("idAccordCadre"),
        raw=dict(raw),
    )


def _extract_titulaires(value: Any) -> list[str]:
    """Pull SIRET-like ids out of a `titulaires` list.

    Real shape observed: `[{titulaire: {typeIdentifiant, id}}]`. We also accept
    the flat shape `[{id, denominationSociale}]` for forward-compatibility with
    other publishers.
    """
    if not isinstance(value, list):
        return []
    ids: list[str] = []
    for entry in value:
        if not isinstance(entry, dict):
            continue
        inner = entry.get("titulaire")
        if isinstance(inner, dict):
            # Prefer SIRET-typed entries; otherwise still capture the id.
            siret = inner.get("id")
            if isinstance(siret, str) and siret.strip():
                ids.append(siret.strip())
        elif isinstance(entry.get("id"), str) and entry["id"].strip():
            ids.append(entry["id"].strip())
    return ids


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _parse_date(value: Any) -> date | None:
    if not isinstance(value, str):
        return None
    from datetime import datetime

    s = value.strip()
    if not s:
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        return None


def _clean_id(value: Any) -> str | None:
    if value is None:
        return None
    s = str(value).strip()
    return s if s else None
