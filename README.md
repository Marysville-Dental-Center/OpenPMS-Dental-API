# OpenPMS-Dental-API

The specification of an HTTP API for [Open PMS - Dental](https://github.com/Marysville-Dental-Center/OpenPMS-Dental):
one API in front of the practice management database for the Open PMS client and every other program that
needs the practice's data, published so anyone can implement it.

Status: the design, [docs/proposal.md](docs/proposal.md), was accepted on 2026-11-28; decisions are in
[docs/decisions.md](docs/decisions.md). The OpenAPI 3.1 files come next, in `openapi/`.

## Local to the practice

The OpenPMS API is **local to the practice.** It runs on the practice's own server, on the practice's own
network, next to its database, and serves the practice's own programs. It is never a hosted or cloud
service, never on the internet, and nothing in it depends on a vendor's servers to work: no license checks,
no telemetry, no remote control, nothing that phones home. When the internet is down, everything that does
not itself need an outside party keeps working. The only outside connections are the ones the practice
chooses, made from inside on its behalf with its own accounts (a payer, a phone or texting provider), and
each is off until the practice turns it on.

Licensed under the GNU GPL v3 ([LICENSE](LICENSE)).
