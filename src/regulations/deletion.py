"""Permanent document removal and retry recovery: spec://mvp/SEARCH#delete-document."""

import logging
import os
from contextlib import closing
from uuid import UUID

from .config import Settings
from .storage import connect

logger = logging.getLogger(__name__)


def owned_paths(settings: Settings, file_id: str):
    try:
        if str(UUID(file_id)) != file_id:
            raise ValueError
    except (ValueError, AttributeError, TypeError) as error:
        raise FileNotFoundError("Unknown document.") from error
    root = settings.data_dir.resolve()
    originals, pending = settings.originals_dir, settings.data_dir / ".deletions"
    if originals.resolve().parent != root or pending.resolve().parent != root:
        raise OSError("Document storage must stay inside the data directory.")
    original, marker = originals / (file_id + ".pdf"), pending / file_id
    for path, directory in ((original, originals), (marker, pending)):
        if path.is_symlink() or path.resolve().parent != directory.resolve():
            raise OSError("Unsafe document storage path.")
    return original, marker


def deletion_pending(settings: Settings, file_id: str) -> bool:
    return owned_paths(settings, file_id)[1].is_file()


def _cleanup(original, marker) -> None:
    # Never remove the intent marker before removing the owned original.
    original.unlink(missing_ok=True)
    marker.unlink(missing_ok=True)


def delete_document(settings: Settings, file_id: str) -> None:
    original, marker = owned_paths(settings, file_id)
    with closing(connect(settings)) as database, database:
        database.execute("BEGIN IMMEDIATE")
        row = database.execute("SELECT document_id, storage_key FROM document_files WHERE file_id = ?", (file_id,)).fetchone()
        if row is None:
            if not marker.is_file():
                raise FileNotFoundError("Document not found. It may already have been deleted.")
            _cleanup(original, marker)
            return
        if row["storage_key"] != file_id + ".pdf":
            raise OSError("Unrecognized original storage key.")
        if database.execute("SELECT count(*) FROM document_files WHERE document_id = ?", (row["document_id"],)).fetchone()[0] != 1:
            raise OSError("Expected one imported PDF per document card.")
        marker.parent.mkdir(exist_ok=True)
        with marker.open("ab") as intent:
            intent.flush()
            os.fsync(intent.fileno())
        database.execute(
            """DELETE FROM effective_date_confirmations WHERE confirmation_id IN (
                   SELECT confirmation_id FROM effective_date_sources WHERE file_id = ?
               )""",
            (file_id,),
        )
        database.execute("DELETE FROM file_pages WHERE file_id = ?", (file_id,))
        database.execute("DELETE FROM extraction_runs WHERE file_id = ?", (file_id,))
        database.execute("DELETE FROM document_files WHERE file_id = ?", (file_id,))
        database.execute("DELETE FROM documents WHERE document_id = ?", (row["document_id"],))
        database.commit()
    # The committed request succeeds even if another process already cleaned up.
    with closing(connect(settings)) as database, database:
        database.execute("BEGIN IMMEDIATE")
        _cleanup(original, marker)


def recover_deletions(settings: Settings) -> None:
    directory = settings.data_dir / ".deletions"
    if not directory.exists():
        return
    if directory.resolve().parent != settings.data_dir.resolve():
        raise OSError("Unsafe deletion recovery directory.")
    with closing(connect(settings)) as database, database:
        database.execute("BEGIN IMMEDIATE")
        for candidate in directory.iterdir():
            try:
                original, marker = owned_paths(settings, candidate.name)
                row = database.execute("SELECT file_id FROM document_files WHERE file_id = ?", (candidate.name,)).fetchone()
                if row is None:
                    _cleanup(original, marker)
                else:
                    # SQLite rolled back: the original was never moved or removed.
                    marker.unlink(missing_ok=True)
            except (OSError, ValueError):
                logger.warning("Deletion cleanup remains pending for %s", candidate.name, exc_info=True)
