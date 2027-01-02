# What the specification covers, and its design in brief

Of the 2,561 operations twelve are given up and stay only so that `v1` never loses one: those that changed the wiki. Server 1.1.1 implements 2,441 of the
other 2,549; each of the remaining 108 stands with its reason in the server's
[`not_served.txt`](https://github.com/Marysville-Dental-Center/OpenPMS-Dental-API-Service/blob/v1.1.1/crates/api/tests/not_served.txt).

As of January 1, 2027:

| | |
|---|---|
| Paths / operations | 1,909 / 2,561 |
| Schemas | 3,251 |
| Event types | 1,010 |
| Open PMS - Dental tables | 457: 349 served by PMS core, 106 left out with a reason, 2 not yet decided ([coverage](coverage.md)) |

## What it covers

| Part | Paths | Operations | Serves |
|---|---:|---:|---|
| PMS core | 1,556 | 2,127 | The practice management data in Open Dental's shape: patients and families, appointments and schedules, insurance and claims, the ledger, procedures and treatment plans, clinical records, documents and sheets, tasks and notes, users and security, setup, EHR, and the rest of the program's tables |
| Scheduling | 37 | 50 | Booking rules as data, open times, bookings, requests staff confirm, the waitlist, one-time booking links |
| Forms | 10 | 17 | Which forms and consents are due, filling and signing them, archived signed PDFs |
| Patient | 26 | 32 | A patient's own self-service (under a patient token), and intake of new patients |
| Front desk | 25 | 30 | Shared devices and their short sessions, check-in, the day's schedule |
| Communication | 54 | 73 | Contacts and prospects, notes, the follow-up inbox, calls, recordings and voicemail, texts, email, fax, opt-outs, softphone settings |
| Clearinghouse | 35 | 40 | The connectors to clearinghouses, claims and replies as X12, eligibility, routing electronic → fax → mail, payers, evidence |
| Workflow | 53 | 62 | Reminders, recalls, follow-ups and other scheduled work, configured from the client; runs with reasons; alerts staff see |
| Speech | 21 | 26 | Dictation jobs and the transcription queue, live phrases, structured drafts from transcripts (off until turned on), consent to record a conversation |
| Identity and audit | 26 | 33 | Certificate-bound sessions and tokens, permissions, the practice's security log |
| Analytics | 10 | 13 | Business metrics as defined measures (104 so far), with groupings and filters, the practice's target for a metric, and the patients behind a number as a separate, audited permission; never SQL |
| Reports | 6 | 6 | The practice's standard reports (70 so far) in one form: each with its choices, its tables, groups and sums, and a graph's numbers; a long one runs on, and its rows come in pages |
| Reference | 2 | 2 | The lists a client keeps in memory, in one answer |
| System | 36 | 37 | Health, capabilities, the event stream, the settings catalog, the program's releases, the state of the backups |

134 operations are **billing writes** (they change the ledger or insurance); see the [proposal](proposal.md#8-moving-the-open-pms-client-onto-the-api), section 8.

## The design in brief

- **Shape-compatible with Open Dental's published API:** its resource names, its field names (the database
  columns), its verbs and paging; but real JSON types and `null`, times with the practice's offset,
  structured errors, `ETag`/`If-Match`, idempotency keys and per-user identity.
- **One authoritative service per kind of data.** The server is the only one that opens the practice's database; the Open PMS client and
  every other program go through it.
- **Security:** every client has a certificate (mutual TLS); people get opaque, certificate-bound tokens;
  permissions are checked on the server for every request, with Open PMS's own permission model; every
  write and every read of patient data is audited. Credentials are never returned.
- **No arbitrary SQL**, anywhere.
- **Events:** a Server-Sent Events stream.
- **Partial implementations are fine:** `GET /capabilities` says which parts and resources a server has.
