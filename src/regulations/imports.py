"""Persistent import records and original addressing for spec://mvp/SEARCH#original."""

import json
import hashlib
import os
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

from .config import Settings
from .storage import connect
from .extraction import extract_pdf, utc_now
from .metadata import ImportMetadata, ImportValidationError
from .uploads import MAX_UPLOAD_BYTES
from .deletion import owned_paths

CARD_QUERY = """
SELECT d.*, f.*, r.* FROM document_files f
JOIN documents d ON d.document_id = f.document_id
JOIN extraction_runs r ON r.file_id = f.file_id
"""


class ImportConflict(ValueError):
    def __init__(self, record: dict, fields: list[str]):
        self.record = record
        super().__init__("These PDF bytes are already registered with different metadata: " + ", ".join(fields) + ". The existing card has been preserved.")


@dataclass(frozen=True)
class ImportOutcome:
    record: dict
    duplicate: bool = False


def write_original(path: Path, content: bytes) -> None:
    created = False
    try:
        with path.open("xb") as original:
            created = True
            original.write(content)
            original.flush()
            os.fsync(original.fileno())
    except Exception:
        if created:
            path.unlink(missing_ok=True)
        raise


def import_pdf(settings: Settings, filename: str, content: bytes, fields: dict[str, str]) -> ImportOutcome:
    metadata = ImportMetadata.from_fields(fields)
    filename = filename.replace("\\", "/").rsplit("/", 1)[-1]
    if not filename or len(filename) > 512 or any(ord(c) < 32 for c in filename):
        raise ImportValidationError("Invalid original filename.")
    if not content or len(content) > MAX_UPLOAD_BYTES:
        raise ImportValidationError("Choose a non-empty PDF within the 64 MiB upload limit.")
    sha256 = hashlib.sha256(content).hexdigest()
    created_original = None
    try:
        with closing(connect(settings)) as database, database:
            # Serialize the identity check and commit, including concurrent repeats.
            database.execute("BEGIN IMMEDIATE")
            row = database.execute("SELECT file_id FROM document_files WHERE sha256 = ?", (sha256,)).fetchone()
            if row:
                existing = get_import(settings, row["file_id"])
                differences = [key for key, value in metadata.as_record().items() if existing[key] != value]
                if differences:
                    raise ImportConflict(existing, differences)
                return ImportOutcome(existing, duplicate=True)
            extraction = extract_pdf(content)
            document_id, family_id, file_id, run_id = (str(uuid4()) for _ in range(4))
            storage_key = file_id + ".pdf"
            now = utc_now()
            destination = settings.originals_dir / storage_key
            write_original(destination, content)
            created_original = destination
            database.execute(
                "INSERT INTO documents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (document_id, family_id, metadata.title, metadata.document_type,
                 json.dumps(metadata.languages), metadata.edition_label, metadata.jurisdiction, now, now),
            )
            database.execute(
                "INSERT INTO document_files VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (file_id, document_id, filename, storage_key, "application/pdf", len(content), sha256,
                 len(extraction.pages), metadata.content_extent, metadata.source_page_url,
                 metadata.download_url, metadata.source_name, now),
            )
            database.executemany(
                "INSERT INTO file_pages (file_id, page_number, text, extraction_error) VALUES (?, ?, ?, ?)",
                [(file_id, page.number, page.text, page.error) for page in extraction.pages],
            )
            database.execute(
                "INSERT INTO extraction_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (run_id, file_id, extraction.status, extraction.extractor_name, extraction.extractor_version,
                 extraction.started_at, extraction.completed_at, extraction.error_details),
            )
    except Exception:
        if created_original is not None:
            created_original.unlink(missing_ok=True)
        raise
    return ImportOutcome(get_import(settings, file_id))


def original_path(settings: Settings, file_id: str, database=None) -> Path:
    try:
        if str(UUID(file_id)) != file_id:
            raise ValueError
    except ValueError as error:
        raise FileNotFoundError("Unknown original file.") from error
    if database is None:
        with closing(connect(settings)) as connection:
            return original_path(settings, file_id, connection)
    row = database.execute("SELECT storage_key FROM document_files WHERE file_id = ?", (file_id,)).fetchone()
    if row is None or row["storage_key"] != file_id + ".pdf":
        raise FileNotFoundError("Unknown original file.")
    target, _ = owned_paths(settings, file_id)
    if not target.is_file():
        raise FileNotFoundError("The original PDF is unavailable.")
    return target


def open_original(settings: Settings, file_id: str):
    with closing(connect(settings)) as database, database:
        # Reserve the writer briefly so registration and open are serialized
        # with deletion in both rollback-journal and WAL SQLite databases.
        database.execute("BEGIN IMMEDIATE")
        return original_path(settings, file_id, database).open("rb")


def get_import(settings: Settings, file_id: str) -> dict:
    with closing(connect(settings)) as database:
        row = database.execute(CARD_QUERY + " WHERE f.file_id = ?", (file_id,)).fetchone()
        if row is None:
            raise FileNotFoundError("Unknown document card.")
        result = dict(row)
        result["languages"] = json.loads(result["languages"])
        result["missing_pages"] = [
            page["page_number"] for page in database.execute(
                "SELECT page_number FROM file_pages WHERE file_id = ? AND trim(text) = '' ORDER BY page_number",
                (file_id,),
            )
        ]
    try:
        original_path(settings, file_id)
        result["original_available"] = True
    except FileNotFoundError:
        result["original_available"] = False
    return result


def list_imports(settings: Settings) -> list[dict]:
    with closing(connect(settings)) as database:
        rows = database.execute(CARD_QUERY + " ORDER BY f.imported_at DESC, f.file_id").fetchall()
    return [dict(row) for row in rows]


def update_metadata(settings: Settings, file_id: str, fields: dict[str, str]) -> None:
    """Update a card in place: spec://mvp/SEARCH#edit-metadata."""
    with closing(connect(settings)) as database, database:
        database.execute("BEGIN IMMEDIATE")
        row = database.execute("SELECT document_id FROM document_files WHERE file_id = ?", (file_id,)).fetchone()
        if row is None:
            raise FileNotFoundError("Document unavailable. It may have been deleted.")
        if any(len(value.encode("utf-8")) > 4096 for value in fields.values()):
            raise ImportValidationError("A metadata field is too long (maximum 4096 bytes).")
        metadata = ImportMetadata.from_fields(fields)
        database.execute(
            "UPDATE documents SET title=?, document_type=?, languages=?, edition_label=?, jurisdiction=?, updated_at=? WHERE document_id=?",
            (metadata.title, metadata.document_type, json.dumps(metadata.languages), metadata.edition_label,
             metadata.jurisdiction, utc_now(), row["document_id"]),
        )
        database.execute(
            "UPDATE document_files SET content_extent=?, source_name=?, source_page_url=?, download_url=? WHERE file_id=?",
            (metadata.content_extent, metadata.source_name, metadata.source_page_url, metadata.download_url, file_id),
        )
