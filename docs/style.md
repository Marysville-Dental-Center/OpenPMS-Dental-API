# Writing the specification

How the OpenAPI files are written. Everyone who edits `openapi/` follows this; `tools/check.py` enforces
what it can. The design behind it is in [proposal.md](proposal.md) and [decisions.md](decisions.md).

## Files

| Path | What it holds |
|---|---|
| `openapi/openapi.yaml` | The root: `info`, `servers`, `security`, `tags`. Paths and components come from the part files |
| `openapi/common.yaml` | Shared components: parameters, headers, responses, the problem schema, security schemes |
| `openapi/<part>.yaml` | One file per part: `system`, `auth`, `audit`, `scheduling`, `forms`, `patient`, `frontdesk`, `comm`, `clearinghouse`, `workflow`, `payments`, `analytics`, `reports`, `reference` |
| `openapi/reports/<Report>.yaml` | One file per report of the catalogue (`listReportDefinitions`) |
| `tools/catalog/<domain>.yaml` | The PMS core catalog: one entry per core resource (its table, operations, filters, actions, permissions) |
| `openapi/core.gen.yaml` | **Generated** from the catalog and the Open PMS table classes by `tools/gen_core.py`. Never edit by hand |
| `dist/openapi.yaml` | **Generated** single-file bundle of everything, by `tools/bundle.py`, for code generators and readers |

Each part file is a fragment with these top-level keys: `x-tags` (its tags, each with a description),
`x-events` (the event types it emits), `paths`, `components`, and `webhooks` if it has any.

## Events

Every event type a part emits is declared in its `x-events`, as
`{Type, Resource, Description, Permission}`: `Type` is `<noun>.<past-tense verb>` in lowercase
(`appointment.confirmed`, `comm.call.ringing`, `workflow.alert.raised`); parts prefix the noun with the
part (`comm.`, `clearinghouse.`, `workflow.`, `scheduling.`...). Core resources get `created`, `updated`
and `deleted` from the generator; an action that changes a record emits `<noun>.updated` unless the
catalog names a more specific event. The bundle lists them all under `x-events`; `GET /events/types`
serves the same list.

## References

- Inside a part file: `#/components/schemas/CommContact`.
- To shared components: `common.yaml#/components/responses/NotFound` (likewise `parameters`, `headers`,
  `schemas`).
- To a core schema: `core.gen.yaml#/components/schemas/Patient`.
- Never reference another part's file directly. If two parts need the same schema, it goes in `common.yaml`.

## Names

- **Paths:** lowercase; core resources use Open Dental's plural names (`/patients`, `/claimprocs`); the other
  parts use their prefix and lowercase plural nouns (`/comm/contacts`). An action on a resource is a
  PascalCase sub-path: `POST` when it changes something (`/appointments/{AptNum}/Confirm`), `GET` when it
  is a computed view (`/appointments/Slots`).
- **Path parameters** are named after the key column (`{PatNum}`, `{AptNum}`); in the new parts, after the
  resource (`{ContactNum}`), always an integer.
- **Fields:** PascalCase. Core fields are the database column names exactly. New parts use the same style
  (`ContactNum`, `DateTimeStart`, `IsHandled`). Keys end in `Num`, foreign keys repeat the key's name.
- **The one exception to both:** `/grouppermissions` (written by hand in `auth.yaml`, core-style path, tag and
  schema names) is keyed by the string `GroupPermKey` (`grouppermission-345`, `forkgrouppermission-12`), not an
  integer ending in `Num`: its rows live in two tables that number their rows independently, so no integer names
  a row without an invented encoding, and a key that is not a number is not named as one (decision 2026-12-12).
- **Two path parameters that are no number:** `{Report}`, the name of a report in the catalogue, and `{RunId}`, a report's run. A run is only in the server's memory, so
  a number that begins anew with each start could name another run than the one meant. It is a random text, and no other run ever has it (decision 2026-12-27).
- **Schemas:** core schemas are the table class names (`Patient`). Every other schema starts with its part's
  prefix, so names never collide in the bundle: `Comm`, `Clearinghouse`, `Workflow`, `Scheduling`, `Forms`,
  `Patient` → `PatientMe`, `Frontdesk`, `Auth`, `Audit`, `Payments`, `Analytics`, `Report`, `Reference`, `System`.
