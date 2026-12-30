# The simple operations

About 350 tables of the practice's database have the same few operations: **list, get, create, update and delete** of
their rows. They work alike everywhere, so this page explains them once.
[The tables](reference/tables.md) says for each table which of the five it has, who may read and write, its filters, and what its rows
are better saved with. What is a table's own (what a create needs, what an update refuses) stands with its operations, one click from there.

A table has only the operations that make sense for it: a log is only read, and a row that belongs to a record is written with
that record.

## Before you write: is there a save?

A row is often part of something larger: a deposit with its payments, a claim with its procedures. Then the table names an operation
under "Better saved with". That one does what the program's window does: it checks the whole, writes the rows
that belong together, and works out what follows. **Take it wherever it fits.** The simple create, update and delete are for the
rest: a row that stands for itself, or one field of it. In the specification it is `x-saved-by` on the table's schema.

## The five

The examples use deposits: `/deposits`, with the key `DepositNum`.

| | Request | Answer |
|---|---|---|
| **list** | `GET /deposits` | `200`, a page of rows |
| **get** | `GET /deposits/{DepositNum}` | `200`, the row, with its `ETag` |
| **create** | `POST /deposits` with `Idempotency-Key` | `201`, the row as stored, with its `ETag` and its address in `Location` |
| **update** | `PUT /deposits/{DepositNum}` with `If-Match` | `200`, the row as stored, with its new `ETag` |
| **delete** | `DELETE /deposits/{DepositNum}` with `If-Match` | `204`, without a body |

They are named after the table: `listDeposits`, `getDeposit`, `createDeposit`, `updateDeposit`, `deleteDeposit`. In
[`dist/openapi.yaml`](../dist/openapi.yaml) each is complete and marked `x-simple: list` and so on, so a client can make its code for all of them from one pattern.

### List

```json
{"Items": [ ... ], "Next": "/api/v1/deposits?Offset=100&Limit=100", "ServerDateTime": "2026-03-10T16:02:11Z"}
```

- **Pages:** `Offset` is how many rows to skip, and `Limit` how many to answer (100 when left out, at most 1,000). Or follow `Next` until it is `null`.
- **Filters** stand in the table's row. Several together all have to hold. A filter named after a field takes that value (`ProvNum=4`); one in the plural takes several,
  separated by commas (`DepositNums=17,18`), at most 1,000; one with `From` or `To` takes a day, which counts whole. A filter marked "No index" is slow alone: use it beside another. For a
  generator, `x-filter` says what each compares.
- **Only what changed:** where a table has the filter `DateTStamp`, send the `ServerDateTime` of the last answer and get what changed since. Rows deleted meanwhile
  are not in it; events tell of those.
- **A clinic:** `ClinicNum=0` is rows without a clinic.

### Get

Keep the `ETag`: an update and a delete ask for it. With `If-None-Match` and that `ETag` the answer is `304` without a body while nothing changed.

### Create

Send the fields you have. A field left out takes the default that the program gives it, and the answer has the row as it was stored. Fields marked "read-only" are the server's; one marked "set on create only"
can't be changed later.

`Idempotency-Key` is a value of your own, new for each row. When no answer came, send the same request with the same key: it is not done twice, and you get the first answer ([more on retries](guide.md#5-writing)).

### Update

Send only the fields that change; the others keep their value. `null` empties a field.

### Delete

A row that others use is not deleted: `409` `in_use`, with the first of them. Where a table has no delete, its rows are kept, hidden or closed by a field.

## When it is refused

Every refusal is a [problem](guide.md#6-errors) with a `code`.

| Status | What happened | What to do |
|---|---|---|
| `400` | The request is invalid; `errors` names each field | Correct it |
| `401` | No valid certificate or token | Sign in again |
| `403` | Not permitted: the permission is missing, or it doesn't reach that date or clinic | Tell the user |
| `404` | No such row, or not one you may see | |
| `409` | It conflicts with what is there: in use, or being saved by somebody else at this moment | Read again, then decide |
| `412` | The row changed since you read it | Read it again, make your change again, send it with the new `ETag` |
| `422` | Understood, but not allowed as things stand, or an `Idempotency-Key` used for another request | Show the text |

## Who may, and what follows

- **Permission:** any one of those in the table is enough. Some operations ask for more in certain cases, and their description says which.
- **Events:** a create, an update and a delete are told to everyone who may read the row, as `deposit.created`, `deposit.updated` and `deposit.deleted`, with the row's key and never its contents
  ([events](guide.md#7-events)).
- **The rest is as the program does it:** the security log under the user's name, the histories, the signals to other workstations.
