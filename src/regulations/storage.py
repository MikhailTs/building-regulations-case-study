"""Initialize SQLite collections without rewriting existing data."""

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
CREATE TABLE IF NOT EXISTS document_relations (
    relation_id TEXT PRIMARY KEY NOT NULL,
    relation_type TEXT NOT NULL DEFAULT 'amends' CHECK (relation_type = 'amends'),
    source_document_id TEXT NOT NULL REFERENCES documents(document_id),
    target_document_id TEXT NOT NULL REFERENCES documents(document_id),
    source_file_id TEXT NOT NULL,
    source_page_number INTEGER NOT NULL,
    target_file_id TEXT NOT NULL,
    target_page_number INTEGER NOT NULL,
    target_locator TEXT NOT NULL,
    target_start INTEGER NOT NULL,
    target_end INTEGER NOT NULL,
    affected_start INTEGER NOT NULL,
    affected_end INTEGER NOT NULL,
    instruction_locator TEXT NOT NULL,
    instruction_start INTEGER NOT NULL,
    instruction_end INTEGER NOT NULL,
    notes TEXT NOT NULL,
    CHECK (source_document_id <> target_document_id),
    CHECK (0 <= target_start AND target_start <= affected_start
           AND affected_start < affected_end AND affected_end <= target_end),
    CHECK (0 <= instruction_start AND instruction_start < instruction_end),
    FOREIGN KEY (source_file_id, source_page_number)
        REFERENCES file_pages(file_id, page_number) ON DELETE CASCADE,
    FOREIGN KEY (target_file_id, target_page_number)
        REFERENCES file_pages(file_id, page_number) ON DELETE CASCADE,
    UNIQUE (target_file_id, target_page_number, target_start, target_end,
            affected_start, affected_end, source_file_id, source_page_number,
            instruction_start, instruction_end)
);
CREATE INDEX IF NOT EXISTS document_relations_source_page
    ON document_relations (source_file_id, source_page_number);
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
