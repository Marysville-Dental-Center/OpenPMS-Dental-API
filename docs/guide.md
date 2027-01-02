# OpenPMS API guide

How to use the OpenPMS API: connecting, the conventions every endpoint follows, keeping data in sync,
writing safely, errors, events, and the patterns for each kind of client. Every operation and schema is in
the [reference](reference/README.md); the design and its reasons are in [proposal.md](proposal.md) and
[decisions.md](decisions.md).

## 1. What it is

One HTTP API in front of an Open PMS - Dental practice's database, for every program the practice runs: the
Open PMS client, a patient-facing application, shared devices in the office, imaging programs and other
integrations. It has these parts:

| Part | Paths | Serves |
|---|---|---|
| PMS core | `/patients`, `/appointments`, `/claims`, ... | The practice management data, in Open Dental's shape |
| Scheduling | `/scheduling/...` | Booking rules, open times, bookings, requests, the waitlist |
| Forms | `/forms/...` | Which forms are due, filling and signing them |
| Patient | `/patient/...` | A patient's own self-service, and intake of new patients |
| Front desk | `/frontdesk/...` | Shared devices, check-in, the day's schedule |
| Communication | `/comm/...` | Calls, voicemail, texts, email, fax, contacts, the follow-up inbox |
| Clearinghouse | `/clearinghouse/...` | Eligibility, claims, remittance, paper and fax claims |
| Workflow | `/workflow/...` | Reminders, follow-ups and other scheduled work; alerts when something fails |
| Speech | `/speech/...` | Dictation jobs, the transcription queue, live phrases, structured drafts, consent to record |
| Identity and audit | `/auth/...`, `/audit/...` | Sign-in, tokens, permissions; the practice's security log |
| Analytics | `/analytics/...` | Business metrics as defined measures |
| System | `/health`, `/capabilities`, `/events` | What the server implements, and change events |

An implementation may implement only some parts; `GET /capabilities` says which (section 8).

**Local to the practice.** The API runs on the practice's own server, on its own network. It is never on the
internet and depends on no vendor's servers. A patient-facing website that is on the internet reaches it as
one more internal client, over the practice network.

### Finding the right operation

There are many operations, but most are the same five for one table after another. So:

1. **Choose the subject** in the [reference](reference/README.md): patients, appointments, insurance, money and so on. A subject has a few areas, each with its page.
2. **Is it a whole window**, or a record with its rows? Take its read under "Window's reads" and its save under "Saves". One call reads all of it, and one call stores it with the checks and
   all that follows.
3. **Is it a row, or a list, of one table?** Take the table's [simple operations](simple-operations.md); [the tables](reference/tables.md) are listed with their filters. Where a table names
   what its rows are better saved with, write with that.
4. **Otherwise** look under "Other operations" of the subject's areas: single acts (confirm, send, move), searches and questions.

Nothing there? A list with a filter, or a window's read, usually has the answer already.

## 2. Connecting

Every request needs two things:

1. **A client certificate (mutual TLS).** Each workstation, server-side program, shared device and
   integration has its own certificate from the practice's certificate authority; it says which client is
   calling. Keep its private key in hardware where the platform offers it (a TPM-backed key on Windows and
   Linux, the platform keystore on mobile devices).
2. **A bearer token** for the person (or the program) acting, except on `GET /health`.

Base URL: `https://<server>/api/v1`.

### Staff

Staff never sign in to the API. They sign in to their client (the Open PMS program, a staff website), which
authenticates them by its own means (a directory account, the program's own sign-in, the workstation's
operating-system sign-in) and then opens a session for them, saying who and how. No password is ever
sent; only the salted hash of a new one is, to be stored (`setUserodPasswordHash`), and no hash signs anybody in:

```http
POST /api/v1/auth/sessions
Content-Type: application/json

{"Method": "Client", "UserName": "amy", "AuthMethod": "Directory"}
```

Only a client the practice registered to authenticate its users (`AuthenticatesUsers`) may do this: its
certificate is what the server trusts. **What the user may do** is the Open PMS permission model: user groups
and their permissions, kept in the practice database and managed in the program's security settings by its
administrator. The server checks them on every request, whichever client sends it. A group's permissions are kept
in two tables, one per numbering (Open Dental's in `grouppermission`, the program's own in `forkgrouppermission`),
and `/grouppermissions` serves both, keyed by `GroupPermKey`.

