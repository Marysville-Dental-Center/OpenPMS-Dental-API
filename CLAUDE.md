# OpenPMS-Dental-API: working notes for Claude

The public specification of an HTTP API for Open PMS - Dental (`../OpenPMS-Dental`), licensed AGPL v3 or later (owner, 2026-12-05).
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
with the change; CI fails on stale generated files. Within `v1`, changes are additive only. The exception
(owner, 2027-01-01): an operation that no client uses may be removed in a new server version, with the owner's yes.
Its address then answers that it was removed.

## Hard rules

- **Local to the practice: everything local.** The API runs on the practice's own server and network,
  serves only the practice's own programs, and is never hosted, cloud-based or on the internet. Nothing in
  the specification may require a vendor's servers, a license check, telemetry or any call home; every
  outside connection (a payer, a phone or texting provider) is made from inside, with the practice's own
  account, and is off until the practice turns it on. Don't specify anything that would only work with an
  internet connection unless the feature is itself about an outside party.

- In the specification, write "a patient-facing application", "a payer", "a phone system": never one office's setup.
- The API is over Open PMS - Dental's database, which keeps Open Dental's schema. Describe resources from
  that schema and the OpenPMS-Dental code, not from guesses. It is not Open Dental's own REST API, which
  Open PMS - Dental does not ship.
- The implementation lives in a separate repository; keep this one to the specification and its docs.

<!-- BEGIN common rules: shared by every repository of the organization and maintained centrally; do not edit between these markers -->

## Common rules (every repository)

These are the organization's standing rules, the same in every repository; this repository's own rules are
above. Where the two differ, the repository's own rule wins.

### Working
- **Read first:** this file, the README and the design documents the README points to. A standing rule is
  added only when the owner makes one.
- **Ask the owner about what is theirs to decide** (owner, 2026-12-13): a product or design choice the
  documents leave open, a release, anything that publishes, deletes or reaches production. For routine,
  reversible steps, make the reasonable choice and say what you assumed.
- **Automate as much as possible; minimize staff tasks.** Software finishes its own work; a staff task is
  created only where a person must decide or act.
- **Know before the visit** (owner, 2026-12-20). Learn all that can be known before a patient's visit (coverage, the
  payer's history and limits, what the patient will owe) and put it in front of staff, ready to act on, so the
  practice can tell patients and parents up front and prevent write-offs.
- **Names where staff look, IDs where Claude reads** (owner, 2026-12-20). Text staff see directly (screens, tasks,
  alerts, Workflow, messages, printouts for staff) names a record as they know it (patient, date, code and tooth,
  carrier, amount), or carries a record reference that is named when read; IDs are too opaque for staff, and a number
  stays only where staff type or search it. Records read mostly by Claude or by tools (the audit trail, logs) store IDs
  and may show them; they need not be named on display, and never store a patient's name. Working text already stored
  was rewritten once; records of what happened stay as written.
- **Everything local.** Systems run on the practice's own servers and network and depend on no vendor's
  servers to work; nothing phones home; every outside integration is off until the practice turns it on.
- **One authoritative home for each kind of data**, and one writer per table; other systems go through it.
- **Each component has one function** (owner, 2026-11-29): keep the separation of concerns. A program, site or
  service does its own job only; a feature goes into the component whose job it is, not the one that is handy.
- **New areas go through the OpenPMS API; existing areas move to it whole** (owner, 2026-11-30 and 2026-12-10). A
  whole new area of the business (equipment maintenance, for example) reads and writes through the API from the start.
  An addition to an existing area follows that area's path: an area still served from the practice database (claims
  today) keeps its additions there, so no area is ever split between the two, and it moves to the API as a whole, in
  one release.
- **A move keeps the program's logic** (owner, 2026-12-12). When logic moves from the Open PMS program into the API
  (or another component), it behaves exactly as the program did. The only differences allowed are bugs in the program
  that the move fixes, each recorded as a deviation in the area's design document. Before such a move is released,
  it is reviewed against the program's code, step by step; every difference found is either fixed or documented
  as a bug fix the owner accepts.
