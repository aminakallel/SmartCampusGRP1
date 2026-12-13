import os
from pathlib import Path
from uuid import UUID


class LocalDocumentStorage:
    """Private, non-web-root filesystem storage addressed only by generated UUID."""

    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root or os.environ.get("DOCUMENT_STORAGE_DIR", "storage/documents")).resolve()

    def _path(self, key: UUID) -> Path:
        return self.root / f"{key}.pdf"

    def save(self, key: UUID, data: bytes) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        target = self._path(key)
        temporary = target.with_suffix(".tmp")
        temporary.write_bytes(data)
        os.replace(temporary, target)

    def read(self, key: UUID) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: UUID) -> None:
        self._path(key).unlink(missing_ok=True)
