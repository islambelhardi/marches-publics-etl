# Data Quality Report

_Generated at 2026-06-28 08:54 UTC_

## Pipeline runs

- Total runs: **1**
- Successful: **1**
- Failed: **0**
- Last run at: `2026-06-27 22:49:52.912163`
- Total records read: **53,229**
- Total records written: **53,229**
- Total errors: **0**

## Data quality issues per source

### DECP (`raw.contracts`)

- Affected contracts: **18,164**
- Total validation issues: **20,252**

| Field | Failure reason | Occurrences |
|---|---|---:|
| `cpv_code` | `cpv_normalized` | 18,242 |
| `primary_supplier_siret` | `wrong_length` | 862 |
| `primary_supplier_siret` | `luhn_failed` | 444 |
| `primary_supplier_siret` | `null` | 197 |
| `date_notification` | `future_date` | 113 |
| `montant_normalized` | `cents_converted` | 106 |
| `primary_supplier_siret` | `non_numeric` | 91 |
| `cpv_code` | `cpv_null` | 76 |
| `date_notification` | `substituted` | 76 |
| `date_notification` | `too_old` | 45 |

## Top 10 contracts with the most issues

| Contract ID | Issues |
|---|---:|
| `202601` | 23 |
| `2025S00003` | 21 |
| `2026001` | 20 |
| `2026S00001` | 20 |
| `20252025008BAT00` | 19 |
| `202602` | 17 |
| `2025S00002` | 16 |
| `2025S00001` | 16 |
| `202603` | 16 |
| `2025S00004` | 15 |

## Recent pipeline runs (last 10)

| Flow | Started | Finished | In | Out | Errors | Status |
|---|---|---|---:|---:|---:|---|
| `marches-publics-full-load` | 2026-06-27 22:22:35.707006 | 2026-06-27 22:49:52.912163 | 53,229 | 53,229 | 0 | **success** |

## Reproducibility

Regenerate this report at any time:

```bash
make dq-report      # or: python -m scripts.dq_report
```
