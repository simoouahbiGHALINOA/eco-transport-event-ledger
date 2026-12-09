from contextlib import closing
import sqlite3
import unittest
from pathlib import Path

from eco_transport_event_ledger import (
    EcoTransportEventLedgerStore,
    LedgerValidationError,
)


DATABASE = Path(__file__).with_name(".transport-test.sqlite3")


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        DATABASE.unlink(missing_ok=True)
        self.store = EcoTransportEventLedgerStore(DATABASE)

    def tearDown(self) -> None:
        DATABASE.unlink(missing_ok=True)

    def test_records_transport_movements_and_incidents_in_one_chain(self) -> None:
        movement = self.store.append_movement(
            movement_id="move-1",
            vehicle_id="bus-12",
            origin="Depot A",
            destination="Stop 4",
            departed_at="2026-04-03T08:00:00+02:00",
            arrived_at="2026-04-03T07:30:00Z",
        )
        incident = self.store.append_incident(
            incident_id="incident-1",
            vehicle_id="bus-12",
            occurred_at="2026-04-03T07:35:00Z",
            severity="HIGH",
            category="delay",
            description="Road closure",
        )

        self.assertEqual((movement.sequence, incident.sequence), (1, 2))
        self.assertEqual(movement.event["departed_at"], "2026-04-03T06:00:00Z")
        self.assertEqual(incident.event["severity"], "high")
        self.assertTrue(self.store.verify())

    def test_rejects_invalid_domain_values_without_appending(self) -> None:
        with self.assertRaises(LedgerValidationError):
            self.store.append_movement(
                vehicle_id="bus-12",
                origin="Depot A",
                destination="Stop 4",
                departed_at="2026-04-03T08:00:00",
            )
        with self.assertRaises(LedgerValidationError):
            self.store.append_movement(
                vehicle_id="bus-12",
                origin="Depot A",
                destination="Stop 4",
                departed_at="2026-04-03T06:00:00.500000Z",
                arrived_at="2026-04-03T06:00:00Z",
            )
        with self.assertRaises(LedgerValidationError):
            self.store.append_incident(
                incident_id="incident-1",
                vehicle_id="bus-12",
                occurred_at="2026-04-03T07:35:00Z",
                severity="urgent",
                category="delay",
                description="Road closure",
            )
        self.assertEqual(self.store.records(), [])

    def test_rows_are_append_only(self) -> None:
        self.store.append_incident(
            incident_id="incident-1",
            vehicle_id="bus-12",
            occurred_at="2026-04-03T07:35:00Z",
            severity="low",
            category="delay",
            description="Short stop",
        )
        with self.assertRaises(sqlite3.IntegrityError):
            with closing(sqlite3.connect(DATABASE)) as connection:
                connection.execute("DELETE FROM events")

    def test_verification_detects_payload_tampering(self) -> None:
        self.store.append_incident(
            incident_id="incident-1",
            vehicle_id="bus-12",
            occurred_at="2026-04-03T07:35:00Z",
            severity="low",
            category="delay",
            description="Short stop",
        )
        with closing(sqlite3.connect(DATABASE)) as connection:
            with connection:
                connection.execute("DROP TRIGGER events_no_update")
                connection.execute("UPDATE events SET payload = '{}' WHERE sequence = 1")
        self.assertFalse(self.store.verify())


if __name__ == "__main__":
    unittest.main()
