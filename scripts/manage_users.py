"""Create, remove and list sign-in accounts.

Accounts are kept in users.local.json (never committed) as username -> scrypt password hash. After every change the
script prints the APP_USERS value to paste into Render (Dashboard > your service > Environment) and also writes it
into the local .env file for testing on this computer.

Usage:
  python scripts/manage_users.py add <username>        (asks for the password twice)
  python scripts/manage_users.py remove <username>
  python scripts/manage_users.py list
"""
import getpass
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.auth import hash_password  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "users.local.json"
ENV = ROOT / ".env"


def load() -> dict:
    return json.loads(STORE.read_text(encoding="utf-8")) if STORE.exists() else {}


def save(users: dict) -> None:
    STORE.write_text(json.dumps(users, indent=2, sort_keys=True), encoding="utf-8")
    value = json.dumps(users, separators=(",", ":"), sort_keys=True)
    lines = ENV.read_text(encoding="utf-8").splitlines() if ENV.exists() else []
    lines = [ln for ln in lines if not ln.startswith("APP_USERS=")] + [f"APP_USERS={value}"]
    ENV.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\nSaved. Paste this as the APP_USERS environment variable on Render (one line):\n")
    print(value)


def main(argv: list[str]) -> None:
    if len(argv) < 2 or argv[1] not in {"add", "remove", "list"}:
        sys.exit(__doc__)
    users = load()
    cmd = argv[1]
    if cmd == "list":
        print("\n".join(sorted(users)) or "(no accounts yet)")
        return
    if len(argv) != 3:
        sys.exit(__doc__)
    name = argv[2].strip().lower()
    if not re.fullmatch(r"[a-z0-9._@-]{3,60}", name):
        sys.exit("Username: 3-60 characters, letters, numbers and . _ @ - only.")
    if cmd == "remove":
        if users.pop(name, None) is None:
            sys.exit(f"No account called {name}.")
        save(users)
        return
    pw = getpass.getpass(f"Password for {name} (at least 10 characters): ")
    if len(pw) < 10:
        sys.exit("Password too short - use at least 10 characters.")
    if getpass.getpass("Repeat the password: ") != pw:
        sys.exit("The passwords do not match.")
    users[name] = hash_password(pw)
    save(users)


if __name__ == "__main__":
    main(sys.argv)
