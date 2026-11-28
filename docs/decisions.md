# Decisions

Accepted decisions about the API, newest first. Proposals are in [proposal.md](proposal.md) until accepted.

| Date | Decision |
|---|---|
| 2026-11-28 | **Protocol and format.** REST with JSON over HTTPS; events as Server-Sent Events and signed webhooks. Described in **OpenAPI 3.1**, YAML, one file per part (core, comm, clearinghouse, workflow), written **spec-first**: implementations are tested against the spec, not the spec generated from an implementation. CI on this repository lints the files against the conventions (Spectral) and fails a change that breaks `v1` (oasdiff). Later options, not now: OpenAPI 3.2 (for describing event streams) once Rust, .NET and Kotlin tooling supports it; TypeSpec as the authoring source if hand-written YAML becomes hard to keep consistent. Rejected: gRPC (browser and integrator reach, X12 and file bodies), GraphQL (per-field authorization, action-style operations), OpenAPI 3.0 (no real `null`, no webhooks), AsyncAPI (a second spec for one stream). |
| 2026-11-28 | This repository holds the specification only; implementations live elsewhere. |
