"""Admin commands. Run from backend/:

    uv run python -m app.admin password     make a password hash for ADMIN_PASSWORD_HASH

The password is typed twice and never shown. Put the printed line into .env and restart the API.
"""

import getpass
import sys

from app.auth import hash_password

MIN_LENGTH = 12


def main() -> int:
    if sys.argv[1:] != ["password"]:
        sys.stderr.write(__doc__ or "")
        return 2
    password = getpass.getpass("New admin password: ")
    if len(password) < MIN_LENGTH:
        sys.stderr.write(f"Use at least {MIN_LENGTH} characters.\n")
        return 1
    if getpass.getpass("Again: ") != password:
        sys.stderr.write("The two didn't match.\n")
        return 1
    sys.stdout.write(f"ADMIN_PASSWORD_HASH={hash_password(password)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
