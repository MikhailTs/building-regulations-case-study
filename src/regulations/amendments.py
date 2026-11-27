"""Admin curation and page-level amendment records: spec://mvp/AMENDMENTS."""

from contextlib import closing
from uuid import uuid4

from .config import Settings
from .passages import (
    PAGE_QUERY, OriginalUnavailable, PassageNotFound, original_available,
    page_identity, parse_passage_id, require_page,
)
from .storage import connect

RANGE_FIELDS = (
    "target_start", "target_end", "affected_start", "affected_end",
    "instruction_start", "instruction_end",
)
TEXT_FIELDS = ("target_locator", "instruction_locator", "description")
FORM_FIELDS = frozenset((
    "target_passage_id", "instruction_file_id", "instruction_passage_id",
    *RANGE_FIELDS, *TEXT_FIELDS,
))
POSITION_FIELDS = (
    "target_file_id", "target_page_number", "source_file_id", "source_page_number", *RANGE_FIELDS,
)
PAGE_RELATIONS = """
SELECT a.*, p.text AS instruction_text, p.page_label,
       a.source_file_id AS file_id, a.source_page_number AS page_number,
       d.document_id, d.title, d.edition_label, d.jurisdiction
FROM document_relations a
JOIN documents d ON d.document_id = a.source_document_id
JOIN file_pages p ON p.file_id = a.source_file_id AND p.page_number = a.source_page_number
WHERE a.target_file_id = ? AND a.target_page_number = ?
ORDER BY a.target_start, a.affected_start, a.relation_id
"""


class AmendmentValidationError(ValueError):
    pass


class AmendmentConflict(AmendmentValidationError):
    def __init__(self, relation_id: str):
        self.relation_id = relation_id
        super().__init__("These selections are already registered. Open the existing link to edit it.")


def rows_for_page(database, file_id: str, page_number: int):
    return database.execute(PAGE_RELATIONS, (file_id, page_number)).fetchall()


def excerpt(text: str, row, span: str) -> str:
    return text[row[f"{span}_start"]:row[f"{span}_end"]]


def reader_record(settings: Settings, row, target_text: str, available: bool) -> dict:
    instruction = page_identity(settings, row) | {
        "locator": row["instruction_locator"],
        "excerpt": excerpt(row["instruction_text"], row, "instruction"),
        "original_available": available,
    }
    if not available:
        instruction["original_url"] = None
    return {
        "relation_id": row["relation_id"],
        "target_locator": row["target_locator"],
        "target_excerpt": excerpt(target_text, row, "target"),
        "affected_excerpt": excerpt(target_text, row, "affected"),
        "description": row["notes"],
        "instruction": instruction,
    }


def list_for_card(settings: Settings, file_id: str) -> list[dict]:
    with closing(connect(settings)) as database:
        database.execute("BEGIN")
        rows = database.execute(
            """SELECT a.relation_id, a.target_locator, a.target_page_number,
                      a.source_file_id, a.source_page_number, a.instruction_locator,
                      a.affected_start, a.affected_end, a.instruction_start, a.instruction_end,
                      a.notes AS description, d.title, d.edition_label,
                      target.text AS target_text, source.text AS instruction_text
               FROM document_relations a
               JOIN documents d ON d.document_id = a.source_document_id
               JOIN file_pages target ON target.file_id = a.target_file_id AND target.page_number = a.target_page_number
               JOIN file_pages source ON source.file_id = a.source_file_id AND source.page_number = a.source_page_number
               WHERE a.target_file_id = ?
               ORDER BY a.target_page_number, a.target_start, a.affected_start, a.relation_id""",
            (file_id,),
        )
        links, available = [], {}
        for row in rows:
            source_id = row["source_file_id"]
            for original_id in (file_id, source_id):
                if original_id not in available:
                    available[original_id] = original_available(settings, original_id, database)
            links.append({
                "relation_id": row["relation_id"], "target_locator": row["target_locator"],
                "target_page_number": row["target_page_number"], "title": row["title"],
                "edition_label": row["edition_label"], "instruction_locator": row["instruction_locator"],
                "source_file_id": source_id, "source_page_number": row["source_page_number"],
                "description": row["description"],
                "affected_excerpt": excerpt(row["target_text"], row, "affected"),
                "instruction_excerpt": excerpt(row["instruction_text"], row, "instruction"),
                "target_original_available": available[file_id],
                "source_original_available": available[source_id],
            })
        return links


