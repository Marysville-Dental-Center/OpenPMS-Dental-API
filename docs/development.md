# Changing the specification

How the files are written stands in [style.md](style.md), why something is as it is in [decisions.md](decisions.md).

## Repository layout

| Path | What |
|---|---|
| `openapi/openapi.yaml` | The root: info, servers, security, the order of the parts |
| `openapi/common.yaml` | Shared components: errors, paging, `If-Match`, `Idempotency-Key`, signatures, security schemes |
| `openapi/<part>.yaml` | One file per part, written by hand |
| `openapi/reports/` | The catalogue of reports, one file each: what a report takes and answers |
| `openapi/core.gen.yaml` | PMS core, **generated** from `tools/catalog/` and the Open PMS - Dental table classes |
| `tools/catalog/` | The PMS core catalog: each resource's table, operations, filters, actions and permissions; `_excluded-*.yaml` lists the tables left out and why; `preferences/` is the program's list of its preferences, copied unchanged, with what it cannot say |
| `tools/` | `gen_core.py`, `bundle.py`, `check.py`, `coverage.py`, `gen_docs.py`, `preferences.py`; `kept-tables.yaml` has the tables that the program has no class for any more |
| `dist/openapi.yaml` | The bundle (generated) |
| `docs/reference/` | The reference (generated) |

## Working on it

The core is generated from the Open PMS - Dental source, its newest `main`, cloned next to this repository
(`../OpenPMS-Dental`, or `--opms <path>`). Python 3 with PyYAML; the versions that the workflow uses, with the validator
it runs (`openapi-spec-validator dist/openapi.yaml`): `python3 -m pip install pyyaml==6.0.2 openapi-spec-validator==0.7.1`.

```sh
python3 tools/gen_core.py                         # PMS core from the catalog and the table classes
python3 tools/bundle.py                           # dist/openapi.yaml
python3 tools/check.py                            # the house rules (docs/style.md)
python3 tools/coverage.py --markdown docs/coverage.md
python3 tools/gen_docs.py                         # docs/reference/
```

Every push runs the same in GitHub Actions, plus OpenAPI 3.1 validation, Spectral, and a breaking-change
check against `main` (`.github/workflows/spec.yml`). Within `v1`, changes are additive only ([style](style.md)).

Examples use synthetic data only, and the specification names no practice, vendor or payer: it is written
for any practice.