- **Behaviour values are settings, edited in Open PMS** (owner, 2026-11-29): a value that shapes how the practice runs
  (hours, quiet hours, windows, delays, thresholds, limits staff may want to change) is never a constant in code. It
  becomes a setting, with today's value as its default, changed in the Open PMS program's setup and kept by the
  component that owns it (a service's own setting through that service's API; the program's in its preferences).
- **Decisions** are recorded with the date and the owner's words; one that supersedes another updates the
  older document in the same piece of work.
- **A standing rule the owner gives goes into the repositories** (owner, 2026-11-28): into this common section
  (Architecture `claude-common/`, synced to every CLAUDE.md) when it holds everywhere, else into the repository's
  own CLAUDE.md; an assistant's memory may point to it but is never the only record. CLAUDE.md states rules in
  its own words with the date; the owner's words go in the repository's decision record, not here.
- **Spend tokens carefully** (owner, 2026-11-28). Subagents are fine for work that is large and splits into
  independent pieces; plan the split first so each agent gets a substantial piece (a repository, a subsystem).
  Never one agent per file or per finding, and no panels of verifiers repeating the same check.
- **Tests clean up after themselves** (owner, 2026-12-12). Whatever a test makes (a database, a database account, a
  file, a process) is removed when that test ends, whether it passed or failed, by the test's own harness. A sweep
  after the run, or an hourly one, only catches what a killed run left; it is never the cleanup.
- **Periodic work catches up after downtime** (owner, 2026-12-13). A scheduled or periodic task whose time came while
  its server or service was down does what it missed when it is back: every missed run's work is done (once each,
  never twice), not skipped until the next scheduled time. Work tied to a date (a period's charge, a day's report)
  is done for each missed date; work whose moment has passed and no longer means anything (a reminder for a visit
  already over) is recorded as missed, not sent late.

### Identity and permissions
- **People sign in to their client, never to the API**, and no password ever reaches the API. A client
  the practice registered to authenticate its users tells the API whom it signed in; the API trusts the
  client's certificate. One thing made from a password may be sent (owner, 2026-12-23): the salted hash of an
  Open PMS user's new password, only for the API to store it; the API accepts it from nobody as a sign-in.
  Signing in with a domain (Active Directory) account stays, beside the program's own password.
- **Permissions are Open PMS's own model**, kept only in the practice database and granted in the program by
  its administrator. The API checks them on every request; a client only hides what a user cannot do.

### Security
- **No security by obscurity** (owner, 2026-11-28). Security rests only on what
  still holds when an attacker knows exactly how the system works: authentication, authorization checked on the
  server, encryption and signatures whose keys are kept in the key store, and database permissions. Never on a
  secret algorithm or format, a key, salt or password in the source code, an unkeyed hash presented as tamper
  protection, an address or port nobody is told about, or a control that is only hidden. A random credential
  kept secret (a token, a key in the key store) is not obscurity. Code that relies on obscurity today is listed
  and removed over time; none is added.

### Git
- **Work directly on the default branch.** No feature branches and no pull requests, however long the work
  takes. Release branches and tags follow the repository's own release rules.
- **When a piece of work is finished, commit and push it**, after its build and tests pass. Commit only your
  own files: other sessions may have uncommitted work in the same tree; never touch theirs to make a build
  pass (build a clean copy instead).
- A change that spans repositories names the related commits in each commit message.
- Keep each file's line endings and byte-order mark as they are; never run `sed -i` on tracked files that
  have CRLF or a BOM.

### Docs
- **Docs always reflect the current state.** A change that alters behaviour, setup, versions, paths or status
  updates every document that describes it in the same commit; no document describes something that is no
  longer true.
- **Links must be valid**; where the repository has a link checker, it must pass.

### Secrets and patient data
- **No secrets in any repository:** no passwords, keys, tokens, private keys or certificates' keys. Point to
  where they are kept. A secret found in a repository is changed, not just deleted: it stays in git history.
- **Never read production secrets files, and never ask for credentials in chat.** Steps that need secrets
  are scripts the owner runs.
- **Patient data never goes into a repository, a log, a URL or chat.** Logs, URL paths and error messages
  carry IDs only, never names, phone numbers, birth dates, message bodies or notes. Database error messages
  can quote values: never pass them through. An API answer's record names (`RecordReference.Name` on alerts,
  run items and refusals; owner, 2026-12-19) are answer data beside the message, not part of it: the message
  text keeps IDs only, and a name is never logged or stored with the text.
- **Synthetic data only** in tests, examples and screenshots: fictional patients, 555-01xx phone numbers,
  example.com addresses.

## Common rules (public repositories)

This repository is **public**. These rules are the same in every public repository of the organization.

- **Practice-neutral.** No practice, person, server, host, address or developer-path names in tracked files,
  and nothing about a particular office: its status or plans, and what it runs, even unnamed (its other
  programs, devices, vendors, payers, integrations). Write for any practice. Office material belongs in the
  organization's private repositories.
- **Check before every push:** search the change for office names, hosts and office systems.
- **Open all the way down:** every shipped file has published source, every dependency's licence is
  compatible with this repository's licence, and nothing is decompiled.
- **GitHub Actions may run** this repository's checks (public repositories only).
- Decisions recorded here are written for any practice; the office's own reasons stay in its private
  repositories.
- **No importers for a practice's reference data** (owner, 2026-12-07). Lists a practice loads into its database
  (procedure codes, fee schedules, carriers, medications, prescription templates, forms, task lists) are kept by the
  practice as reviewed SQL and applied as data steps, outside the product. No feature imports them from a file, a
  download or a list built into the code; features read them from the database. Importers inherited from Open
  Dental are not extended, and an added one is removed.

<!-- END common rules -->
