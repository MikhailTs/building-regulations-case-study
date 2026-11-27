"""Confirm one substitution per link: spec://mvp/AMENDMENTS#confirmed-replacement."""

from contextlib import closing
from uuid import uuid4

from .amendments import AmendmentValidationError, excerpt, read_offset
from .config import Settings
from .passages import PAGE_QUERY, OriginalUnavailable, original_available, page_identity
from .storage import connect

SELECTION_FIELDS = {"position_revision", "replacement_start", "replacement_end"}
CONFIRMATION_FIELDS = {"selection_id"}


class ReplacementConflict(AmendmentValidationError):
    """The link or selection changed while the form was open."""


def load_relation(database, file_id: str, relation_id: str):
    relation = database.execute(
        "SELECT * FROM document_relations WHERE target_file_id = ? AND relation_id = ?",
        (file_id, relation_id),
    ).fetchone()
    if relation is None:
        raise FileNotFoundError("This amendment link is no longer on the card.")
    return relation


def linked_pages(database, relation):
    pages = database.execute(
        PAGE_QUERY + """
        AND ((f.file_id = :target_file_id AND p.page_number = :target_page_number
              AND d.document_id = :target_document_id)
          OR (f.file_id = :source_file_id AND p.page_number = :source_page_number
              AND d.document_id = :source_document_id))
        """,
        dict(relation),
    )
    by_file = {page["file_id"]: page for page in pages}
    return by_file.get(relation["target_file_id"]), by_file.get(relation["source_file_id"])


def required_pages(settings, database, relation):
    target, source = linked_pages(database, relation)
    if target is None or source is None:
        raise AmendmentValidationError("Both linked pages must have extracted text.")
    if not all(original_available(settings, page["file_id"], database) for page in (target, source)):
        raise OriginalUnavailable("Both original PDFs must be available to verify the replacement.")
    return target, source


def selected_spans(relation, target, source, start, end) -> tuple[str, str] | None:
    if not (0 <= relation["target_start"] <= relation["affected_start"]
            < relation["affected_end"] <= relation["target_end"] <= len(target["text"])):
        return None
    if not (0 <= relation["instruction_start"] <= start < end
            <= relation["instruction_end"] <= len(source["text"])):
        return None
    if not excerpt(target["text"], relation, "affected").strip() or not source["text"][start:end].strip():
        return None
    return excerpt(target["text"], relation, "target"), excerpt(source["text"], relation, "instruction")


def selection_matches(selection, relation, target, source) -> bool:
    return selection is not None and (
        selection["position_revision"] == relation["position_revision"]
        and selected_spans(relation, target, source, selection["replacement_start"], selection["replacement_end"])
        == (selection["original_position"], selection["original_instruction"])
    )


def get_selection(database, relation_id: str):
    return database.execute(
        "SELECT * FROM replacement_selections WHERE relation_id = ?", (relation_id,)
    ).fetchone()


def pieces(relation, target, source, start, end) -> tuple[str, str, str]:
    return (
        target["text"][relation["target_start"]:relation["affected_start"]],
        source["text"][start:end],
        target["text"][relation["affected_end"]:relation["target_end"]],
    )


def editor_context(settings: Settings, file_id: str, relation_id: str) -> dict:
    with closing(connect(settings)) as database:
        database.execute("BEGIN")
        relation = load_relation(database, file_id, relation_id)
        target, source = required_pages(settings, database, relation)
        saved = get_selection(database, relation_id)
        current = selection_matches(saved, relation, target, source)
        return {
            "position_revision": relation["position_revision"],
            "target_locator": relation["target_locator"],
            "instruction_locator": relation["instruction_locator"],
            "original": page_identity(settings, target),
            "instruction": page_identity(settings, source),
            "position_text": excerpt(target["text"], relation, "target"),
            "affected_text": excerpt(target["text"], relation, "affected"),
            "instruction_text": excerpt(source["text"], relation, "instruction"),
            "instruction_start": relation["instruction_start"],
            "selection": dict(saved) if current else None,
            "preview": pieces(relation, target, source, saved["replacement_start"], saved["replacement_end"])
            if current else None,
        }


def save_selection(settings: Settings, file_id: str, relation_id: str, fields: dict[str, str]) -> None:
    with closing(connect(settings)) as database, database:
        database.execute("BEGIN IMMEDIATE")
        relation = load_relation(database, file_id, relation_id)
        if fields.get("position_revision") != str(relation["position_revision"]):
            raise ReplacementConflict("The amendment link changed. Select the replacement again.")
        target, source = required_pages(settings, database, relation)
        try:
            start = read_offset(fields, "replacement_start")
            end = read_offset(fields, "replacement_end")
        except AmendmentValidationError as error:
            raise AmendmentValidationError("Select the exact new words within the marked instruction.") from error
        spans = selected_spans(relation, target, source, start, end)
        if spans is None:
            raise AmendmentValidationError("Select the exact new words within the marked instruction and check the affected text.")
        saved = get_selection(database, relation_id)
        if (selection_matches(saved, relation, target, source)
                and (start, end) == (saved["replacement_start"], saved["replacement_end"])):
            return
        database.execute(
            """INSERT INTO replacement_selections (
                   relation_id, selection_id, position_revision, replacement_start, replacement_end,
                   original_position, original_instruction, confirmed
               ) VALUES (?, ?, ?, ?, ?, ?, ?, 0)
               ON CONFLICT(relation_id) DO UPDATE SET
                   selection_id = excluded.selection_id, position_revision = excluded.position_revision,
                   replacement_start = excluded.replacement_start, replacement_end = excluded.replacement_end,
                   original_position = excluded.original_position, original_instruction = excluded.original_instruction,
                   confirmed = 0""",
            (relation_id, str(uuid4()), relation["position_revision"], start, end, *spans),
        )


def confirm(settings: Settings, file_id: str, relation_id: str, selection_id: str) -> None:
    with closing(connect(settings)) as database, database:
        database.execute("BEGIN IMMEDIATE")
        relation = load_relation(database, file_id, relation_id)
        target, source = required_pages(settings, database, relation)
        saved = get_selection(database, relation_id)
        if not selection_matches(saved, relation, target, source) or saved["selection_id"] != selection_id:
            raise ReplacementConflict("This preview is out of date. Review the current selection before confirming.")
        database.execute("UPDATE replacement_selections SET confirmed = 1 WHERE relation_id = ?", (relation_id,))


def confirmed_variants(database, available: dict[str, bool]):
    rows = database.execute(
        """SELECT a.*, s.replacement_start, s.replacement_end, s.original_position, s.original_instruction
           FROM replacement_selections s JOIN document_relations a USING (relation_id)
           WHERE s.confirmed = 1 AND s.position_revision = a.position_revision
           ORDER BY a.target_file_id, a.target_page_number, a.target_start, a.affected_start, a.relation_id"""
    )
    for relation in rows:
        if not all(available.get(relation[key]) for key in ("target_file_id", "source_file_id")):
            continue
        target, source = linked_pages(database, relation)
        if target is None or source is None:
            continue
        spans = selected_spans(relation, target, source, relation["replacement_start"], relation["replacement_end"])
        if spans == (relation["original_position"], relation["original_instruction"]):
            yield relation, target, source
