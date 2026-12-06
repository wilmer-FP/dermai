"""Create .env from .env.example and replace the placeholder database password with a random one.

Linux/macOS counterpart of the .env part of scripts/db-init.ps1. Safe to run repeatedly:
an already generated password is kept. Local development only.
"""

import re
import secrets
import shutil
import string
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env"
ENV_EXAMPLE = ROOT / ".env.example"
PLACEHOLDER_PASSWORD = "your_password"
ALPHABET = "".join(c for c in string.ascii_letters + string.digits if c not in "Il1O0o")
LINE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)$")


def read_values(lines: list[str]) -> dict[str, str]:
    return {m.group(1): m.group(2).strip() for line in lines if (m := LINE.match(line))}


def is_key(line: str, key: str) -> bool:
    match = LINE.match(line)
    return match is not None and match.group(1) == key


def set_value(lines: list[str], key: str, value: str) -> list[str]:
    entry = f"{key}={value}"
    if any(is_key(line, key) for line in lines):
        return [entry if is_key(line, key) else line for line in lines]
    return [*lines, entry]


def main() -> None:
    if not ENV_FILE.exists():
        shutil.copyfile(ENV_EXAMPLE, ENV_FILE)
        print("Created .env from .env.example.")

    lines = ENV_FILE.read_text(encoding="utf-8").splitlines()
    values = read_values(lines)
    missing = [key for key in ("POSTGRES_USER", "POSTGRES_DB", "POSTGRES_PORT") if not values.get(key)]
    if missing:
        raise SystemExit(f"Missing in .env: {', '.join(missing)}")

    if values.get("POSTGRES_PASSWORD") not in (None, "", PLACEHOLDER_PASSWORD):
        print("Keeping the existing password in .env.")
        return

    password = "".join(secrets.choice(ALPHABET) for _ in range(24))
    url = (
        f"postgresql+psycopg://{values['POSTGRES_USER']}:{password}"
        f"@127.0.0.1:{values['POSTGRES_PORT']}/{values['POSTGRES_DB']}"
    )
    lines = set_value(set_value(lines, "POSTGRES_PASSWORD", password), "DATABASE_URL", url)
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("Generated a database password and stored it in .env (not versioned).")


if __name__ == "__main__":
    main()
