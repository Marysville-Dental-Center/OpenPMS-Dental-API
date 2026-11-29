# OpenPMS-Dental-API: working notes for Claude

The public specification of an HTTP API for Open PMS - Dental (`../OpenPMS-Dental`), licensed GPL v3.
The design is `docs/proposal.md`, accepted on 2026-11-28; `docs/decisions.md` records every decision and wins
where the two differ. The OpenAPI 3.1 files are in `openapi/`, one per part, spec-first; **read `docs/style.md`
before editing any of them.** PMS core (`openapi/core.gen.yaml`) is generated from `tools/catalog/` and the
Open PMS - Dental table classes: change the catalog and regenerate, never the generated file.

## Before every commit

```sh
python3 tools/gen_core.py && python3 tools/bundle.py && python3 tools/check.py   # zero errors
python3 tools/coverage.py --markdown docs/coverage.md && python3 tools/gen_docs.py
```
Commit the regenerated `openapi/core.gen.yaml`, `dist/openapi.yaml`, `docs/coverage.md` and `docs/reference/`
with the change; CI fails on stale generated files. Within `v1`, changes are additive only.

## Hard rules

- **Local to the practice: everything local.** The API runs on the practice's own server and network,
  serves only the practice's own programs, and is never hosted, cloud-based or on the internet. Nothing in
  the specification may require a vendor's servers, a license check, telemetry or any call home; every
  outside connection (a payer, a phone or texting provider) is made from inside, with the practice's own
  account, and is off until the practice turns it on. Don't specify anything that would only work with an
  internet connection unless the feature is itself about an outside party.

- **Public repository, practice-neutral.** No practice, person, server, host or developer-path names in
  tracked files, and nothing about a particular office's status or plans: the same rule as OpenPMS-Dental.
- **Don't describe what any office runs**, even without names: its other programs, devices, vendors,
  payers or integrations. Write for any office ("a patient-facing application", "a payer"), never from
  one office's setup.
- **Synthetic data only** in examples: fictional patients, 555-01xx phone numbers, example.com addresses.
- The API is over Open PMS - Dental's database, which keeps Open Dental's schema. Describe resources from
  that schema and the OpenPMS-Dental code, not from guesses. It is not Open Dental's own REST API, which
  Open PMS - Dental does not ship.
- The implementation lives in a separate repository; keep this one to the specification and its docs.

## Git

- **Work directly on `main`.** No feature branches and no pull requests, however long the work takes: commit to `main` and push it.
- **When a piece of work is finished, commit and push it** (after its build and tests pass). Commit only your own files: other
  sessions may have uncommitted work in the same tree.
