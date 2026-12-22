# Architecture

## Domain model

The ledger accepts two immutable event kinds:

- `movement`: vehicle ID, origin, destination, departure time, and optional arrival time and movement ID.
- `incident`: incident ID, vehicle ID, occurrence time, severity (`low`, `medium`, `high`, `critical`), category, and description.

The store rejects unknown event kinds and extra fields. Required text values must be non-empty. Timestamps must be ISO-8601 with an explicit UTC offset; they are normalized to UTC before storage. An arrival cannot precede departure.

## Write path

`EcoTransportEventLedgerStore.append_movement` and `append_incident` validate domain arguments then use the shared append path. Events are serialized as canonical UTF-8 JSON (sorted keys, compact separators, no NaN). A SQLite `BEGIN IMMEDIATE` transaction obtains the next sequence and previous digest atomically before inserting the new entry.

For sequence `n`, the stored digest is:

```text
SHA256(UTF8(n + ":" + previous_digest + ":" + canonical_json))
```

The first entry links to 64 zeroes. Database triggers reject updates and deletes; new events are inserted at the end of the sequence.

## Read and integrity checks

`records()` returns entries in sequence order. `verify()` recalculates the entire chain from genesis and rejects altered payloads, digests, sequence gaps, and reordered rows. The append-only triggers prevent ordinary SQL updates, while verification independently detects tampering if those guards are bypassed.

## Boundaries

SQLite is local persistence; the library does not provide replication, authentication, dispatch, or telemetry ingestion. A hash chain is tamper-evident, not a cryptographic signature: an actor able to rewrite the database and all subsequent hashes can replace its history. Use filesystem protections and independent backups for operational use.
