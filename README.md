# OpenPMS-Dental-API

The specification of the **OpenPMS API**: one HTTP API in front of an [Open PMS - Dental](https://github.com/Marysville-Dental-Center/OpenPMS-Dental) practice's database, for the Open PMS client and every
other program that needs the practice's data. It is OpenAPI 3.1, published so that anyone can implement it or connect a program. No program is here, only the
description.

**Version 1, in use since January 1, 2027.** On that day came the first server for everybody, version 1.0.0, and Open PMS - Dental 1.0.4, which reads and
saves through the API and no longer opens the practice's database itself. From here on `v1` grows by additions only: nothing that is described is taken away
([style](docs/style.md), [decisions](docs/decisions.md)).

```mermaid
flowchart LR
  P["Open PMS for Windows"] --> A
  W["Web app<br/>being built"] --> A
  O["Patient-facing applications, shared devices,<br/>imaging programs, a CRM"] --> A
  A{{"OpenPMS API<br/>this specification"}} --> S["The practice's server"]
  S --> D[("The practice's<br/>database")]
```

It describes 2,548 operations on 1,897 paths: patients, appointments, insurance and claims, the ledger, the chart, documents, forms, communication, workflow,
reports and setup. [What it covers](docs/what-it-covers.md) has each part with its numbers, how much of it the server has, and the design in brief.

**Local to the practice.** The API runs on the practice's own server and network, and is never on the internet. Nothing in it needs a vendor's servers: no license
checks, no telemetry, nothing that phones home ([more](docs/proposal.md#local-to-the-practice)).

## Is it for you?

- **You want to connect a program:** begin with the [guide](docs/guide.md) and its [four steps to the right operation](docs/guide.md#finding-the-right-operation).
  Try it against the [server](https://github.com/Marysville-Dental-Center/OpenPMS-Dental-API-Service), with made-up patients.
- **You generate code:** [`dist/openapi.yaml`](dist/openapi.yaml) is the whole specification in one file.
- **You run a practice:** you need the [server](https://github.com/Marysville-Dental-Center/OpenPMS-Dental-API-Service/releases) and the [program](https://github.com/Marysville-Dental-Center/OpenPMS-Dental/releases), and nothing from here.

## The four repositories

| | |
|---|---|
| [OpenPMS-Dental](https://github.com/Marysville-Dental-Center/OpenPMS-Dental) | The program for Windows, and the database's tables |
| [OpenPMS-Dental-API-Service](https://github.com/Marysville-Dental-Center/OpenPMS-Dental-API-Service) | The practice's server: the one way to the database |
| **OpenPMS-Dental-API** | The specification that both follow |
| [OpenPMS-Dental-Web](https://github.com/Marysville-Dental-Center/OpenPMS-Dental-Web) | The web app, being built |

## Development

Python 3 with PyYAML, and the [program](https://github.com/Marysville-Dental-Center/OpenPMS-Dental) cloned next to this repository. What is where, and everything else: [docs/development.md](docs/development.md).

```sh
python3 tools/gen_core.py      # PMS core from the catalog and the table classes
python3 tools/bundle.py        # dist/openapi.yaml
python3 tools/check.py         # the house rules (docs/style.md)
```

Examples use synthetic data only, and the specification names no practice, vendor or payer: it is written for any practice.

Every push runs the same in GitHub Actions, plus OpenAPI 3.1 validation, Spectral, and a breaking-change
check against `main` (`.github/workflows/spec.yml`). Within `v1`, changes are additive only. Once, on January 1, 2027, 336 operations that no program used were taken out ([the list](tools/taken-out.tsv), reason `unused`; [guide](docs/guide.md), section 8).

## Documents

- [Guide](docs/guide.md): connecting, conventions, syncing, writing safely, errors, events, patterns by client
- [Reference](docs/reference/README.md): every operation, parameter, schema, enum and event by subject, generated from the specification
- [The simple operations](docs/simple-operations.md): list, get, create, update and delete, alike for every table
- [Coverage](docs/coverage.md): which Open PMS - Dental tables the API serves, and why the rest are left out
- [Decisions](docs/decisions.md), dated, and the [proposal](docs/proposal.md), the design and why (the decisions win where the two differ)

## License

GNU Affero General Public License, version 3 or (at your option) any later version ([LICENSE](LICENSE)), since 2026-12-05; GNU General Public License v3.0 only before. A changed version of the specification, or a service built on one that users reach over a network, must offer its users the source.
