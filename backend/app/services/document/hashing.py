import hashlib
from pathlib import Path


def compute_file_sha256(path: Path) -> str:
    """Return the lowercase SHA-256 digest for a file."""
    digest = hashlib.sha256()
    with path.open("rb") as source_file:
        for block in iter(lambda: source_file.read(64 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()