def list_amended_cards(settings: Settings, file_id: str) -> list[dict]:
    with closing(connect(settings)) as database:
        return [dict(row) for row in database.execute(
            """SELECT a.relation_id, a.target_file_id, a.target_locator,
                      a.instruction_locator, a.notes AS description, d.title, d.edition_label
               FROM document_relations a JOIN documents d ON d.document_id = a.target_document_id
               WHERE a.source_file_id = ?
               ORDER BY d.title COLLATE NOCASE, a.target_file_id, a.target_page_number,
                        a.target_start, a.affected_start, a.relation_id""",
            (file_id,),
        )]


def count_for_card(settings: Settings, file_id: str) -> int:
    with closing(connect(settings)) as database:
        return database.execute(
            "SELECT count(*) FROM document_relations WHERE target_file_id = ? OR source_file_id = ?",
            (file_id, file_id),
        ).fetchone()[0]


def page_options(settings: Settings, file_id: str) -> list[dict]:
    with closing(connect(settings)) as database:
        database.execute("BEGIN")
        if not original_available(settings, file_id, database):
            raise OriginalUnavailable("This document or its original PDF is unavailable.")
        return [
            {"passage_id": f'{file_id}:{row["page_number"]}', "page_number": row["page_number"],
             "page_label": row["page_label"]}
            for row in database.execute(PAGE_QUERY + " AND f.file_id = ? ORDER BY p.page_number", (file_id,))
        ]


def editor_page(settings: Settings, file_id: str, number: str) -> dict:
    file_id, page_number = parse_passage_id(f"{file_id}:{number}")
    with closing(connect(settings)) as database:
        database.execute("BEGIN")
        row = require_page(settings, database, file_id, page_number)
        return page_identity(settings, row) | {"text": row["text"]}


def get_for_edit(settings: Settings, file_id: str, relation_id: str) -> dict:
    with closing(connect(settings)) as database:
        row = database.execute(
            "SELECT * FROM document_relations WHERE target_file_id = ? AND relation_id = ?",
            (file_id, relation_id),
        ).fetchone()
    if row is None:
        raise FileNotFoundError("This amendment link is no longer on the card.")
    return {
        "target_passage_id": f'{file_id}:{row["target_page_number"]}',
        "instruction_file_id": row["source_file_id"],
        "instruction_passage_id": f'{row["source_file_id"]}:{row["source_page_number"]}',
        "target_locator": row["target_locator"],
        "instruction_locator": row["instruction_locator"],
        "description": row["notes"],
        **{key: row[key] for key in RANGE_FIELDS},
    }


def selected_page(settings: Settings, database, file_id: str, passage_id: str, label: str):
    try:
        selected_file, page_number = parse_passage_id(passage_id)
        if selected_file != file_id:
            raise PassageNotFound("The selected page belongs to a different document.")
        return require_page(settings, database, file_id, page_number)
    except (PassageNotFound, OriginalUnavailable) as error:
        raise AmendmentValidationError(
            f"Choose a page with extracted text and an available original from the {label} document."
        ) from error


def read_offset(fields: dict[str, str], key: str) -> int:
    value = fields.get(key, "")
    if not (value.isascii() and value.isdecimal() and len(value) <= 19) or int(value) > 2**63 - 1:
        raise AmendmentValidationError("Select the position, affected text and instruction on the two pages.")
    return int(value)


