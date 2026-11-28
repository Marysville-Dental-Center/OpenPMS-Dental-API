# OpenPMS-Dental-API: working notes for Claude

The public specification of an HTTP API for Open PMS - Dental (`../OpenPMS-Dental`), licensed GPL v3.
The repository is new: the spec format (OpenAPI is the likely choice) and the API's scope are not decided
yet. Ask before assuming them, and record each decision here once it is made.

## Hard rules

- **Public repository, practice-neutral.** No practice, person, server, host or developer-path names in
  tracked files, and nothing about a particular office's status or plans: the same rule as OpenPMS-Dental.
- **Synthetic data only** in examples: fictional patients, 555-01xx phone numbers, example.com addresses.
- The API is over Open PMS - Dental's database, which keeps Open Dental's schema. Describe resources from
  that schema and the OpenPMS-Dental code, not from guesses. It is not Open Dental's own REST API, which
  Open PMS - Dental does not ship.
- The implementation lives in a separate repository; keep this one to the specification and its docs.
- Commit and push straight to `main`.
