"""List or verify a persisted transport ledger."""

import argparse
import json

from . import EcoTransportEventLedgerStore


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", default="transport-events.sqlite3")
    parser.add_argument("command", choices=("list", "verify"), nargs="?", default="list")
    args = parser.parse_args()
    ledger = EcoTransportEventLedgerStore(args.database)
    if args.command == "verify":
        valid = ledger.verify()
        print(f"verified={str(valid).lower()}")
        if not valid:
            raise SystemExit(1)
        return
    print(json.dumps([record.as_dict() for record in ledger.records()], indent=2))


if __name__ == "__main__":
    main()