The answer carries an opaque access token, its expiry and a refresh token. Send the access token as
`Authorization: Bearer <token>`. Tokens are bound to the client certificate they were issued to (RFC 8705):
the same token from another machine is refused. The server looks every token up on every request, so
signing out (`POST /auth/sessions/SignOut`) or revoking a session (`DELETE /auth/sessions/{SessionNum}`) takes
effect at once. Refresh with `POST /auth/sessions/Refresh` before the access token expires; a refused refresh
says why (`code`) and, for a session that has ended, how (`EndedReason`: after `Idle` or `Expired` your client
may open a new session by itself, after the others the person signs in again). Mark what your client does on
its own (a timed refresh, a poll, renewing tokens, reopening the event stream) with `Openpms-Background: true`:
only unmarked requests count as activity, so an idle session still ends on time. A refresh that a person asked for is use of
the session, but no new opening of the patient: mark it `Openpms-Background: reread`.
`GET /auth/me` returns who you are and **the permissions the server will enforce**, so a client can hide what
a user cannot do; the server still checks every request.

### A patient-facing application

The application authenticates its patients itself (for example by an emailed sign-in link), then exchanges
its own service token for a token scoped to that patient (`POST /auth/token`, OAuth 2.0 token exchange,
RFC 8693). A patient token reaches only `/patient/...` and the data of that patient and the family members
they may act for; it can never reach another patient.

### A shared device in the office

The device enrolls once with a one-time code and gets its own certificate identity. On it, short sessions
open for a staff member (a PIN), a patient checking in (verified against today's appointments) or an employee
at the time clock, each with its own idle timeout and lockout (`/frontdesk/sessions`).

### A program acting on its own

An integration (an imaging program importing images, a scheduled export) gets a service principal with only
the permissions it needs, and signs in with its certificate.

## 3. Conventions

- **Field names** are PascalCase. In PMS core they are the database column names (`PatNum`, `AptDateTime`),
  so the schema's documentation explains every field; the reference shows each field's meaning.
- **Real JSON types:** numbers, `true`/`false`, and `null` for "no value". The database's sentinels (a
  `0001-01-01` date, a `0` foreign key) become `null`, and `null` is stored back as the sentinel.
- **Enums** are strings with the member's name (`"Scheduled"`); the reference lists the values of each
  ([enumerations](reference/enums.md)). A flags enum is an array of names.
- **Dates and times:** the database keeps the practice's wall clock. The API always adds the zone: practice
  times as RFC 3339 with the practice's offset (`2026-03-10T09:00:00-07:00`), dates as `2026-03-10`, and the
  API's own records (calls, texts, runs, audit) in UTC (`Z`). `GET /capabilities` names the practice's time
  zone. Send times with an offset; the server converts.
- **Line ends:** send `\n` or `\r\n`. Notes and most other typed texts of several lines are stored with `\r\n` and come back so; a
  text box of a browser makes `\n` of them, and sending that back counts as no change. Show both as one line end.
- **Money** is a JSON number in the currency's major unit with at most two decimals. Do not add money in
  binary floating point; use a decimal type.
- **IDs** are 64-bit integers, the table's primary key.
- **Clinics:** where the data has a clinic, records carry `ClinicNum` and lists take a `ClinicNum` filter;
  permissions may be limited to some clinics. A single-location practice simply has one.
- **Sensitive data** (subscriber IDs) is returned as stored to callers with the read permission. A patient's
  SSN and birth date follow the program's own permissions: without `PatientSSNView` the SSN comes masked, and
  without `PatientDOBView` there is no birth date. Credentials (password hashes, salts, keys, stored secrets)
  are never returned by any endpoint.