- **operationId:** camelCase verb + noun, unique in the whole API: `listPatients`, `getPatient`,
  `createPatient`, `updatePatient`, `deletePatient`, `confirmAppointment`, `listCommContacts`.
- **Tags:** one per resource group; core tags are the domain names in the catalog. Each stands in exactly one of the subjects, `x-tagGroups` in
  `openapi/openapi.yaml`, by which the reference is ordered; a new tag gets its place there.
- **Enums:** string values with the enum member's name (`"Scheduled"`). A flags enum is an array of names.

## Before a new operation

The number of operations stays manageable (owner, 2026-12-29). A small question gets none of its own. What is wanted is looked for in this order:

1. the plain operations of the table (list with its filters, get, create, update, delete);
2. a member, a filter or a part of an operation that exists;
3. one read for a whole screen;
4. one action for a whole save, or one operation with a closed list of kinds for many small acts of one sort.

How somebody finds what is there: [the four steps](guide.md#finding-the-right-operation).

A new operation comes only when none of these can do it, and its row in [decisions.md](decisions.md) says why.

## Every operation has

- `operationId`, `summary` (a short imperative sentence), `description` where behaviour needs explaining,
  `tags`.
- `x-since: "1.0"` (the API version that added it).
- `x-permission`: the Open PMS permission(s) the server checks, as a list of `EnumPermType` names (any one
  suffices), or `[]` when any signed-in user may call it. An operation for patient tokens is marked
  `x-patient-scope: true`: with `x-permission: []` it is for patient tokens only, and reaches only the
  token's patient and the family members they may act for.
  At least one of them must be one the program's Security window can grant (`tools/grantable.txt`, generated): the
  program has permission names it only writes in its security log, and an operation that asked for one of those alone
  would refuse everyone an administrator never gave every permission. `tools/check.py` refuses a new one;
  `tools/ungrantable-known.txt` lists those still to be corrected and only gets shorter.
- `x-signer` on an operation that another person than the signed-in user may sign (catalog `signer`): `1` takes
  `Openpms-Signer`, `2` that and `Openpms-Signer2`, `required` always has the first, `many` takes several
  persons in the first. Every other operation refuses the headers with 400.
- `Openpms-Signal-Nums` on an answer (catalog `signal_header`): the refresh signals the operation wrote, where the body does not
  give them (`SignalNums`), such as a 204. Another fact a 204 has to tell goes the same way, in a header of its own (catalog `answer_headers`).
- `x-billing-write: true` on a write that changes the ledger or insurance (proposal section 8), and
  `x-billing-write-when` with the condition when only some calls are (for example "when the broken
  appointment is charged").
- Responses: the success response, then `$ref`s to the shared error responses that apply, and always a
  `default` that refers to `common.yaml#/components/responses/Problem`.
- Writes: `POST` creates return `201` with the object and a `Location` header; `PUT` updates send only the
  fields to change and require `If-Match`; `DELETE` requires `If-Match` and returns `204`. Every `POST`
  accepts `Idempotency-Key`, but one that only reads (`x-reads-only`). An action that changes an object the client read first (catalog `if_match: true`)
  also requires `If-Match` and answers 412 when the object moved; one whose result the client edits later
  (catalog `etag: true`) carries `ETag`.
- **Lists saved whole** (2026-12-22): where the program saves a list as one (its `Crud.Sync`), the catalog entry's
  `whole_list:` adds `GET /<resource>/All` (every row, hidden ones too, unpaged, with one `ETag` for the list) and
  `PUT /<resource>` (`If-Match` that `ETag`; the list as it is to be, with what the program's window saves beside it), so
  a client never saves a list row by row. A list has no greatest number of rows: the program reads and saves it whole.
- **An operation given up** (2026-12-23): `v1` changes only by addition, so an operation that was published and is not going to be served
  stays, `deprecated: true` and `x-not-served: true`, and its description says why. The catalog entry's `retired:` gives the reason for its
  `create`, `update` or `delete`, an action's `retired:` its own. An operation that was never published is simply left out.
- **What becomes stricter** for an operation that a version of the service already served stands in `tools/stricter.tsv` with an operation that the same version serves
  first; the end of the description then says from which version it holds.
- **An operation taken out** has a line in `tools/taken-out.tsv` with its reason and what does the work instead, and its name is never used again. Two decisions of the owner allowed it. Before the first version of the
  program that uses the whole API was released (until 2027-01-01), one that **no release had ever served** could go (2026-12-29: `never served`, `planned`). And on 2027-01-01 those went that **nothing uses** (`unused`):
  no released version of the program calls it or asks for its name, and no other client uses it or plans to. A schema, a member, a value or an event type that a release answers with never goes, nor does an operation
  that anybody is known to use. Taking out more needs a decision of its own. A server answers `410` `operation_removed` for an `unused` one ([guide](guide.md), section 8).
- **A question never goes into an operation that writes** (2026-12-27): an operation without a body never gets a member or a parameter that keeps it from writing (`PreviewOnly`, `CountOnly`), nor one that narrows what it writes: a version that does not know it would write.
  The question is a read of its own, which an older version answers with 404. Where an operation has a body, such a member's description says from which version it holds, unless every version that serves the operation refuses members it does not know.
- **An update sent again** (2026-12-22): a `PUT` that lists `Idempotency-Key` (catalog `keyed_update: true`, and every list
  saved whole) answers a retry with the first response in place of a `412` for the client's own change. In these operations a
  field sent as it is served is no change: it is neither checked nor written.
- **A simple operation** (2026-12-29): the list, get, create, update and delete that `tools/gen_core.py` makes from a catalog entry's `ops:` carry `x-simple: list` and so on; nobody writes it by hand. What
  holds for all of them stands once in [simple-operations.md](simple-operations.md) and not at each; `tools/check.py` asks that they keep to it. A description says only what is the table's own.
- **What a row is better saved with** (2026-12-29): `x-saved-by` on a table's schema names, for `create`, `update` and `delete`, the save that writes the row as the program's window does. The generator writes it for a
  `tree:` and a `whole_list:`; every other pair stands in the catalog entry's `saved_by: {create: [saveDeposit], update: [saveDeposit]}`. Whoever adds a save adds its pair.
- **Files** (2026-12-23): a file comes in as `multipart/form-data`, a JSON part and a `File` part (catalog `multipart:`), and goes out as its bytes with `ETag`
  and `Range` (catalog `file: true`). An operation that needs the file store (catalog `store: true`) answers 503 `store_unavailable` with `Retry-After` when it is away, and has written nothing.
- **Moving rows in a list** (2026-12-22): the catalog entry's `reorder: <field>` adds `POST /<resource>/Reorder`, which sets
  that field, a row's place, on the rows sent (`Items` of key and place). The client sends only the rows that move; places may
  have gaps, so it also serves lists of fixed positions. Rows already in place are not written.
- **A record saved with its rows** (2026-12-22): where the program's window saves a record together with the rows below it (a
  prescription template and its alerts), the catalog entry's `tree:` adds `GET /<resource>/{key}/Whole` (the record with those rows, and
  one `ETag` for them all) and `POST /<resource>/Save` (`If-Match` that `ETag`, unless the record is new; the record and its rows as
  they are to be). `children:` names each list (`as`), its class (`table`), the column that names the record (`parent`), and what a
  save does not take (`exclude`, such as a place counted by the server); lists may have lists below them. `whole:` and `save:` add
  what is not a column; `answer:` what only the save's answer tells (`MovedFromPatNum`), which is no part of the `ETag`. Such a resource has no
  create or update of its own, and its rows are only read.
- **Ledger saves** (2026-12-24): a save that changes the ledger writes several tables that roll nothing back. So the server keeps each one in a
  table of its own: the operation, the user, the steps done, and the numbers of what they wrote, never a note, a name, card data or a
  token. An amount is in it only as part of a security log entry or a row that is still to be written; it is removed when that
  is written. `Idempotency-Key` is required (400 without it), and the key is the save's name for as long as it is kept, not for 24 hours. The same
  request sent again finishes a save that stopped, from the step it reached, and writes nothing twice; the same key with another request is 422. A step whose
  outcome is not known is looked up before it is done again. The checks come first and write nothing; then come the steps, in the
  order the operation's description gives. The problem on a stop is `save_stopped` (500, or 503 with the database away) with `stopped`: `LedgerSaveNum`, `StepsDone` and
  `StepsMissing`. A finished save is kept 90 days, a setting of the implementation, and a retry is answered with what it wrote. An unfinished one is
  kept until it is finished or a person settles it (`listLedgerSaves`, `settleLedgerSave`), and raises an alert. One that finds that another
  request entered the same since is 409 `entered_since`: a person says whether one was meant or two. A save takes the lock of
  every family whose account it writes, lowest guarantor number first; one that can't have it in time is 409 `record_busy` and has written nothing. The aging is the last step: if
  only it fails, the save is answered as done and the aging is worked out later. Where the server has everything the save needs (an
  approved card transaction), it finishes a stopped one by itself.
- **Card transactions** (2026-12-24): a card is charged by the client, and the server knows of it before the processor does: `startCardTransaction`
  checks everything that could refuse the payment, `sendCardTransaction` comes just before the request, `recordCardTransactionResult` with its
  answer. An approval is stored before anything is written to the ledger and is never refused, but
  it is written by itself only when the client that started the transaction reports it, else a person settles it; one whose outcome is not known is never sent
  again and waits for a person. The table "What a stop leaves" in `recordCardTransactionResult` holds for every operation that writes a payment for a charge.
  One that the server sends itself (`RunBy`, 2026-12-28) is run with `runCardTransaction` instead of the last two: sent once, whoever calls again, and never by the client.
- **An answer with a secret** (2026-12-24): where an answer has to hold a token (`x-secret: true`), the answer kept for `Idempotency-Key` is without it,
  and it is read again for the same request sent again. A secret in a request is left out of what is kept and of the request's fingerprint; everything else is in it, so
  the same key with another amount is still refused (422). No secret is in a log, an error or an event.
- **`x-secret: true`** (2026-12-28) stands at every member that carries a password, a key, a token, a PIN or an address with a sign-in in it, in a request as in
  an answer: a client never logs or keeps it, and shows it only where the operation is made for that. `tools/check.py` asks for it by the member's name.
- **How new an answer is** (2026-12-27): `Openpms-As-Of` holds for every operation and is not listed at each (`common.yaml`, header `AsOf`). A GET whose
  answer does not come from the practice's records at that moment (a live call list, a sound file from the phone system, figures worked out earlier) has
  `x-as-of: none`.
- **Has it changed** (2026-12-27): `If-None-Match`, 304, `ETag` on every GET that answers JSON, `Server-Timing` and compression hold everywhere and are not listed at
  each operation (`common.yaml`: `IfNoneMatch`, `NotModified`, `ServerTiming`; the last never for a patient's token or without a sign-in). A file's operation says it in its own words.
- **What makes a screen out of date** (2026-12-27): `x-changed-by` on a GET that is a screen, or on a POST with `x-reads-only` that is one: `Events`, a list of `{Types, By}`, and optionally `Also` and
  `Preferences`. `Types` are event types or families (`patient.*`). `By` is `PatNum` (the answer then has a required member `Covers`, the schema of common.yaml; only `getFamilyModule` has a bare list, and it stays; or the operation is about
  the one patient in its parameter `PatNum`), `Day` (the operation takes a date), `ClinicNum` (it takes a clinic), `TaskListNum` (it takes a task list, or its answer has the member `TaskListNums`, the lists it shows, 0 for
  the main trunk; compared with the event's `TaskListNums`; `null` in the answer or in the event is any list), `EmailAddressNum` (it takes one mailbox, in a parameter or in the body;
  compared with the event's `EmailAddressNums`, where an empty list is none and `null` or left out is any), `UserNum` (the answer has the member `UserNums`, the users
  whose marks it shows; without that member it is the caller; compared with the event's `UserNum`; `null` in either is any user), `Key` (the operation is about the one record in its path;
  compared with the event's `Key`, so for types of that resource) or `All`. A type may stand twice with a different `By`:
  it concerns the screen when one of them fits. An entry with `When`, a list of names, counts only while one of them holds: a query parameter of the
  operation, sent with another value than its default, a yes-or-no preference of `Preferences` that is on, or, where the server chooses the parts of the answer, one that its member `Parts` names. It is for a type that nearly every save of the
  day sends, and that matters to the screen only when it is asked so. An entry with `With`, the name of a query parameter that takes several numbers, need not be answered
  by asking for the whole again: the events' `Key`s in that parameter are enough, and what is asked for and is not in that answer is not on the screen any more. `Also` has `Date`, `Clock`, `Rights`, `NewRows`, `Preferences`;
  `Preferences` then names them. **`NewRows`** is for a list that staff work down: its entries compare the patients of its rows, and a row that newly belongs
  in it comes without any of them. A list that took every save for a change would always say that it is old, and nobody would look any more. Its description says so, and
  that whoever opens or refreshes it asks the server and never shows a kept answer alone. In every other screen that would be an entry too few. **Every reader of the screen must hear of each type:** by the event itself, or, where its permission is another than the
  screen's, by `system.screens_changed`, which then stands in the list, `By: PatNum` where the screen compares patients. An event's permission is never widened
  for a screen, as its type tells something already. A type too many costs a request, one too few leaves an old screen: in doubt it goes in. Such a GET always answers with
  `Openpms-As-Of` (503 where the server can't tell the number), so it has no `x-as-of: none`. A row, or a list of one table's rows, has none: its events are those of its resource. Two lists of rows are screens (catalog `list_changed_by`): `listPayments`, which a window keeps, and `listProcedures`, whose rows say more with `ProcNums`. They compare patients only for a client that asks by patient, or by `ProcNums`: asked otherwise, the answer has no `Covers`, and every event of its types concerns it. One row is a screen only with a part of it that is asked for (catalog `get_changed_by`): `getPatient` with `Parts`. The lists in memory have theirs in `x-lists`.
- **A save that answers with its screen** (2026-12-27): `x-screens` on a save lists the GETs it can answer with (`operationId`s, a POST with `x-reads-only` among them; catalog `screens` on an action, or by
  `create`, `update`, `delete` and `save` (of a record with its rows) on a resource; `changed_by` is a screen's `x-changed-by`). The save then takes the
  parameter `Openpms-Screen` (`common.yaml`, `Screen`), answers an object or 204, and lists `422`. Its answer may have a member `Screen`
  (`ScreenResult`), sent only when a screen was asked for; where it answers 204 it also lists `200` for that. `tools/check.py` checks it, and that such a save has no `x-as-of: none`. Of a read by POST
  the header takes the members of the body, but none with `x-personal: true`: a free text is one, as a header may be logged where a body is not.
- **Lists in memory** (2026-12-27): `x-lists` on `getReferenceData` is the table of the lists a client keeps: `Name` (also in
  `ReferenceListName`, in the same order), `Row` (the schema of a row), `Order`, `Without` or `Fields` (fields left out, or the only ones), `Rows`
  (which rows, in words), `WithoutRows` (the rows left out by name, for a client to read) or `OnlyRows` (the only ones), `PerUser` (depends on who asks) and `Events`. `WithoutRows` of the
  preferences has every credential of `tools/catalog/preferences`, but for one of which `Prefs` says only whether it is switched on (`ONLY_WHETHER` in `tools/check.py`). A list holds no secret, and a field that only a few windows need is left out; all its events
  are for every signed-in user; one whose own events are not has a type `referencedata.<list>.changed`, which names no row. `tools/check.py` checks all of it.
- **A read by POST** (2026-12-27): `x-reads-only: true` (catalog `reads_only: true`) on a POST that only reads and is no GET because what it is asked is
  personal (a name, a phone number, a birth date): a URL is kept in the logs of servers and proxies, in traces and in error reports, a body is not. It is a read in
  everything else: no `Idempotency-Key`, no event, nothing kept, `Openpms-Background` and `Openpms-As-Of` as on a GET, and a client may send it again
  whenever no answer came. Its answer has `Cache-Control: no-store` and no `ETag`. When the client gives up, the server ends the work. **What stands in the body goes into no log, no trace, no
  `Server-Timing` and no error's text:** a 400 or 422 names the field and never its value. It pages by `Offset` and `Limit` in the body and says `HasMore`, as a link to
  the next page could not hold the body. `tools/check.py` checks that it has nothing of a save.
  **`runReport` differs in three points:** its run outlives the request, so a client that gives up ends it with `cancelReportRun`, and the server does so when nobody has asked for two minutes; the
  result is kept in memory for its caller alone; and it is paged by `listReportRunRows`.
- **A report** (2026-12-27) is an entry in the catalogue and no operation: one file, `openapi/reports/<Report>.yaml`, that nobody else's report touches. It has the members of
  `ReportDefinition`, and `tools/bundle.py` fills in what is left out (`Default`, `When`, `Category`, `Values`, `ValueKinds`, `Conditions`, `DefaultPreference`, `AllProviders`, `Only`, `GroupBy` null; `IsLogged`, `IsList`, `IsSum`, `MayBeEmpty`, a condition's `TakesDates` false; a total's `Kind` `Money`; lists empty).
  `tools/check.py` checks it.
  - `Report` is the `InternalName` of the menu's entry without `OD`. A report that isn't among the menu's stored entries is named after what it lists, and its `Entries` are empty. Where one entry opens several reports, an option `View` says which. Where several entries open one report, they all stand in `Entries`, and an entry that
    opens it with fixed choices says so in `Only`: a grant for it gives no other.
  - `Permissions` are those of the program's window, and nothing is added: `Reports` only where the window asks it. `IsLogged` says whether the program writes a line for it.
  - An option is named after what it does (`ByFamily`, `IncludeUnearned`, `ExcludeInactive`), and its default is what the program's window shows when it opens. `Choice` for one of several, never two that exclude each other.
  - A column is a fact, not a word: the number of a provider, a clinic or a definition, and a state's code. A person's, a carrier's or a referral's name comes as text beside the number. Every table has the key of
    what a row is about, with `PatNum` where it is a patient's.
  - The same column has the same `Key` in every report: `PatNum` and `Patient`, `ProvNum` (`ProvNums` for several), `ClinicNum`, `Date`, `Amount`.
  - `Order` ends with a key, so that two runs over the same records have the same rows in the same places. A table with `GroupBy` begins its order with that column, or with its name or its place in a list (`ClinicName`, `ClinicOrder`, `CategoryOrder`, `AccountOrder`) and then the column. A column that is sorted from the largest to the smallest has a `-` before it.
  - A sum over several tables is a `Total`: a client works out no figure.
  - **A report with columns and conditions of the user's own choice** has them as options of its own (`Fields` of the kind `Choices`, `Where` of the kind `Conditions`), and no text of anybody becomes part of a statement. The numbers of the
    row's records are always its first columns and aren't among `Fields`. Each run has its line in the audit trail, and the `Description` says so. One that is opened from a list takes the numbers of its rows
    (`Numbers`) and is named after them (`RecallsRaw`).
  - A new column is added at the end, with `When` if not every client gets it. A client finds columns by `Key`, never by place.
- **Nothing personal in a URL** (2026-12-27): `x-personal: true` on a query parameter that takes something personal of a patient or another person: a name, a phone
  number, an address, an e-mail address, a birth date, a Social Security number, a member ID, a file name, free text. `tools/personal.txt` decides it, by the parameter's name and the column its
  filter compares, so nobody decides it at each operation; the generator sets it in the core, a hand-written part writes it. On a member of the body of a read by POST it says that `Openpms-Screen` doesn't take it. **A GET gets no new one:** the operation is a read by
  POST. The published ones stay in `v1` and are listed in `tools/personal-in-url.txt`; a client's generator should leave these parameters out and use a read by POST.
  IDs, a patient's number among them, are not personal in this sense.
- **What a filter compares** (2026-12-27): `x-filter` on each filter of the core's lists, so that a client can make its queries from the specification:
  `Column` (a field of the row), `Compare` and `Key`. `Compare` is `Equals`, `In` (several values, comma separated), `From`, `To` (a day counts whole, a
  time itself), `Before`, `After`, `StartsWith`, `Contains`, `IsSet` or `IsNotSet` (true and false; a column is not set when it is empty, 0 or a date
  before 1880). `Key` is the index of the program's table that begins with the column, `small` for a table whose rows a client may hold in memory
  (`x-lists`), or `none`. A filter that is more than one comparison has `x-filter: Special` and says in its description what it does. A list whose rows are
  not in the program's database has none. What a list leaves out by itself stands in the list's description. `tools/gen_core.py` writes it: a filter named
  after a column is `Equals`, all others stand in `tools/filters.tsv`. A new filter with `Key: none` is refused by `tools/check.py`; those that were
  published before are in `tools/filters-without-key.txt`.
  A list takes up to 1,000 keys in one parameter, so **a request's address may be up to 32 KB**: a server takes one of that length over every version of HTTP it speaks, and
  what a practice puts in front of the server must let it through.
  In the catalog a filter for several values is only its name (`PatNums`), with its line `In` in `tools/filters.tsv`: parameter and description are made from the column.
- **In use** (2026-12-22): a delete refused because other records use the row is `409` `in_use`, with `count` and the first
  of those records in `detail` and `references`. A name is only ever in `references`.
- Single-object responses carry `ETag`. Lists return the envelope `{ "Items": [...], "Next": ..., "ServerDateTime": ... }`.

## Field descriptions in the core catalog

Core field descriptions come from the Open PMS table classes' comments. Where a comment names a vendor or
product, or says nothing useful, write a better one in the catalog entry's `field_descriptions:` map
(`{Field: "text"}`); it replaces the generated text. Fields that exist only for one vendor's product go in
`exclude:`.

A value the server works out when reading, with no column of its own (the name the program shows for a user),
goes in the entry's `computed:` map (`{Field: schema}`); it is read only and marked `x-computed: true`, and an
implementation reads it some other way than as a column. A field that is written with the row but kept in a table of its
own beside it (an auto note's procedure codes) goes in `beside:`, the same map, and is marked `x-beside: true`.

A list whose rows can have more when it is asked for has `parts:` in the catalog entry (`{Name: what it is}`): the parameter `Parts`, which is no filter and has
no `x-filter`. What it adds stands in `computed:` and says there that it comes only with it.

A field that a read answers only to some callers goes in the entry's `left_out_without:` (`permission`, `fields`, and in `own`
whose row is answered whole without it). It is marked `x-left-out-without: <Permission>`, and its description says so. Left out
means missing, never blank or zero, so such a field is never `required`; a write that does not name it leaves it as it is.

A field that is answered as a mask, which its dashes make longer than the column, has that length in `mask_lengths:`
(`{Field: length}`). The bodies take it too, so that a client can send back what it read, and say what is stored at most.

## Values

- Dates `format: date`; date-times `format: date-time` with the practice's offset (RFC 3339); new records the
  API owns use UTC (`Z`). Durations as `HH:MM:SS` strings (`format: duration-hms`).
- Money: `type: number`, `x-money: true`, at most two decimals.
- "No value" is `null`: declare the field `type: [<type>, "null"]`. Never invent sentinel values.
- IDs: `type: integer`, `format: int64`.
- Free text is `type: string`. Its limit comes from the column it is stored in (`tools/column-widths.tsv`): `maxLength` in characters, or
  `x-max-bytes` for a `text` column, which holds 65,535 bytes. `gen_core.py` gives it to the fields of a table, and to a request's own field with
  the name of a column of its resource's table. One that goes elsewhere names its column in the catalog, `x-column: claimtracking.Note`. A field
  marked `x-any-length: true` holds another system's text, which is shortened and never refused.
- A text of several lines may come with `\n`, `\r\n` or both. The API stores notes and the other fields that the program keeps with `\r\n` in that
  form, where a line end counts as two signs of the limit, and answers them so; every other text stays as it was sent. Other line ends alone
  are no change: not of a field that is sent back, nor of a `ValueOld`.
- Examples use synthetic data only: fictional patients, 555-01xx phone numbers, example.com addresses.

## What never appears

- Credentials: passwords, password hashes, keys, tokens, stored secrets. Excluded from every schema.
- Anything tied to one office, one vendor or one payer: the specification is practice-neutral, and adapters
  for a particular payer or provider belong to implementations.
- A way to send SQL.

## Checking

```sh
python3 tools/gen_core.py      # regenerate openapi/core.gen.yaml from the catalog and ../OpenPMS-Dental
python3 tools/bundle.py        # write dist/openapi.yaml
python3 tools/check.py         # structure, references, naming and the rules above
```

`gen_core.py` ends with an error for what a catalog entry says and nothing uses (`tools/told.py`): a misspelled key, a key for an operation
that the resource hasn't got or that the key doesn't work for, a name that is no field, a second text for one event. So nothing that was
written is missing from the specification without a word. Only the permissions and the names of a record may stand there ahead.

To check only your own files while others are editing theirs, write to a scratch directory:

```sh
python3 tools/gen_core.py --catalog tools/catalog/<yours>.yaml --out /tmp/<you>/core.gen.yaml
python3 tools/bundle.py --parts system common core.gen <your parts> --core /tmp/<you>/core.gen.yaml --out /tmp/<you>/openapi.yaml
python3 tools/check.py /tmp/<you>/openapi.yaml --assume-core
```
GitHub Actions on this repository also run Spectral (`.spectral.yaml`) and a breaking-change check (oasdiff)
against `main`.
