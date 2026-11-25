"""Initial import schema; no migration or reset of existing SQLite metadata."""

import sqlite3
from contextlib import closing

from .config import Settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    document_id TEXT PRIMARY KEY,
    document_family_id TEXT NOT NULL,
    title TEXT NOT NULL,
    document_type TEXT NOT NULL,
    languages TEXT NOT NULL,
    edition_label TEXT,
    jurisdiction TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS document_files (
    file_id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents(document_id),
    original_filename TEXT NOT NULL,
    storage_key TEXT NOT NULL UNIQUE,
    mime_type TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL,
    sha256 TEXT NOT NULL UNIQUE,
    page_count INTEGER NOT NULL,
    content_extent TEXT NOT NULL,
    source_page_url TEXT,
    download_url TEXT,
    source_name TEXT,
    imported_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS file_pages (
    file_id TEXT NOT NULL REFERENCES document_files(file_id),
    page_number INTEGER NOT NULL CHECK (page_number >= 1),
    page_label TEXT,
    text TEXT NOT NULL,
    text_representation TEXT NOT NULL DEFAULT 'unknown',
    ocr_required INTEGER,
    extraction_error TEXT,
    PRIMARY KEY (file_id, page_number)
);
CREATE TABLE IF NOT EXISTS extraction_runs (
    extraction_run_id TEXT PRIMARY KEY,
    file_id TEXT NOT NULL UNIQUE REFERENCES document_files(file_id),
    extraction_status TEXT NOT NULL,
    extractor_name TEXT NOT NULL,
    extractor_version TEXT NOT NULL,
    started_at TEXT NOT NULL,
    completed_at TEXT NOT NULL,
    error_details TEXT
);
"""


def connect(settings: Settings) -> sqlite3.Connection:
    connection = sqlite3.connect(settings.database_path, timeout=30)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA foreign_keys = ON")
    except Exception:
        connection.close()
        raise
    return connection


def initialize(settings: Settings) -> None:
    settings.originals_dir.mkdir(parents=True, exist_ok=True)
    with closing(connect(settings)) as database:
        database.executescript(SCHEMA)
