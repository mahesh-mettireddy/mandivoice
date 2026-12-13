"""Read small private regular files without following a final link or blocking on pipes."""
import os
import stat
from pathlib import Path


def private_bytes(name: str, maximum: int) -> bytes:
    try:
        path = Path(os.environ[name])
        if not path.is_absolute():
            raise ValueError
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.geteuid():
                raise ValueError
            value = stream.read(maximum+1)
            if not value or len(value)>maximum:
                raise ValueError
            return value
    except (KeyError, OSError, ValueError):
        raise ValueError(f"Private file unavailable for {name}") from None


def private_text(name: str) -> str:
    try:
        value = private_bytes(name,4096).decode("utf-8").rstrip("\n")
        if not value or "\r" in value or "\n" in value or "\0" in value or value.strip()!=value:
            raise ValueError
        return value
    except ValueError:
        raise ValueError(f"Invalid private file for {name}") from None
