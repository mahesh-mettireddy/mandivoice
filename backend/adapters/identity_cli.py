"""Private operational commands. No default credentials or registration bypass via HTTP."""

import argparse
import csv
import getpass
import hashlib
import re
from pathlib import Path
from uuid import UUID

from pydantic import ValidationError

from adapters.access import Sql, engine
from adapters.identity_store import DECLARED, ArgonPasswords, Directory, Users
from identity.contracts import Credentials, Place
from shared.core import Fault, Uow, require


def import_directory(u: Uow, path: Path, version: str, checksum: str) -> int:
    """Load a reviewed India Post directory export containing normalized column headers."""
    require(version != DECLARED and re.fullmatch(r"[A-Za-z0-9._-]{1,64}", version), "INVALID_SOURCE_VERSION")
    directory = Directory(u)
    with path.open("rb") as raw:
        require(hashlib.file_digest(raw, "sha256").hexdigest() == checksum, "INVALID_CHECKSUM")
        raw.seek(0)
        from io import TextIOWrapper

        rows = csv.DictReader(TextIOWrapper(raw, encoding="utf-8-sig", newline=""))
        require(set(rows.fieldnames or []) == set(Place.model_fields), "INVALID_CSV_HEADER")
        total = 0
        for row in rows:
            directory.record(Place.model_validate(row), version)
            total += 1
        require(total, "EMPTY_DIRECTORY")
    return total


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="action")
    admin = commands.add_parser("admin", help="Provision an operator interactively")
    admin.add_argument("--username", default="admin")
    admin.add_argument("--locality-id", type=UUID, required=True, help="Existing confirmed locality UUID")
    directory = commands.add_parser(
        "import-directory", help="Import a vetted CSV with pin,office_name,district,state"
    )
    directory.add_argument("path", type=Path)
    directory.add_argument("--version", required=True)
    directory.add_argument("--sha256", required=True)
    args = parser.parse_args()
    try:
        if args.action == "admin":
            value = getpass.getpass("New admin password (14+ characters): ")
            require(
                len(value.strip()) >= 14 and value == getpass.getpass("Confirm password: "),
                "PASSWORD_INVALID",
            )
            name = Credentials.model_validate({"username": args.username, "password": value}).username
            hashed = ArgonPasswords().hash(value)
            with engine.begin() as conn:
                u = Sql(conn)
                require(
                    u.one("SELECT id FROM localities WHERE id=:id", id=args.locality_id), "INVALID_LOCALITY"
                )
                Users(u).seed_admin(name, hashed, args.locality_id)
            print("Administrator created")
        else:
            with engine.begin() as conn:
                count = import_directory(Sql(conn), args.path, args.version, args.sha256)
            print(f"Directory validated and loaded ({count} rows)")
    except Fault as exc:
        parser.error(exc.code)
    except (ValidationError, csv.Error, UnicodeError):
        parser.error("Invalid input")


if __name__ == "__main__":
    main()
