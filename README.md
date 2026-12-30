# OpenPMS-Dental-API

The specification of the **OpenPMS API**: one HTTP API in front of an
[Open PMS - Dental](https://github.com/Marysville-Dental-Center/OpenPMS-Dental) practice's database, for the
Open PMS client and every other program that needs the practice's data: patient-facing applications, shared
devices in the office, imaging programs, a CRM, a clearinghouse and other integrations. It is published so
anyone can implement it, and so the open-source Open PMS client can rely on it.

This repository holds the **specification only**: OpenAPI 3.1 files, the tools that build and check them,
and their documentation. Implementations live elsewhere.

## Local to the practice

The OpenPMS API is **local to the practice.** It runs on the practice's own server, on the practice's own
network, next to its database, and serves the practice's own programs. It is never a hosted or cloud
service, never on the internet, and nothing in it depends on a vendor's servers to work: no license checks,
no telemetry, no remote control, nothing that phones home. When the internet is down, everything that does
not itself need an outside party keeps working. The only outside connections are the ones the practice
chooses, made from inside on its behalf with its own accounts (a payer, a phone or texting provider), and
each is off until the practice turns it on.

## Status

**Version 1.0, first complete draft** (2026-11-28). The design was accepted on 2026-11-28
([proposal](docs/proposal.md), [decisions](docs/decisions.md)); the files validate as OpenAPI 3.1. It has grown
since by additions, and lost on 2026-12-29 what no release ever served ([decisions](docs/decisions.md)); the counts below are as of that day.

| | |
|---|---|
| Paths / operations | 1,893 / 2,543 |
| Schemas | 3,153 |
| Event types | 1,007 |
| Open PMS - Dental tables | 464: 349 served by PMS core, 113 left out with a reason, 2 not yet decided ([coverage](docs/coverage.md)) |

## What it covers

| Part | Paths | Operations | Serves |
|---|---:|---:|---|
| PMS core | 1,555 | 2,126 | The practice management data in Open Dental's shape: patients and families, appointments and schedules, insurance and claims, the ledger, procedures and treatment plans, clinical records, documents and sheets, tasks and notes, users and security, setup, EHR, and the rest of the program's tables |
| Scheduling | 37 | 50 | Booking rules as data, open times, bookings, requests staff confirm, the waitlist, one-time booking links |
| Forms | 10 | 17 | Which forms and consents are due, filling and signing them, archived signed PDFs |
| Patient | 26 | 32 | A patient's own self-service (under a patient token), and intake of new patients |
| Front desk | 25 | 30 | Shared devices and their short sessions, check-in, the day's schedule |
| Communication | 54 | 73 | Contacts and prospects, notes, the follow-up inbox, calls, recordings and voicemail, texts, email, fax, opt-outs, softphone settings |
| Clearinghouse | 32 | 36 | Claims and replies as X12, eligibility, routing electronic → fax → mail, payers, evidence |
| Workflow | 53 | 62 | Reminders, recalls, follow-ups and other scheduled work, configured from the client; runs with reasons; alerts staff see |
| Speech | 21 | 26 | Dictation jobs and the transcription queue, live phrases, structured drafts from transcripts (off until turned on), consent to record a conversation |
| Identity and audit | 25 | 32 | Certificate-bound sessions and tokens, permissions, the practice's security log |
| Analytics | 10 | 13 | Business metrics as defined measures (104 so far), with groupings and filters, the practice's target for a metric, and the patients behind a number as a separate, audited permission; never SQL |
| Reports | 6 | 6 | The practice's standard reports (70 so far) in one form: each with its choices, its tables, groups and sums, and a graph's numbers; a long one runs on, and its rows come in pages |
| Reference | 2 | 2 | The lists a client keeps in memory, in one answer |
| System | 36 | 37 | Health, capabilities, the event stream, the settings catalog, the program's releases, the state of the backups |

133 operations are **billing writes** (they change the ledger or insurance); see the proposal, section 8.

## The design in brief

- **Shape-compatible with Open Dental's published API:** its resource names, its field names (the database
  columns), its verbs and paging; but real JSON types and `null`, times with the practice's offset,
  structured errors, `ETag`/`If-Match`, idempotency keys and per-user identity.
- **One authoritative service per kind of data**; over time the Open PMS client moves onto it, area by area,
  through a new API mode, and stops writing the database itself.
- **Security:** every client has a certificate (mutual TLS); people get opaque, certificate-bound tokens;
  permissions are checked on the server for every request, with Open PMS's own permission model; every
  write and every read of patient data is audited. Credentials are never returned.
- **No arbitrary SQL**, anywhere.
- **Events:** a Server-Sent Events stream.
- **Partial implementations are fine:** `GET /capabilities` says which parts and resources a server has.

## Read it

| Document | For |
|---|---|
| [Guide](docs/guide.md) | Using the API: connecting, conventions, syncing, writing safely, errors, events, patterns by client |
| [Finding the right operation](docs/guide.md#finding-the-right-operation) | Four steps from what you want to the operation that does it |
| [The simple operations](docs/simple-operations.md) | List, get, create, update and delete, alike for every table |
| [Reference](docs/reference/README.md) | Every operation, parameter, schema, enum and event by subject, generated from the specification |
| [Proposal](docs/proposal.md) | The design and why |
| [Decisions](docs/decisions.md) | Every decision, dated (it wins where it and the proposal differ) |
| [Coverage](docs/coverage.md) | Which Open PMS - Dental tables the API serves, and why the rest are left out |
| [Style](docs/style.md) | How the specification files are written |

**For code generators:** [`dist/openapi.yaml`](dist/openapi.yaml) is the whole specification in one file.

## Repository layout

| Path | What |
|---|---|
| `openapi/openapi.yaml` | The root: info, servers, security, the order of the parts |
| `openapi/common.yaml` | Shared components: errors, paging, `If-Match`, `Idempotency-Key`, signatures, security schemes |
| `openapi/<part>.yaml` | One file per part, written by hand |
| `openapi/reports/` | The catalogue of reports, one file each: what a report takes and answers |
| `openapi/core.gen.yaml` | PMS core, **generated** from `tools/catalog/` and the Open PMS - Dental table classes |
| `tools/catalog/` | The PMS core catalog: each resource's table, operations, filters, actions and permissions; `_excluded-*.yaml` lists the tables left out and why; `preferences/` is the program's list of its preferences, copied unchanged, with what it cannot say |
| `tools/` | `gen_core.py`, `bundle.py`, `check.py`, `coverage.py`, `gen_docs.py`, `preferences.py` |
| `dist/openapi.yaml` | The bundle (generated) |
| `docs/reference/` | The reference (generated) |

## Working on it

The core is generated from the Open PMS - Dental source, cloned next to this repository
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
check against `main` (`.github/workflows/spec.yml`). Within `v1`, changes are additive only; what no release has served may still be taken out until the first whole release ([style](docs/style.md)).

Examples use synthetic data only, and the specification names no practice, vendor or payer: it is written
for any practice.

## License

GNU Affero General Public License, version 3 or (at your option) any later version ([LICENSE](LICENSE)), since 2026-12-05; GNU General Public License v3.0 only before. A changed version of the specification, or a service built on one that users reach over a network, must offer its users the source.
