# ECO Transport Event Ledger

An offline-first Python service for recording vehicle movements and transport incidents in an append-only, verifiable SQLite ledger.

## Features

- Typed domain entry points for movements and incidents.
- Required-field, severity, and timezone-aware timestamp validation.
- UTC normalization and deterministic JSON encoding.
- SQLite append-only triggers and a SHA-256 chain linking every record to its predecessor.
- Full-chain integrity verification and ordered record retrieval.

## Quick start

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
```

```python
from eco_transport_event_ledger import EcoTransportEventLedgerStore

ledger = EcoTransportEventLedgerStore("transport-events.sqlite3")
movement = ledger.append_movement(
    movement_id="move-104",
    vehicle_id="bus-12",
    origin="Central Depot",
    destination="Harbor Terminal",
    departed_at="2026-04-03T08:00:00+02:00",
)
incident = ledger.append_incident(
    incident_id="incident-22",
    vehicle_id="bus-12",
    occurred_at="2026-04-03T06:35:00Z",
    severity="medium",
    category="delay",
    description="Temporary road closure",
)
assert ledger.verify()
print(movement.as_dict(), incident.as_dict())
```

Inspect or verify an existing ledger:

```powershell
python -m eco_transport_event_ledger --database transport-events.sqlite3 list
python -m eco_transport_event_ledger --database transport-events.sqlite3 verify
```

## Validation

```powershell
ruff check .
python -m unittest discover -s tests -v
python -m compileall -q src tests
python -m pip wheel --no-deps --no-build-isolation . -w dist
```

See [architecture](docs/architecture.md) and the [project site](https://simoouahbighalinoa.github.io/eco-transport-event-ledger/).

## Scope

This package is a local ledger library, not a dispatch system or source of live vehicle telemetry. Protect the SQLite file with appropriate filesystem access controls; the hash chain detects accidental or unauthorized edits but does not replace signed identities or external backups.