def read_text(fields: dict[str, str], key: str, label: str) -> str:
    value = fields.get(key, "").strip()
    if not value or len(value.encode("utf-8")) > 4096:
        raise AmendmentValidationError(f"Enter {label} (up to 4096 bytes).")
    return value


def save(settings: Settings, file_id: str, fields: dict[str, str], relation_id: str | None = None) -> str:
    with closing(connect(settings)) as database, database:
        database.execute("BEGIN IMMEDIATE")
        if relation_id is not None:
            previous = database.execute(
                "SELECT * FROM document_relations WHERE target_file_id = ? AND relation_id = ?",
                (file_id, relation_id),
            ).fetchone()
            if previous is None:
                raise FileNotFoundError("This amendment link is no longer on the card.")
        target = selected_page(settings, database, file_id, fields.get("target_passage_id", ""), "original")
        source = selected_page(
            settings, database, fields.get("instruction_file_id", ""),
            fields.get("instruction_passage_id", ""), "amending",
        )
        if target["document_id"] == source["document_id"]:
            raise AmendmentValidationError("Choose two different documents.")
        ranges = {key: read_offset(fields, key) for key in RANGE_FIELDS}
        if not (0 <= ranges["target_start"] < ranges["target_end"] <= len(target["text"])):
            raise AmendmentValidationError("Select the full position within the original page text.")
        if not (ranges["target_start"] <= ranges["affected_start"] < ranges["affected_end"] <= ranges["target_end"]):
            raise AmendmentValidationError("Select the affected text within the marked position.")
        if not (0 <= ranges["instruction_start"] < ranges["instruction_end"] <= len(source["text"])):
            raise AmendmentValidationError("Select the instruction within the amending page text.")
        annotations = {
            "target_locator": read_text(fields, "target_locator", "the original position label"),
            "instruction_locator": read_text(fields, "instruction_locator", "the instruction label"),
            "notes": read_text(fields, "description", "a description of the change"),
        }
        values = {
            "target_document_id": target["document_id"],
            "target_file_id": file_id,
            "target_page_number": target["page_number"],
            "source_document_id": source["document_id"],
            "source_file_id": source["file_id"],
            "source_page_number": source["page_number"],
            **ranges, **annotations,
        }
        duplicate = database.execute(
            "SELECT * FROM document_relations WHERE " + " AND ".join(f"{key} = :{key}" for key in POSITION_FIELDS),
            values,
        ).fetchone()
        if duplicate is not None:
            existing_id = duplicate["relation_id"]
            if relation_id is None and all(duplicate[key] == value for key, value in annotations.items()):
                return existing_id
            if existing_id != relation_id:
                raise AmendmentConflict(existing_id)
        if relation_id is None:
            relation_id = str(uuid4())
            columns = ", ".join(values)
            parameters = ", ".join(f":{key}" for key in values)
            database.execute(
                f"INSERT INTO document_relations (relation_id, {columns}) VALUES (:relation_id, {parameters})",
                values | {"relation_id": relation_id},
            )
        else:
            position_changed = any(previous[key] != values[key] for key in POSITION_FIELDS)
            if position_changed:
                database.execute(
                    "UPDATE effective_date_confirmations SET needs_review = 1 WHERE relation_id = ?",
                    (relation_id,),
                )
            assignments = ", ".join(f"{key} = :{key}" for key in values)
            database.execute(
                f"""UPDATE document_relations
                    SET {assignments}, position_revision = position_revision + :position_changed
                    WHERE relation_id = :relation_id""",
                values | {"relation_id": relation_id, "position_changed": int(position_changed)},
            )
        return relation_id


def delete(settings: Settings, file_id: str, relation_id: str) -> None:
    with closing(connect(settings)) as database, database:
        cursor = database.execute(
            "DELETE FROM document_relations WHERE target_file_id = ? AND relation_id = ?",
            (file_id, relation_id),
        )
        if not cursor.rowcount:
            raise FileNotFoundError("This amendment link is no longer on the card.")
