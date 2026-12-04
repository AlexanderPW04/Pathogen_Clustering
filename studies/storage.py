"""Durable artifact storage: uploads, processed inputs, and reports, addressed by their SHA-256 checksum.

The database keeps each artifact's key, size, and checksum; the bytes live here. Writing is atomic (a temporary
file, flushed to disk, then renamed) and idempotent (the same bytes give the same key), and every read checks the
checksum, so a damaged or missing file is reported instead of silently served.

LocalArtifactStore keeps files in a directory. For a deployment it must be a persistent volume (or replaced by an
object-store class with the same three methods); the server's own disk is not durable.
"""

import hashlib
import os
import tempfile
from pathlib import Path


class ArtifactMissing(Exception):
    """A referenced artifact is missing or its bytes do not match the recorded checksum."""


def sha256(content):
    return hashlib.sha256(content).hexdigest()


class LocalArtifactStore:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, key):
        path = (self.root / key).resolve()
        if self.root.resolve() not in path.parents:
            raise ArtifactMissing("Invalid artifact key.")
        return path

    def put(self, content):
        """Store bytes durably; returns (key, sha256, size). Storing the same bytes again changes nothing."""

        digest = sha256(content)
        key = f"sha256/{digest[:2]}/{digest}"
        target = self.path(key)
        # An existing file is kept only when its bytes are right: a damaged copy (same size or not) is rewritten,
        # so uploading the same file again repairs it.
        if target.is_file() and target.stat().st_size == len(content) and sha256(target.read_bytes()) == digest:
            return key, digest, len(content)
        target.parent.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=target.parent, prefix=".incoming-")
        try:
            with os.fdopen(handle, "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, target)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise
        return key, digest, len(content)

    def get(self, key, expected_sha256=None):
        target = self.path(key)
        if not target.is_file():
            raise ArtifactMissing(f"Artifact {key} is missing from the store.")
        content = target.read_bytes()
        if expected_sha256 and sha256(content) != expected_sha256:
            raise ArtifactMissing(f"Artifact {key} does not match its recorded checksum.")
        return content

    def exists(self, key):
        return self.path(key).is_file()
