"""Write sensitive data privately and publish only a finished, new file."""

from contextlib import contextmanager
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory


@contextmanager
def private_output(destination: Path):
    # Windows needs Python's restricted mkdir ACL. File mode 0600 alone has no effect there.
    if os.name == "nt" and sys.version_info < (3, 13):
        # Versions that backported Windows support for mkdir(mode=0o700).
        patch = {(3, 10): 15, (3, 11): 10, (3, 12): 4}.get(sys.version_info[:2])
        if patch is None or sys.version_info.micro < patch:
            raise OSError("Update Python to support private directories on Windows")
    with TemporaryDirectory(dir=destination.parent) as staging:
        path = Path(staging) / "output.partial"
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        yield path
        # Both operations fail if another writer has already created the destination.
        if os.name == "nt":
            os.rename(path, destination)
        else:
            os.link(path, destination)


def write_token(destination: Path, token: str):
    with private_output(destination) as path:
        with path.open("w", encoding="ascii") as stream:
            stream.write(token + "\n")
            stream.flush()
            os.fsync(stream.fileno())
