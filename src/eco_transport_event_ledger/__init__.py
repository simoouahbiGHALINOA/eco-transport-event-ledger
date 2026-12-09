"""Append-only transport movement and incident ledger."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any, Iterator


_GENESIS = "0" * 64
_SEVERITIES = {"low", "medium", "high", "critical"}


@contextmanager
def _connect(database: str, *, timeout: float = 5) -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(database, timeout=timeout)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


class LedgerValidationError(ValueError):
    """Raised when an event does not satisfy the transport domain schema."""


@dataclass(frozen=True, slots=True)
class LedgerRecord:
    sequence: int
    event: dict[str, Any]
    digest: str

    def as_dict(self) -> dict[str, Any]:
        return {"sequence": self.sequence, "event": self.event, "digest": self.digest}


def _text(event: dict[str, Any], field: str) -> str:
    value = event.get(field)
    if not isinstance(value, str) or not value.strip():
        raise LedgerValidationError(f"{field} must be a non-empty string")
    return value.strip()


def _timestamp(event: dict[str, Any], field: str, *, optional: bool = False) -> str | None:
    value = event.get(field)
    if value is None and optional:
        return None
    if not isinstance(value, str):
        raise LedgerValidationError(f"{field} must be an ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise LedgerValidationError(f"{field} must be an ISO-8601 timestamp") from error
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise LedgerValidationError(f"{field} must include a timezone")
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _moment(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _validate_event(event: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(event, dict):
        raise LedgerValidationError("event must be an object")
    kind = event.get("kind")
    if kind == "movement":
        allowed = {
            "kind",
            "movement_id",
            "vehicle_id",
            "origin",
            "destination",
            "departed_at",
            "arrived_at",
        }
        if event.keys() - allowed:
            raise LedgerValidationError("movement contains unsupported fields")
        normalized: dict[str, Any] = {
            "kind": "movement",
            "vehicle_id": _text(event, "vehicle_id"),
            "origin": _text(event, "origin"),
            "destination": _text(event, "destination"),
            "departed_at": _timestamp(event, "departed_at"),
        }
        for field in ("movement_id",):
            if field in event:
                normalized[field] = _text(event, field)
        arrived_at = _timestamp(event, "arrived_at", optional=True)
        if arrived_at is not None:
            if _moment(arrived_at) < _moment(normalized["departed_at"]):
                raise LedgerValidationError("arrived_at cannot precede departed_at")
            normalized["arrived_at"] = arrived_at
        return normalized
    if kind == "incident":
        allowed = {
            "kind",
            "incident_id",
            "vehicle_id",
            "occurred_at",
            "severity",
            "category",
            "description",
        }
        if event.keys() - allowed:
            raise LedgerValidationError("incident contains unsupported fields")
        severity = _text(event, "severity").lower()
        if severity not in _SEVERITIES:
            raise LedgerValidationError(
                f"severity must be one of {', '.join(sorted(_SEVERITIES))}"
            )
        return {
            "kind": "incident",
            "incident_id": _text(event, "incident_id"),
            "vehicle_id": _text(event, "vehicle_id"),
            "occurred_at": _timestamp(event, "occurred_at"),
            "severity": severity,
            "category": _text(event, "category"),
            "description": _text(event, "description"),
        }
    raise LedgerValidationError("kind must be 'movement' or 'incident'")


class EcoTransportEventLedgerStore:
    """Persist validated transport events as a tamper-evident append-only chain."""

    def __init__(self, database: str | Path) -> None:
        self.database = str(database)
        with _connect(self.database) as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS events ("
                "sequence INTEGER PRIMARY KEY, payload TEXT NOT NULL, digest TEXT NOT NULL)"
            )
            connection.execute(
                "CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events "
                "BEGIN SELECT RAISE(ABORT, 'ledger entries are append-only'); END"
            )
            connection.execute(
                "CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events "
                "BEGIN SELECT RAISE(ABORT, 'ledger entries are append-only'); END"
            )

    def append(self, event: dict[str, Any]) -> LedgerRecord:
        normalized = _validate_event(event)
        payload = json.dumps(
            normalized, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        )
        with _connect(self.database, timeout=30) as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT sequence, digest FROM events ORDER BY sequence DESC LIMIT 1"
            ).fetchone()
            sequence = 1 if row is None else row[0] + 1
            previous = _GENESIS if row is None else row[1]
            digest = hashlib.sha256(f"{sequence}:{previous}:{payload}".encode("utf-8")).hexdigest()
            connection.execute(
                "INSERT INTO events(sequence, payload, digest) VALUES (?, ?, ?)",
                (sequence, payload, digest),
            )
        return LedgerRecord(sequence, normalized, digest)

    def append_movement(
        self,
        *,
        vehicle_id: str,
        origin: str,
        destination: str,
        departed_at: str,
        arrived_at: str | None = None,
        movement_id: str | None = None,
    ) -> LedgerRecord:
        event: dict[str, Any] = {
            "kind": "movement",
            "vehicle_id": vehicle_id,
            "origin": origin,
            "destination": destination,
            "departed_at": departed_at,
        }
        if arrived_at is not None:
            event["arrived_at"] = arrived_at
        if movement_id is not None:
            event["movement_id"] = movement_id
        return self.append(event)

    def append_incident(
        self,
        *,
        incident_id: str,
        vehicle_id: str,
        occurred_at: str,
        severity: str,
        category: str,
        description: str,
    ) -> LedgerRecord:
        return self.append(
            {
                "kind": "incident",
                "incident_id": incident_id,
                "vehicle_id": vehicle_id,
                "occurred_at": occurred_at,
                "severity": severity,
                "category": category,
                "description": description,
            }
        )

    def records(self) -> list[LedgerRecord]:
        with _connect(self.database) as connection:
            rows = connection.execute(
                "SELECT sequence, payload, digest FROM events ORDER BY sequence"
            ).fetchall()
        return [LedgerRecord(row[0], json.loads(row[1]), row[2]) for row in rows]

    def verify(self) -> bool:
        previous = _GENESIS
        expected_sequence = 1
        for record in self.records():
            payload = json.dumps(
                record.event,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            )
            expected = hashlib.sha256(
                f"{expected_sequence}:{previous}:{payload}".encode("utf-8")
            ).hexdigest()
            if record.sequence != expected_sequence or record.digest != expected:
                return False
            previous = record.digest
            expected_sequence += 1
        return True


__all__ = ["EcoTransportEventLedgerStore", "LedgerRecord", "LedgerValidationError"]
