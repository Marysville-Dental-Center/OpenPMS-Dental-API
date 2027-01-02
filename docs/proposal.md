# OpenPMS API: proposal

Status: **accepted on 2026-11-28, and carried out.** This is the design as it was accepted, kept for its reasons. "Today", "for now" and "later" in
it are of that day: since January 1, 2027, there is a server for everybody, and the Open PMS client works through it alone, billing too. So
what sections 1, 7.1 and 8 say of a client that opens the database itself is history. What is described stands in `openapi/`
([reference](reference/README.md)); the decisions since then are in [decisions.md](decisions.md), which wins where the two differ.

## 1. What the API is for

Open PMS - Dental is a thick Windows client: every workstation reads and writes the database directly,
and every program that integrates with it does
the same. That makes the database schema the only contract, spreads business rules across programs,
and leaves security to each client.

The OpenPMS API is an HTTP API that sits in front of that database and becomes, over time, **the one way
in**. Its goals:

1. **One authoritative service per kind of data.** Each resource has one owner, which every client uses.
2. **Thinner clients.** Business rules move from the client into the service, one area at a time, without a
   rewrite. The Open PMS client keeps working at every step.
3. **One API for every client:** the Open PMS client and any other program that needs the practice's
   data.
4. **Open.** The specification is published under the AGPL v3 or later (GPL v3 until 2026-12-05) so anyone can implement it, and the Open PMS
   client integrates only through it.

### Local to the practice

The OpenPMS API is **local to the practice.** It runs on the practice's own server, on the practice's own
network, next to its database, and serves the practice's own programs. It is never a hosted or cloud
service, never on the internet, and nothing in it depends on a vendor's servers to work: no license checks,
no telemetry, no remote control, nothing that phones home. When the internet is down, everything that does
not itself need an outside party keeps working. The only outside connections are the ones the practice
chooses, made from inside on its behalf with its own accounts (a payer, a phone or texting provider), and
each is off until the practice turns it on.

This is why the API trusts its network position no more than it must (every client still has a certificate
and every request is authorized), but needs no internet-facing defences of its own: it is not reachable from
outside. A patient-facing website that is on the internet reaches it as one more internal client.

## 2. What it learns from

| Source | Keep | Do differently |
|---|---|---|
| **Open Dental's published REST API** | Resource names and URL style (`/api/v1/patients/{PatNum}`); field names that mirror the database columns (PascalCase); database primary keys as IDs; partial `PUT`; `Offset`/`Limit` paging; the `DateTStamp` "changed since" filter with a returned server time; its resource catalog as the map of what to cover | No per-user identity (every action is "user 0 through API"); keys issued by a vendor; sentinel values (`0001-01-01`, `0`, `""`) instead of `null`; booleans as strings; inconsistent date formats with no time zone; no structured errors; no concurrency control; paging capped at 100; unsigned, polling-based webhooks that need a workstation running; raw SQL for bulk reads |
| **Open Dental's Middle Tier** (in the Open PMS code) | Its interception point: every business method already decides "run locally or remotely" in one line, which is where the client can switch to this API method by method | It is remote procedure call to *any* public business method by name, by reflection, with the plain-text password in every request and no server-side authorization; XML tied to .NET type names. It must not be exposed or copied |

## 3. Shape of the API

One API, one version prefix, and these parts: PMS core (the data), four **domain modules** that hold the
business rules several clients share, and communication, clearinghouse and workflow. An implementation may
implement some parts and not others; it says which in `GET /api/v1/capabilities` (section 5.9).

