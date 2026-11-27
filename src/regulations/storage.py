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
    position_revision INTEGER NOT NULL DEFAULT 0,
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
CREATE TABLE IF NOT EXISTS replacement_selections (
    relation_id TEXT PRIMARY KEY NOT NULL REFERENCES document_relations(relation_id) ON DELETE CASCADE,
    selection_id TEXT NOT NULL,
    position_revision INTEGER NOT NULL,
    replacement_start INTEGER NOT NULL CHECK (replacement_start >= 0),
    replacement_end INTEGER NOT NULL CHECK (replacement_start < replacement_end),
    original_position TEXT NOT NULL,
    original_instruction TEXT NOT NULL,
    confirmed INTEGER NOT NULL CHECK (confirmed IN (0, 1))
);
CREATE TABLE IF NOT EXISTS effective_date_confirmations (
    confirmation_id TEXT PRIMARY KEY NOT NULL,
    relation_id TEXT NOT NULL REFERENCES document_relations(relation_id) ON DELETE CASCADE,
    boundary TEXT NOT NULL CHECK (boundary IN ('effective_from', 'effective_to')),
    source_date TEXT NOT NULL,
    normalized_date TEXT NOT NULL,
    basis TEXT NOT NULL CHECK (basis = 'stated' OR (basis = 'day_before_cessation' AND boundary = 'effective_to')),
    confirmed_at TEXT NOT NULL,
    needs_review INTEGER NOT NULL DEFAULT 0 CHECK (needs_review IN (0, 1))
);
CREATE INDEX IF NOT EXISTS effective_date_confirmations_relation
    ON effective_date_confirmations (relation_id);
CREATE TABLE IF NOT EXISTS effective_date_sources (
    confirmation_id TEXT NOT NULL REFERENCES effective_date_confirmations(confirmation_id) ON DELETE CASCADE,
    file_id TEXT NOT NULL,
    page_number INTEGER NOT NULL,
    start_offset INTEGER NOT NULL CHECK (start_offset >= 0),
    end_offset INTEGER NOT NULL CHECK (start_offset < end_offset),
    PRIMARY KEY (confirmation_id, file_id, page_number, start_offset, end_offset),
    FOREIGN KEY (file_id, page_number) REFERENCES file_pages(file_id, page_number)
);
CREATE INDEX IF NOT EXISTS effective_date_sources_file ON effective_date_sources (file_id);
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
    with closing(connect(settings)) as database, database:
        database.executescript("BEGIN IMMEDIATE;\n" + SCHEMA)
        columns = {row["name"] for row in database.execute("PRAGMA table_info(document_relations)")}
        if "position_revision" not in columns:
            database.execute("ALTER TABLE document_relations ADD COLUMN position_revision INTEGER NOT NULL DEFAULT 0")