- **Writes are entered under a user.** Where Open PMS records who made a change (a new chart, the security
  log, appointment and task history), it names the signed-in user. Where no staff member is signed in (a
  patient-facing application, a patient's token, a shared device, a workflow job), it names the user the practice
  configured that client to act as: the client's registered `UserNum` (`/auth/clients`), the front desk settings'
  `DevicesActAsUserNum` for shared devices, a job's `ActsAsUserNum`; a chairside session names the staff member
  present. The writes are logged and limited as that user's. A client acting as no user is refused such writes with
  403 `user_required`.

## 4. Reading

Lists return an envelope:

```json
{"Items": [ ... ], "Next": "/api/v1/appointments?Offset=100&Limit=100&...", "ServerDateTime": "2026-03-10T16:02:11Z"}
```

- Page with `Offset` and `Limit` (default 100, at most 1000), or simply follow `Next` until it is `null`.
- **Keeping a copy in sync:** read once, keep `ServerDateTime`, then ask for
  `?DateTStamp=<that ServerDateTime>` to get only what changed since, on every resource whose table has a
  change stamp. Deletions arrive as events (section 7), not by polling.
- Single objects carry an `ETag`. Keep it: you need it to change the object.
- **Has it changed?** Any JSON answer to a `GET` may carry an `ETag`. Ask again with `If-None-Match: <ETag>`, and you get `304` without a body
  when it is still the same. Leave it out when a person asked for a refresh.
- **Compression:** send `Accept-Encoding: gzip`. JSON above about 1 KB then comes compressed; files, the event stream and every answer that holds a token or
  another secret do not. An answer without `Content-Encoding` is plain.
- **What takes the time?** `Server-Timing` on an answer says how long the server worked and how much of it in the database.
- Composite views (a patient's account, a chart's progress notes, a day's front-desk schedule) are their
  own `GET` endpoints, so a screen needs one call, not twenty.

### Reports

`runReport` runs any of the reports in the catalogue ([reference](reference/reports.md)):

```http
POST /api/v1/reports/Payments/Run
{"DateFrom": "2026-12-01", "DateTo": "2026-12-31", "Options": {"ByPatient": true}, "Wait": 10}
```

1. `State` is `Succeeded`: the tables are there. While it is `Queued` or `Running`, ask `getReportRun` again with `Wait`, and show `Done` of `Total`. When the user gives up, send `cancelReportRun`.
2. Find each column by its `Key` in `Columns`; the values of a row stand in the same places. Read a value by the column's `Kind`. A provider, a clinic, a user or a definition is a number: write its name
   from the lists you hold (`getReferenceData`).
3. While `RowsNext` of a table is not null, fetch the rest with `listReportRunRows`.
4. Print the sums of the answer (`Sums`, `Groups`, `Totals`); don't add up the rows. Take the title from `Used`.
5. `404` `run_gone`, at any time: drop every row you have and run the report again. Never put rows of two runs together.

## 5. Writing

- `POST` creates and returns `201` with the object, its `ETag` and a `Location`.
- `PUT` changes **only the fields you send** and returns the object with its new `ETag`.
- `DELETE` returns `204`, where the schema allows deletion at all.
- **Concurrency:** `PUT` and `DELETE` need `If-Match: <ETag>`. If someone changed the object since you read
  it, you get `412 Precondition Failed`: re-read, re-apply, retry. Nothing is ever silently overwritten.
  Of two saves at the same moment the second waits for the first and is then `412` (from the next version of the server
  on). After 15 seconds of waiting it is `409` `record_busy` with `Retry-After`: nothing was written, so send the same request again.
- **A `POST` that only reads** is marked "only reads" (`x-reads-only`), for example `searchPatients`. It is a `POST` so that names and numbers stand in the body and not in a
  URL. It takes no `Idempotency-Key`; send it again whenever no answer came.
- **A save's answer already has what its window shows next**, so don't read that again after the save: `moveAppointment` answers with the appointment as it is stored now, its
  status among the rest, and with what became of its place, `saveClaimEdit` with the claim and its new totals, `transferClaimsPayAsTotal` with the rows it made (`Inserted`). Where the
  whole screen is to be shown anew, ask for it with the save, in the header `Openpms-Screen: getClaimEdit?ClaimNum=<number>` (any GET that the save names in `x-screens`): it then stands in the
  answer's `Screen`. Read it yourself only when `Result` there is not `There`, or `Screen` is missing. Section 7 says how to judge the other screens that are open.
- **Retries:** send `Idempotency-Key: <unique value>` on every `POST`. A retry with the same key and the same
  request gets the first response again (`Idempotent-Replayed: true`); the same key with a different request
  is refused with `422`. Keys are kept 24 hours from their first use. `409` `save_in_doubt` means that the request was done, or may
  have been done in part, and that its response cannot be given: show its text and let the user look before they save again.
- **Actions** are sub-paths: `POST /appointments/{AptNum}/Confirm`. A `GET` sub-path is a computed view
  (`GET /scheduling/slots`).
- Writes run the same business rules the Open PMS client applies (its security log under the real user, the
  histories it keeps, the signals that tell other workstations to refresh).

### Billing writes

Writes that change the ledger or insurance (completed procedures, claims and claim procedures, payments, pay
splits, adjustments) are marked **billing write** in the reference. They need the estimate and ledger logic
the Open PMS client has. An implementation that has no billing engine yet leaves them to the client and says
so in `GET /capabilities`; treatment-planned procedures are not billing writes and are always available.

## 6. Errors

Errors are `application/problem+json` (RFC 9457):

```json
{"type": "https://openpms.example/problems/slot-taken", "title": "That time was just taken",
 "status": 409, "code": "slot_taken", "detail": "Choose another time.", "instance": "req-7f3a9c"}
```

Branch on `code`, never on the text. Validation errors list each field in `errors`. Text never contains
patient data.

| Status | Meaning | What to do |
|---|---|---|
| 400 | Invalid request; see `errors` | Fix the request |
| 401 | No valid certificate or token | Sign in again |
| 403 | Not permitted (permission, date limit, clinic, or outside a patient token's scope) | Don't retry |
| 404 | Not found, or not visible to you | |
| 409 | Conflicts with the current state | Re-read; offer another choice |
| 412 | Changed since you read it | Re-read and retry |
| 422 | Not allowed in this state, or an idempotency key reused | Don't retry unchanged |
| 423 | Account or device locked | Wait `Retry-After` |
| 429 | Rate limited | Wait `Retry-After` |
| 503 | A dependency is down, or the server is stopping (`service_stopping`) or busy with reports (`reports_busy`) | Retry after `Retry-After` |

## 7. Events

`GET /events` is a Server-Sent Events stream of changes you are permitted to see: a phone ringing, an
appointment confirmed, a workflow alert raised. An event says **what** changed (type, path, key, patient),
never the record itself; fetch it with your own permissions. Its `Resource` and `Key` name the kind of record and which one. For most kinds `Resource` is also the address to
read it at; for some there is no such operation, and the record is read with what it belongs to.

```text
id: 81234
event: appointment.updated
data: {"EventNum":81234,"Type":"appointment.updated","Resource":"/appointments/4417","Key":4417,"PatNum":912,"ServerDateTime":"2026-03-10T16:05:00Z"}
```

- Reconnect with `Last-Event-ID` to receive what you missed; events are kept 7 days. After a longer gap the
  stream starts with `event: reset`: re-read what you show.
- Filter with `?Types=appointment.*,comm.call.*`.
- **Is what I show still current?** An answer can carry `Openpms-As-Of: <series>.<number>`: every change up to that event is in it. Open the stream with
  `?Position=true` before you read, and `event: position` tells you every 5 seconds up to which number you have heard of everything. Then:

  | You have | You may conclude | You may not conclude |
  |---|---|---|
  | a read's answer with N | every change made through the API up to event N is in it | that nothing newer is in it, or that its parts are of one moment |
  | a read's answer without the header | nothing about its age. A `GET` with `x-changed-by` (`getPatient` only with `Parts`) and `getReferenceData` always have it on `200` and `304`; if it is missing there, the answer is broken: ask again | that it is old |
  | a save's answer with N | what it changed must be read at N or later: a read's answer below N may be older than this save | that you know every event up to N |
  | a save's answer without the header | what it changed must be read again, by a request sent after that answer | |
  | `position` with N | no event up to N that you may see is still on its way | that nothing changed that you may not see |
  | an event at or below the number of what you show | the change is in it already | the same from a save's number |
  | numbers of two series | nothing | which is newer |

  A change that another program made in the database itself has no number and no event.
- **Which events concern this screen?** A `GET` that shows a whole screen says so in `x-changed-by`. `Events` names types, each with what to
  compare: `PatNum` with the numbers in the answer's `Covers`, `Day` with the days you asked for, `ClinicNum` with the clinic you asked for,
  `TaskListNum` with the answer's `TaskListNums`, `EmailAddressNum` with the mailbox you asked for (the event's `EmailAddressNums`; an empty list is no mailbox of yours), `UserNum` with its `UserNums` or, without them, with your user, `Key` with the record in the path, `All` with nothing.
  `Covers` is an object with the list `PatNums` in it (`{"PatNums": [912, 913]}`); only in `getFamilyModule` it is the list itself (`[912, 913]`). Every new operation has the object.
  An answer without `Covers` (`listPayments`, asked without a patient) is concerned by every event of these types.
  A type can stand there twice with something else to compare: one that fits is enough. **An event without the member to compare concerns you.** `Also` names what changes the answer without an event for each case: `Date` (another day has begun),
  `Clock` (it changes with time by itself), `Rights` (the caller's permissions or clinics) and `Preferences` (those it lists).
  An entry with `When` counts only while one of the names there holds: a parameter that you sent with another value than its default, a preference that is on, or a part that the answer names in `Parts` (`getPatientDashboard`).
  An entry with `With` names a parameter: ask for the events' `Key`s in it and put what comes in place of what you have; what does not come is gone from the screen.
  `NewRows` in `Also`: no event tells of a row that newly belongs in the list. So ask whenever it is opened or refreshed, and never show a kept answer alone.
- **Some of these events need a permission that whoever reads the screen may lack** (an adjustment, on the schedule). Such an event comes to them as
  `system.screens_changed`, with the patient's number or without one, and says nothing else. It stands in the screen's `x-changed-by` and is compared like any other.
  The number is there only where every screen that the caller may read compares the hidden event by `PatNum`; without it, it concerns each screen that names the type.
- **After each answer, judge again every event whose number is above the answer's N, whenever it came,** also one from before you asked. It may have
  concerned nobody you showed then and somebody in the new `Covers`. N can be lower than an event you have already heard, because it stops before any
  number that is still open. So keep the events above the lowest N of what you show.
- **One stream for everything.** With `Position=true` leave `Types` and `ClinicNum` out and sort the events yourself. If you add a type later and resume with
  `Last-Event-ID`, its events from before are never sent. `position`, `reset`, `system.changes_unknown` and `system.screens_changed` come whatever `Types` says.
- **When nobody can name each change, two messages say so.** `reset`: events are missing (yours are too old, or a database was restored), so read again all you show. The event `system.changes_unknown`: something changed that no other event
  names. Its `Types` are the families it may concern, after a save of many records such as a fix of Database Maintenance or a merge of patients: read again what you show of them. Without `Types`, as after the service was cut off, read again
  all you show.
- **A missing number means nothing.** Events you may not see are left out, and some numbers are never used. Only `position` says that nothing
  is missing up to there. When the user's permissions or clinics change, read again what depends on them: events from before the change are not sent afterwards.
- Every type is listed in the [events reference](reference/events.md) and at `GET /events/types`.

## 8. Capabilities and versions

`GET /capabilities` returns the implementation, the specification version it implements, the practice's time
zone, its limits, and **every part and resource it implements**, each with the version that added it. Check
it before relying on a feature. The Open PMS client reads it at its start, and says where the server doesn't have
what a window needs.

The version is in the path (`/api/v1`). Within `v1` changes are additive only, with the one exception below: new resources, new optional
fields, new enum values (so treat unknown enum values gracefully). Each operation in the reference shows the
version that added it.

Once, operations were taken out: on January 1, 2027, 336 that no released version of Open PMS - Dental calls or asks for by name, and that nobody else was known to use. Most were plain reads and writes of a single
table, beside an operation that answers or saves the whole. A server from version 1.1.0 on answers each of them with `410`, code `operation_removed`, and `detail` says which operation does the same
now, where one does. Like every other answer, a caller gets it signed in. The names are in [the list](../tools/taken-out.tsv), reason `unused`, and never come back with another meaning. No schema, member or
event type went with them. Do you need one of them? Open an issue that says what for.

Look for a feature in `/capabilities` before you send a query parameter that is newer than its operation: an operation that a
server adds from now on answers one that it doesn't know with `400`, code `unknown_parameter` and the parameter's name as `field`.

## 9. Patterns by client

**The Open PMS client.** Signs in staff with `/auth/sessions`, reads `/capabilities` at start, and reads and
saves everything through the API; it has no way to the database. It holds the
event stream open to refresh screens and show alerts (`/workflow/alerts`), and its softphone posts each call
to `/comm/calls`.

**A patient-facing application.** Exchanges its token per patient (`/auth/token`), shows `/patient/me` and
its checklist, books through `/scheduling/slots` and `/scheduling/bookings`, fills forms through `/forms`, and
creates new patients through `/patient/intake`. It never needs a patient's number in a URL: the
token decides whose data.

**A shared device.** Enrolls once (`/frontdesk/devices`), opens short sessions (`/frontdesk/sessions`), checks
patients in (`/frontdesk/checkins`), and shows the day (`/frontdesk/schedule`).

**An imaging program.** Reads the patient it is capturing for, compares the name and the birth date with its own, gives the image file with
`uploadDocumentFile` and records it with `createDocument`. The files lie in the practice's file store, and a client sends and gets them through the API
alone (`uploadDocumentFile`, `getDocumentFile`).

**A CRM.** Builds on `/comm`: contacts and their timelines, notes, the follow-up inbox, sending texts and email,
and the call log; it matches numbers to patients through the API.

**Claims.** The Open PMS client shows what waits (`getClaimsToSend`) and has the server send it (`sendClaims`); the server writes the X12
and takes in the replies. A program that writes its own X12 837 sends it to `/clearinghouse/batches`, picks up replies from
`/clearinghouse/reports`, asks eligibility through `/clearinghouse/eligibility`, and prints what must be
mailed from `/clearinghouse/mailings`. How the implementation reaches each payer is its own business.

## 10. Implementing the specification

The specification is published so anyone can implement it for Open PMS - Dental. An implementation:

- runs on the practice's own network and depends on no outside service to work;
- implements the parts it chooses and lists them truthfully in `/capabilities`;
- authenticates every client by certificate and every person by an opaque, certificate-bound token, and
  checks permissions on the server for every request;
- applies the same business rules as the Open PMS client for every write it accepts;
- follows the conventions above, so every client works with every implementation.

The files are in `openapi/`; `dist/openapi.yaml` is the single bundled file for code generators. How they are
written: [style.md](style.md).

### Planned, not described here

These were described once, before anybody built them, and were taken out on 2026-12-29 so that the reference shows only what a server can answer. The design behind each is in
[proposal.md](proposal.md). Whoever builds one describes it anew, from what is known then; its old names are in `tools/taken-out.tsv`.

- **Payments of our own:** card and bank payments through a processor of the practice's choice, whose hosted fields take the card (never the API), waiting to be posted to the ledger; refunds and voids, saved
  payment methods with the patient's consent, and recurring charges. (The program links for cards and the recurring charges of today are described and stay.)
- **Attachments for claims through the clearinghouse:** images and a narrative sent to a payer, with the number that goes in the claim. What each payer requires is described already
  (`getClearinghousePayerAttachmentRequirements`), and so are the attachments kept with a procedure.
- **The status of a claim on request** (276 to 277), beside the statuses that payers send by themselves.
- **Webhooks:** events sent, signed and with retries, to a program that can't hold the stream open.
- **The record of requests:** reading what the server keeps of who asked for what, checking that nothing in it was altered, and exporting it for a patient who asks. The practice's security log is described
  (`getAuditTrail`, `getRecordAuditTrail`).
- **What patients change themselves,** outside the registration: contact details, the e-mail address with its confirmation, and a request to correct a name or a birth date.
- **Intake by others:** a referral sent by another office, and pictures of a photo ID or an insurance card that come with a new patient's details.