| Part | Paths | What it serves |
|---|---|---|
| **PMS core** | `/api/v1/patients`, `/appointments`, `/claims`, ... (Open Dental's resource names) | The practice management data: patients and families, scheduling, insurance, ledger, procedures and treatment plans, clinical records, documents, forms, tasks, users and security, setup |
| **Scheduling** | `/api/v1/scheduling/...` | Open times under the booking rules; booking, requests, cancellations, the waitlist |
| **Forms** | `/api/v1/forms/...` | Which forms and consents are due; filling and signing them; signatures and the archived PDF |
| **Patient** | `/api/v1/patient/...` | A patient's own self-service views and actions, and intake of new patients and referrals |
| **Front desk** | `/api/v1/frontdesk/...` | Check-in, shared devices and their sessions, the time clock |
| **Identity and audit** | `/api/v1/auth/...`, `/api/v1/audit/...` | Sessions, tokens for patient-facing applications, a user's permissions; who viewed or changed what |
| **Payments** | `/api/v1/payments/...` | Card and bank payments through a processor, posted to the ledger; refunds; recurring charges |
| **Analytics** | `/api/v1/analytics/...` | The practice's business metrics, as defined measures; no arbitrary queries |
| **Communication** | `/api/v1/comm/...` | Phone calls, voicemail, texts, contacts and prospects, notes, the follow-up inbox, opt-outs |
| **Clearinghouse** | `/api/v1/clearinghouse/...` | Eligibility and benefits, claim submission and status, remittance (ERA), attachments, paper claims |
| **Workflow** | `/api/v1/workflow/...` | Scheduled and event-driven work: reminders, recalls, follow-ups, claim automation; configured from the Open PMS client |
| **Speech** | `/api/v1/speech/...` | Dictation jobs and their transcription queue, live phrases, structured drafts from transcripts, the consent to record a conversation |

It is one API rather than several because a single workflow often needs many parts at once (a reminder
needs the appointment, the patient's consent and the texting channel). Implementations are free to be
one service or several behind one host; the reference implementation is one service.

## 4. Resource catalog

### 4.1 PMS core

Follow Open Dental's published resource list and fields where it has one; add what it lacks. An
implementation may start with any subset (it says which in its capabilities); Open Dental's full catalog
(about 110 resources) is the long-term map.

| Domain | Resources |
|---|---|
| Patients and families | `patients` (+ `Simple`, family), `patientnotes`, `patfields`, `guardians`, `employers` |
| Scheduling | `appointments` (+ `Slots`, `Confirm`, `Arrive`, `CancelRequest`, `Asap`, `Note`), `appointmenttypes`, `operatories`, `providers`, `schedules`, `recalls`, `recalltypes`, `histappointments` |
| Insurance | `carriers`, `insplans`, `inssubs`, `patplans`, `benefits`, `insverifies`, `claims`, `claimprocs`, `claimpayments`, `etrans` |
| Ledger | `account` (`Balance`, `Ledger`, `Aging`), `payments`, `paysplits`, `adjustments`, `statements`, `payplans` |
| Procedures and plans | `procedurelogs`, `procedurecodes`, `procnotes`, `treatplans` (+ `Accept` with signature), `proctps`, `toothinitials` (tooth chart) |
| Clinical | `allergies`, `allergydefs`, `diseases`, `diseasedefs`, `medicationpats`, `medications` (+ a health-history composite) |
| Documents | `documents`: **metadata only** (patient, category, date, description, file name and path, tooth numbers, signature state). The files stay in the practice's file store, which clients read and write directly; the API assigns each new document its path and name, records it, and validates the patient match for imports. Since 2026-12-23 files also go through the API ([decisions.md](decisions.md)) |
| Forms | `eforms`, `eformdefs`, `eformfields` (fill and sign), `sheets` |
| Tasks and comm log | `tasks`, `tasknotes`, `tasklists`, `commlogs` |
| Referrals | `referrals`, `refattaches` |
| Staff and time | `userods`, `usergroups`, `employees`, `clockevents` (+ `Punch`), `timecardrules` |
| Setup | `definitions`, `preferences` (read; writes by permission), `clinics`, `computers` |

**Not included:** a raw SQL endpoint (Open Dental's `queries`). Business metrics come from the analytics
part (4.7): defined measures with server-side permission checks.

### 4.2 Communication

The data a CRM needs, so a CRM can be built on it, in the Open PMS client or in any other client.

| Resource | Purpose |
|---|---|
| `comm/contacts` | One per phone number or person: category (prospect, patient, vendor, spam...), status, assignee, follow-up date, linked `PatNum` |
| `comm/contacts/{id}/timeline` | Calls, texts, voicemails, notes and changes, in order |
| `comm/notes` | Notes with revisions; never hard-deleted |
| `comm/calls` | Call history from the phone system: direction, outcome, duration, staff, recording reference |
| `comm/calls/{id}/recording`, `comm/voicemails` (+ audio) | Recordings and voicemail, streamed |
| `comm/texts` | Text history; `POST` sends a text, after the opt-out list and the patient's text consent are checked (fail closed) |
| `comm/emails` | Email history; `POST` sends an email (templates come from workflow); bounces and failures recorded |
| `comm/faxes` | Fax history; `POST` sends a fax (a PDF to a number), with the delivery confirmation or failure; incoming faxes listed and fetched |
| `comm/optouts` | STOP/START state per number, and unsubscribes per email address |
| `comm/inbox` | The follow-up inbox: items that need a person, with actions (handled, not a fit, reopen) |
| `comm/lines` | Phone lines and softphone settings for a workstation, **without** credentials (those stay on the workstation) |

Phone, texting, email and fax providers sit behind this part; the spec names no provider. Calls
themselves are placed by a softphone in the client, not by the API: the API holds the call log, texts,
voicemail and the rest, and gives a client what it needs to set up its softphone except the credentials.

### 4.3 Clearinghouse

| Resource | Purpose |
|---|---|
| `clearinghouse/batches` | `POST` an X12 837 claim batch, for **every** payer; the answer carries the batch ID and an immediate 999 (or TA1). The implementation routes each claim (7.2) |
| `clearinghouse/reports` | Replies waiting to be picked up (999, 277CA, 277, 835), each fetched as raw X12 and then acknowledged |
| `clearinghouse/eligibility` | `POST` a 270, get the 271 (at once, or `202` and fetch it when ready) |
| `clearinghouse/claimstatus` | `POST` a 276, get the 277 |
| `clearinghouse/attachments` | Images and narrative for a claim; returns the attachment ID that goes in the 837's PWK segment |
| `clearinghouse/deliveries` | How each claim was sent: electronically, by fax or by mail, part by part (a claim faxed with its radiographs mailed is one delivery in two parts), with fax confirmations |
| `clearinghouse/mailings` | What must go by mail: print-ready PDFs (the claim form, the attachments that cannot be faxed, a mailing label), waiting to be printed and marked mailed |
| `clearinghouse/payers` | The payers the implementation can reach, and by which channels (electronic, fax number, mailing address) |

Details in section 7.

### 4.4 Domain modules

PMS core serves the data in Open Dental's shape. The rules that decide what a patient may book, which
forms are due, who is checking in, are not data: left to each client, they would be written again in every
client and drift apart. Each module below owns one set of those rules, for **every** client (a
patient-facing application, a shared device, the Open PMS client). None is specific to one client.

**Scheduling**

| Resource | Purpose |
|---|---|
| `scheduling/rules` | Online booking rules as data: which operatories and appointment types, days, hours, breaks, lead time, how far ahead, closed dates |
| `scheduling/slots` | Open times under the rules, for a type of visit and a date range; the server re-checks every booking against them |
| `scheduling/bookings` | Book a slot (a scheduled appointment), or cancel one under the cancellation rules |
| `scheduling/requests` | Ask for a time staff confirm later; closed when the patient is booked |
| `scheduling/waitlist` | Patients who want an earlier time |
| `scheduling/releases` | A provider releases a planned appointment: the patient books it from the provider's options once the plan is signed, or staff schedule it with the provider's preferences; automatic release rules by procedure code |

**Forms**

| Resource | Purpose |
|---|---|
| `forms/rules` | Which forms and consents are due, and when (per patient, per appointment, per treatment) |
| `forms/due?PatNum=` | What a patient must fill or sign now |
| `forms/{id}` | One form to fill: its fields, prefilled values, languages; `POST .../Sign` with the signature |
| `forms/{id}/document` | The signed, archived PDF in the patient's documents |

A patient's treatment-plan signature uses the same signature handling (`patient/me/treatmentplans/{TreatPlanNum}/Sign`; `patient/me/treatmentplan/Accept` before 2026-12-10, see decisions).

**Patient** (a patient token decides whose data, never the request)

| Resource | Purpose |
|---|---|
| `patient/me` | The patient's own details, family members they may act for, contact preferences |
| `patient/me/checklist` | What is outstanding before a visit: details, photo, insurance, health history, forms |
| `patient/me/registration` | Their details and pending insurance, submitted for staff to review |
| `patient/me/healthhistory` | Allergies, conditions and medications as one composite, read and update |
| `patient/me/treatmentplans` | The treatment options the practice saved for the patient, with their saved amounts and what needs consent; `Sign` one whole to choose it (the others are recorded as declined, its source plan becomes Active); past decisions (chosen and declined options) and completed procedures (`patient/me/procedures/Completed`) as history |
| `patient/me/visits`, `patient/me/account` | Visit summaries; balance, ledger and statements |
| `patient/intake` | A new patient without an account (a prospective chart and a booking or request), and a referral from another office (a prospective chart, the referral, a task for staff). Never touches an existing chart |

**Front desk**

| Resource | Purpose |
|---|---|
| `frontdesk/devices` | Shared devices: enroll with a one-time code, list, revoke |
| `frontdesk/sessions` | Short sessions on a shared device: staff (PIN), patient (check-in), employee (time clock), each with its own timeouts and lockouts |
| `frontdesk/checkins` | Find today's appointment from what the patient enters (verified against today's appointments only), mark arrival, hand the device to the patient |
| `frontdesk/schedule` | The day's schedule with what each visit still needs |
| `frontdesk/timeclock` | Clock in and out, breaks, under the time card rules |

### 4.5 Identity and audit

| Resource | Purpose |
|---|---|
| `auth/sessions` | Staff sign-in (username and password, or another configured method); returns a short-lived token bound to the client certificate; refresh and sign-out |
| `auth/token` | Token exchange: a trusted patient-facing application obtains a token scoped to one patient and the family members they may act for |
| `auth/me` | Who the caller is (person, client, device) and **what they may do**: the permissions the server will enforce, so a client can hide what a user cannot do |
| `audit/events` | Who viewed or changed which record, when, from which client: filterable by patient, person and date, so a patient's request for that history can be answered. Read-only; nothing is ever deleted through the API |

### 4.6 Payments

Processor-neutral. **Card and bank details never reach the API:** the processor's hosted fields or payment
page collect them and the API receives only a token.

| Resource | Purpose |
|---|---|
| `payments/intents` | Start a payment for a patient or family (amount, what it pays: balance, a statement, a payment plan); returns what the client needs to show the processor's hosted fields or page |
| `payments/{id}` | The result: approved, declined or failed. An approved payment waits in `payments/toPost` until it is posted to the ledger (`payments`, `paysplits` in core): by the Open PMS client for now, by the API once its workflow part has the billing engine (section 8) |
| `payments/toPost` | Approved payments not yet in the ledger, for the client to post (with the processor's reference), then marked posted |
| `payments/{id}/Refund` | Full or partial refund, by permission |
| `payments/methods` | Saved payment methods as processor tokens, with the patient's consent |
| `payments/schedules` | Recurring charges: payment plans and membership plans, with their next dates and outcomes |

### 4.7 Analytics

The practice's business metrics, for an internal analytics client. **Defined measures, not queries:** each
metric has a published definition (what it counts, from which records, how dates and providers are
assigned), and a client asks for a metric, a date range, a grouping and filters. There is no way to send SQL.

| Resource | Purpose |
|---|---|
| `analytics/metrics` | The catalog: each metric's ID, name, definition, unit, the groupings and filters it supports, and how fresh its numbers are |
| `analytics/metrics/{id}` | Values for a date range (`From`, `To`), grouped by day, week, month, provider, operatory, appointment type, payer or procedure category, with filters on the same |
| `analytics/dashboards` | Saved sets of metrics with their layout, shared across the practice |

- Metrics to start with: production (scheduled, completed), collections, adjustments, accounts receivable
  and its aging, insurance claims outstanding and their age, new patients, patient visits, treatment
  presented and accepted, hygiene reappointment, recall due and overdue, schedule fill and broken
  appointments, payer mix, and from communication: calls, new-patient leads and how many booked.
- Added 2026-12-11, for an analytics client's cost, efficiency, lead and conversation pages (metrics 28 to 72 in
  `openapi/analytics.yaml`): what the practice gives up and spends (insurance write-offs, lab fees, supply orders,
  the expenses in the program's accounting and their share of collections, production lost to broken
  appointments), how hard the hours work (the production goal the schedule implies, production per provider
  hour, per visit and per clocked hour, days of production in accounts receivable, days from a claim to its
  payment, treatment planned and not scheduled, a new patient's wait), the lead funnel (reached, first visit
  done, lost and why, time to first response, production by lead source), and conversations (the share of calls
  nobody answered, by hour of the week; talk time; texts; contacts talked to; the follow-up inbox's backlog and
  response time), patient flow (wait, chair time, late starts, overruns, same-day visits, booking lead time,
  confirmations, open provider hours), the patient base (active, lost, reactivated, retained, unscheduled), online
  bookings and visit ratings.
- Added 2026-12-11, from what practice-management publications say an owner tracks (metrics 73 to 101): the
  hygiene department (its production and share of the practice's, visits, production per visit and per hour, the
  share of visits with periodontal care and with fluoride), diagnosis and treatment (evaluations, the share that
  led to planned treatment, treatment added and done the same day, case acceptance by patient, procedures by
  code, production per day worked, problem visits), the revenue cycle (claims sent, denied, paid on the first
  submission, days to submit, insurance not yet billed, the patient portion collected at the visit, receivables
  over 90 days, credit balances, the share of the fee a payer's contract takes), the patient base (a patient's
  yearly value, new patients referred by patients, new patients who came back) and the schedule (the third next
  available opening, appointments scheduled, broken appointments rebooked).
- Added 2026-12-11 (metrics 102 to 104): appointments booked, by the day they were made, by booking channel
  (online by the patient, by phone, in person) and by new or existing patient.
- **Refresh times are the practice's settings** (the part `Analytics` of the settings catalog), and a state the
  database only shows as it is now has values from the first recording on.
- **The schedule ahead:** a range may end after today for the metrics that describe the schedule (production
  scheduled, the goal, appointments, confirmations, fill, open hours).
- **Targets:** a metric may carry the practice's target range, a setting kept by the implementation and shown
  by every client (`setAnalyticsMetricTarget`). Ten metrics start with a default from common published guidance;
  rates that describe diagnosis and care have none.
- **Aggregates only** by default: a metric returns counts and amounts, never patients. A drill-down to the
  patients behind a number is a separate permission and is audited.
- An implementation may precompute metrics into its own tables on a schedule and states each metric's
  freshness; heavy queries never run on the live database during clinic hours.

### 4.8 Workflow

Work the API does on its own, on a schedule or when something happens, configured from the Open PMS
client instead of from server settings.

**Configuration**

| Resource | Purpose |
|---|---|
| `workflow/jobtypes` | What the implementation can run, each with a JSON Schema for its settings, so a client can draw the setup screen without knowing each job type in advance |
| `workflow/jobs` | One configured job each: type, enabled, schedule (practice time), trigger (a schedule, or an event such as `appointment.created`), settings, a **start-at** time (turning a job on never acts on events before it), ETag |
| `workflow/templates` | Message text per job, step, channel and language, with the variables it can use; `POST .../Preview` renders it for a sample patient |
| `workflow/calendar` | Quiet hours for sending; closed dates come from `scheduling/rules` and office hours from the schedule |

A follow-up **sequence** is one job's settings: ordered steps, each with its delay, channel, template and,
optionally, a staff task to file (task list, priority).

**What happened and why**

| Resource | Purpose |
|---|---|
| `workflow/runs` | Each run: job, start and end, counts, errors (no patient data in the summary) |
| `workflow/runs/{id}/items` | One row per patient, appointment or claim: sent, skipped or failed, and **why** (no text consent, opted out, quiet hours, already sent, no address) |
| `workflow/history?PatNum=` | Everything workflow did for one patient |
| `workflow/alerts` | Failures that need a person: a job that failed or keeps failing, a payer site an adapter can no longer use, a reply that failed validation. Each stays open until staff acknowledge it or the job succeeds again; `workflow.alert.raised` and `workflow.alert.cleared` events let a client show them at once |

**Control:** `POST workflow/jobs/{id}/Preview` (a dry run listing who would get what, without sending; it
needs a permission, as it lists patients), `POST workflow/jobs/{id}/Run`, and `Enabled: false` to pause.
A global send switch stops every outgoing message at once.

**Job types** an implementation is expected to offer: appointment reminders, recall reminders, follow-up
sequences (unscheduled treatment, recalls, missed and late-cancelled visits, balances, remaining
benefits), closing booked requests (`scheduling/requests`), insurance checks before appointments, claim submission, claim status
tracking, and **ERA posting** (turning 835s into claim payments, 7.2).

**Rules the engine keeps:** exactly once per patient, job and step (a deduplication key, so a retry never
sends twice); one instance runs at a time (a lease); consent, opt-outs and quiet hours fail closed; an
allowlist of test recipients for non-production setups; events out (`workflow.run.completed`,
`workflow.item.failed`); **every failure is visible** in `workflow/alerts`, so staff see it in their own
client instead of in a server log. Workflow reaches people only through the communication part.

### 4.9 Speech

Dictation and scribing (added 2026-11-30). Workstations record; one **transcription service** on a computer
with a capable GPU turns the recordings into text and does nothing else; the client turns the text into data
with its own readers, or asks the API for a structured draft. The API is the jobs' one home; it never stores
audio, which stays on the practice's file share until the service deletes it.

| Resource | Purpose |
|---|---|
| `speech/jobs` | Dictation jobs: kind, patient, where the result goes, author, the recording's random file name and SHA-256; the queue, claims with a lease, the transcript or the failure (the transcription service only), retry, accept and discard (the author, or an assistant allowed for their provider), expiry after the practice's retention days |
| `speech/phrases` | Live phrases (perio charting, an exam called out onto the tooth chart): a few seconds of audio in the request, relayed to the transcription service over the event stream and answered with the text |
| `speech/jobs/{id}/Drafts` | A structured draft of a kind from a job's transcript, made by a language model provider's API with the kind's schema and the practice's own lists; the transcript and lists only, the patient's identifiers taken out; off until the practice turns it on |
| `speech/consents` | A patient's answer before a conversation is recorded |
| `speech/transcriber` | The transcription service's state: ready, loading, paused for another program, or offline (added 2026-12-21) |
| `speech/devices` | The microphones and button devices providers wear, whose each is and what each button does (added 2026-12-21) |
| `speech/settings` | Drafts on or off and the model, ambient recording and its appointment types, the consent text, retention, who may review for whom |

## 5. Conventions

### 5.1 URLs and versioning

- Base path `/api/v1`. Changes inside `v1` are additive only, but for operations that no client uses ([guide](guide.md), section 8) (new resources, new optional fields, new
  enum values). A breaking change is a new major version, served alongside the old one.
- Resources are lowercase plural Open Dental names (`/appointments`); actions on a resource are a
  PascalCase sub-path (`POST /appointments/{AptNum}/Confirm`), as Open Dental does.
- Each operation records the version that added it (`x-since`), so a client can work with older servers.

### 5.2 Fields

- **PascalCase, mirroring the database column** for PMS core resources (`PatNum`, `DateTStamp`,
  `AptDateTime`), so the schema documentation explains every field. New parts (communication,
  clearinghouse, workflow) use the same style.
- **Real JSON types:** numbers, `true`/`false`, `null` for "no value". The server maps the schema's
  sentinels (`0001-01-01`, `0` foreign keys) to `null` and back.
- **Enums as strings** of their names (`"Scheduled"`), as Open Dental does.
- **Money:** JSON numbers in the currency's major unit with at most two decimals; clients must not do
  arithmetic in binary floating point.

### 5.3 Dates and times

- The schema stores the practice's **local wall-clock time** with no zone. The API always sends a zone:
  - Clinical and schedule times: RFC 3339 with the practice's offset, `2026-03-10T09:00:00-07:00`.
  - Dates: `2026-03-10`.
  - New records the API owns (calls, texts, runs): UTC, `...Z`.
- `GET /api/v1/capabilities` states the practice time zone (IANA name). The server does the conversion;
  no client guesses.

### 5.4 Reading lists

- `Offset` and `Limit` (default 100, maximum 1000), plus a `next` link in the response.
- Lists return `{ "items": [...], "next": "..." }`, never a bare array, so fields can be added.
- Sync: `?DateTStamp=` (changed since) on every resource whose table has a change stamp, and every
  response carries `ServerDateTime` to use as the next starting point. Deletions are reported as
  events (5.8), not by watching "deleted" tables.

### 5.5 Writing

- `POST` creates (201 + the object + `Location`); `PUT` updates only the fields sent (200 + the object);
  `DELETE` removes where the schema allows it (204).
- **Concurrency:** every single-object response has an `ETag`; `PUT` and `DELETE` require `If-Match` and
  return `412` if the object changed. A client can never silently overwrite someone else's edit.
- **Idempotency:** every `POST` (and any non-idempotent action) accepts `Idempotency-Key`. The server stores
  the key with a fingerprint of the method, path and body, per principal, for 24 hours: a retry with the
  same key and body replays the first response (`Idempotent-Replayed: true`); the same key with a
  different body is `422`.
- Writes go through the same business rules the Open PMS client applies (security log, histories,
  signals to other workstations), never around them.

### 5.6 Errors

- `application/problem+json` (RFC 9457): `type`, `title`, `status`, `detail`, plus a stable `code`
  (`plan_changed`, `slot_taken`, `consent_required`...) that clients branch on, and `errors` for field
  validation.
- Status codes: 400 invalid, 401 not authenticated, 403 not permitted, 404 not found, 409 conflict with
  current state, 412 precondition failed, 422 idempotency mismatch or semantic error, 423 account or
  device locked, 429 rate limited (with `Retry-After`), 503 a dependency is down (with `Retry-After`).
- Error text never contains patient data; database messages are never passed through.

### 5.7 Files

- Uploads are `multipart/form-data` or a raw body with its media type; downloads stream with the stored
  media type. No base64 inside JSON.

### 5.8 Events

- `GET /api/v1/events` is a **Server-Sent Events** stream for connected clients (a ringing phone, a changed
  appointment, a new inbox item). Each event: `Type` (`appointment.updated`, `comm.call.ringing`...),
  the resource's ID, `PatNum` where relevant, and `ServerDateTime`; never the record itself, which the
  client fetches with its own permissions.
- Each event has an ID; a client reconnecting with `Last-Event-ID` gets what it missed (retained 7 days).
- **Webhooks** for integrations: `POST /api/v1/subscriptions`, delivered by the server (not a workstation),
  signed with HMAC-SHA256 over the body and a timestamp, retried with backoff.
- Events are emitted when the API writes. While some clients still write the database directly, the
  server also detects changes through `DateTStamp`, so no change is missed.

### 5.9 Capabilities

`GET /api/v1/capabilities` returns the implementation's name and version, the parts and resources it
implements (with their `x-since` versions), the practice time zone, and limits. The Open PMS client uses
it to decide, per area, whether to call the API or (during the transition) the database.

## 6. Security

### 6.1 Clients

- **Every client has a certificate** and connects with mutual TLS: each workstation, server-side
  service, device and integration. The certificate says *which client* is calling.
- Private keys stay in hardware where the platform has it (TPM-backed, non-exportable on Windows and
  Linux; the platform keystore on mobile devices). How certificates are issued is up to the deployment;
  automatic issuance and renewal (ACME) is recommended.

### 6.2 People

- **Staff** sign in to their client, never to the API (decided 2026-11-28, [decisions.md](decisions.md)): a
  client registered to authenticate its users opens a session for the person it signed in, and no staff
  credential reaches the API. `POST /api/v1/auth/sessions` returns
  a short-lived, **opaque** access token **bound to the client certificate** (RFC 8705), so
  a stolen token is useless on another machine. The API looks the token up on every request, so signing
  out or revoking takes effect at once. Refreshing is by the same client only.
- **Patients:** a patient-facing application authenticates patients itself and calls the API as a trusted service with a
  patient-scoped token (OAuth 2.0 token exchange, RFC 8693). The token names the patient's `PatNum` and
  the family members they may act for; the server enforces it on every request. A patient token can
  never reach another patient's data.
- **Shared devices:** a shared device's certificate identifies it; a staff PIN or a patient check-in
  (verified against today's appointments) opens a short session on it.
- PINs on shared devices are verified with a slow hash (Argon2id); no staff password reaches the API.

### 6.3 Authorization

- **Enforced on the server, every request,** using the Open PMS permission model (user groups and
  group permissions, including date limits). The client may hide what a user cannot do, but the
  server decides.
- Service principals (programs acting on their own behalf) get only the permissions they need, listed in their
  configuration.
- **Audit:** every write and every read of patient data is recorded with the person, the client and the
  request ID. Writes also go to the Open PMS security log under the real user, not "user 0".

### 6.4 Credentials

- The API holds the credentials for the systems behind it (database, telephony, messaging,
  payers) in the host's key management (TPM-sealed). None are stored in the database or sent to
  clients.

## 7. Clearinghouse

### 7.1 How Open PMS sends claims today

- A `clearinghouse` row per clearinghouse holds the claim format, a "comm bridge" (how files travel),
  export and response folders, the X12 envelope values, and the login. Payers are routed to a
  clearinghouse by payer ID; a carrier marked "no electronic" prints on paper.
- **The X12 layer is cleanly separate from transport.** The 837 batch is generated as a string; every
  incoming reply (999, 997, TA1, 277, 835) goes through one import routine that works on raw text,
  whatever brought it. Bridges differ only in how bytes move: writing a folder for another program,
  HTTPS posts, SOAP, SFTP, even a modem.
- The bridges with the most features (eligibility, ERA download, attachments) are vendor web services.
  Nothing sends a 276 claim-status request; 277s only arrive unsolicited.
- Every transaction is kept as an `etrans` row with its raw text: acknowledgements match claims by batch
  number, 277s and 835s by claim identifier, and ERAs can post claim payments automatically.
- Paper claims print from the claim form layout, with carrier address labels; attachments are not printed.
- Clearinghouse passwords are stored in the database, encrypted with a key compiled into the program.

### 7.2 Design

- **The interface speaks X12 at the boundary**, wrapped in HTTP resources. Everything downstream in the
  client (the etrans log, acknowledgement matching, ERA auto-posting, benefit import) already consumes
  raw X12, so the client needs a new transport and nothing else. Media type `application/edi-x12`; JSON
  carries only metadata (IDs, status, timestamps).
- **What an implementation does behind it is its own business.** It may forward X12 to a payer network,
  or reach a payer by any other means the payer offers and **build** the 271, 277 and 835 from what it
  gets back. The spec only requires that replies are valid X12 and **echo the identifiers** the client
  matches on (claim identifier CLM01, the GS06 batch number), or matching fails.
- **Versions:** 837 in 5010 (dental, professional, institutional). 270/271: accept both 4010 (what the
  client sends today) and 5010 (`005010X279A1`); the client should move to 5010.
- **Claim status:** an implementation may also send status changes on its own, as unsolicited 277s in
  `reports`, so the client needs no 276 sender to track claims.
- **Slow payers:** eligibility and status may take minutes when a payer answers slowly. Those calls may
  answer `202 Accepted` with a `Location` to fetch, and an event (`clearinghouse.report.available`) tells
  the client when a reply is ready, replacing the client's report polling timer.
- **Routing: electronic, then fax, then mail.** The client sends every claim as an 837, whatever the
  payer. For each claim the implementation uses the best channel the payer offers: electronic where it
  can, fax where the payer takes faxes, mail only when nothing else exists. A claim can be **mixed**:
  attachments a channel cannot carry well go by another one (radiographs lose too much over fax, so a
  faxed claim's radiographs go by mail). `deliveries` records what went where; `mailings` holds what
  must be printed (claim forms, attachments, a mailing label), and the client logs it as a printed claim.
  Faxes are sent through the communication part.
- **Every reply the implementation builds is validated** before the client sees it: X12 syntax, and for
  an 835 that it balances (claim payments, adjustments and the payment total agree), or ERA posting would
  fail.
- **ERA posting can run in the API** as a workflow job (4.8): it turns each 835 into claim payments through
  PMS core. When it does, the client's own automatic ERA posting is turned off for that clearinghouse, so
  nothing is posted twice.
  ERA posting writes claim payments, so it waits for the API's billing engine (section 8); until then the
  client posts ERAs as it does today.
- **Credentials** to payers and networks live with the implementation (in its key management), never in
  the client's `clearinghouse` row. The client authenticates to the API with its certificate.
- **Audit and evidence:** every transaction is kept by the implementation with its raw payloads (and any other evidence of
  what the payer returned), as patient data.

### 7.3 In the Open PMS client

- **Open PMS calls the API as its clearinghouse,** through the places every clearinghouse connection already
  uses (in the program's code, a native comm bridge value, "OpenPMS API"): sending a batch,
  retrieving reports, requesting eligibility (and lifting the gates that allow eligibility only for some
  clearinghouses), attachments, and the clearinghouse setup window. Its enum number is fork-only and chosen
  so a future upstream value cannot collide.
- Users see the same screens as with any other clearinghouse: Send Claims, Get Reports, eligibility from
  the insurance plan, ERAs in Manage.
- For testing, an implementation can also work with the existing folder bridge (837 files out, reply
  files in), which needs no client change but does not support eligibility.

## 8. Moving the Open PMS client onto the API

The client stays thick for a long time. The move is gradual and reversible, area by area.

1. **A new client mode, "API".** Today a business method either runs locally against the database or
   (in Middle Tier mode) is sent to a Middle Tier server. A third mode routes a method to its API
   endpoint **when the server's capabilities list it**, and otherwise runs it locally as before. The
   switch is in the one place every business method already passes through, so no screen changes.
2. **Table by table, one writer.** All the methods that write a table move to the API together. Until
   then the table has one writer, the client. Afterwards it has one writer, the API.
3. **Order: new features first** (owner, 2026-11-29). Features whose data the API owns from the start
   (workflow alerts, the communication part the crm uses, the API's other new parts) come to the client
   before any existing table moves. Existing tables follow: first those other programs most often write
   (patients, appointments, documents, forms), so that each gets a single writer; then insurance and
   claims with the clearinghouse; then the rest. The owner confirms that order when the first table move
   is planned.
   **Per area, office-wide:** an area is switched to the API for the whole office at once; while the API
   is down a routed area is unavailable (no fallback to the database, which would make a second writer);
   a `412` conflict is refused with a message for the user to reload. The client's design is
   OpenPMS-Dental `docs/specs/openpms-api-mode.md`.
4. **Billing writes stay in the client for now.** Writes that change the ledger or insurance, and so need
   the client's billing logic (insurance estimates, the ledger, aging, statements), keep the client as
   their only writer: completed procedures, claims and their claim procedures, payments, pay splits,
   adjustments. The API reads them. Later the API gets its own billing engine, **as part of its workflow
   part**, and those tables move like the others.
   **Treatment-planned procedures are not billing writes:** they touch neither the ledger nor insurance,
   and the client computes their estimates when they are opened. The API may create them, priced from the
   fee schedule (for example, the procedures of a booked appointment type, or a cancellation fee posted as
   treatment-planned for staff to charge or void at the visit).
   An API feature must not turn into work for staff because of this rule: it either does what it can
   within it or waits for the billing engine.
5. **The end state:** workstations hold a certificate, not database credentials. Only the API connects
   to the database. Today every workstation presents the one client certificate it already holds for the
   database (owner, 2026-11-29), registered as the office's workstation client: the API knows a request
   comes from one of the office's workstations, not which one (the computer the client names is for the
   log). A certificate per computer later needs no change to the API.
6. **The Middle Tier server is not extended.** It is not shipped, and its protocol is not a safe
   boundary. This API is the server component the client talks to.

## 9. Open questions

1. ~~Which report endpoints come first~~: superseded 2026-11-28 by the analytics part (4.7) ([decisions.md](decisions.md)).
2. ~~Event retention and webhook retries~~: decided 2026-11-28, 7 days of events; webhooks retried for 3 days ([decisions.md](decisions.md)).
3. ~~Versioning of `comm/` and `clearinghouse/`~~: decided 2026-11-28, together under `/api/v1` ([decisions.md](decisions.md)).
4. ~~Wire-compatible or shape-compatible with Open Dental's API~~: decided 2026-11-28, shape-compatible
   ([decisions.md](decisions.md)).
5. ~~Which parts are public~~: decided 2026-11-28, every interface is public; adapters for particular payers
   or providers stay with implementations ([decisions.md](decisions.md)).
6. ~~The format of the specification~~: decided 2026-11-28, OpenAPI 3.1, spec-first ([decisions.md](decisions.md)).
