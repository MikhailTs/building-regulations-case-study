"""Confirmed calendar boundaries for an amendment's exact affected range."""

import json
import re
from collections import defaultdict
from contextlib import closing
from datetime import date, timedelta
from hashlib import sha256
from uuid import uuid4

from .amendments import excerpt
from .config import Settings
from .extraction import utc_now
from .passages import OriginalUnavailable, PassageNotFound, original_available, page_identity, parse_passage_id, require_page
from .storage import connect

BOUNDARIES = ("effective_from", "effective_to")
SPAN_KEYS = {"passage_id", "start", "end"}
FORM_FIELDS = frozenset(("boundary", "source_date", "basis", "source_spans", "revision", "verified"))
EVIDENCE_QUERY = """
SELECT e.*, s.file_id, s.page_number, s.start_offset, s.end_offset,
       p.page_label, p.text, d.document_id, d.title, d.edition_label, d.jurisdiction
FROM effective_date_confirmations e
JOIN effective_date_sources s ON s.confirmation_id = e.confirmation_id
JOIN file_pages p ON (p.file_id, p.page_number) = (s.file_id, s.page_number)
JOIN document_files f ON f.file_id = s.file_id
JOIN documents d ON d.document_id = f.document_id
"""


class DateValidationError(ValueError):
    pass


def relation_for_card(database, file_id: str, relation_id: str):
    relation = database.execute(
        "SELECT * FROM document_relations WHERE target_file_id = ? AND relation_id = ?",
        (file_id, relation_id),
    ).fetchone()
    if relation is None:
        raise FileNotFoundError("This amendment link is no longer on the card.")
    return relation


def position_revision(relation) -> str:
    revision = f'{relation["relation_id"]}:{relation["position_revision"]}'
    return sha256(revision.encode("ascii")).hexdigest()


def normalized_date(boundary: str, source_date: str, basis: str) -> str:
    if boundary not in BOUNDARIES or basis not in ("stated", "day_before_cessation"):
        raise DateValidationError("Choose a date boundary and how the source states it.")
    if basis == "day_before_cessation" and boundary != "effective_to":
        raise DateValidationError("Only the last day can be calculated from an explicit cessation date.")
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", source_date):
        raise DateValidationError("Enter a calendar date in YYYY-MM-DD format.")
    try:
        day = date.fromisoformat(source_date)
        if basis == "day_before_cessation":
            day -= timedelta(days=1)
    except (ValueError, OverflowError) as error:
        raise DateValidationError("Enter a valid source date and calendar boundary.") from error
    return day.isoformat()


def verified_spans(settings, database, encoded: str) -> tuple:
    try:
        values = json.loads(encoded)
    except (ValueError, RecursionError) as error:
        raise DateValidationError("Select the evidence text on the source pages.") from error
    if not isinstance(values, list) or not values:
        raise DateValidationError("Select evidence text on at least one source page.")
    spans, page_lengths = set(), {}
    for span in values:
        if not isinstance(span, dict) or set(span) != SPAN_KEYS:
            raise DateValidationError("Select the evidence text on each source page.")
        start, end = span["start"], span["end"]
        try:
            file_id, number = parse_passage_id(span["passage_id"])
            key = (file_id, number)
            if key not in page_lengths:
                page_lengths[key] = len(require_page(settings, database, *key)["text"])
        except (PassageNotFound, OriginalUnavailable) as error:
            raise DateValidationError("Each evidence page must have extracted text and an available original.") from error
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= page_lengths[key]:
            raise DateValidationError("Select a non-empty span within each evidence page.")
        spans.add((*key, start, end))
    return tuple(sorted(spans))


def save(settings: Settings, file_id: str, relation_id: str, fields: dict[str, str],
         confirmation_id: str | None = None) -> str:
    boundary, source_date, basis = (fields.get(key, "") for key in ("boundary", "source_date", "basis"))
    day = normalized_date(boundary, source_date, basis)
    if fields.get("verified") != "yes":
        raise DateValidationError("Confirm that you checked the date and its scope against the original PDFs.")
    with closing(connect(settings)) as database, database:
        database.execute("BEGIN IMMEDIATE")
        relation = relation_for_card(database, file_id, relation_id)
        if fields.get("revision") != position_revision(relation):
            raise DateValidationError("The amendment selections have changed. Review the updated text before confirming.")
        if confirmation_id is not None and database.execute(
            "SELECT 1 FROM effective_date_confirmations WHERE relation_id = ? AND confirmation_id = ?",
            (relation_id, confirmation_id),
        ).fetchone() is None:
            raise FileNotFoundError("This date confirmation is no longer on the amendment.")
        spans = verified_spans(settings, database, fields.get("source_spans", ""))
        for existing in database.execute(
            """SELECT confirmation_id, needs_review FROM effective_date_confirmations
               WHERE relation_id = ? AND boundary = ? AND source_date = ? AND basis = ?
               ORDER BY needs_review, confirmation_id""",
            (relation_id, boundary, source_date, basis),
        ):
            existing_id = existing["confirmation_id"]
            previous_spans = tuple(map(tuple, database.execute(
                """SELECT file_id, page_number, start_offset, end_offset FROM effective_date_sources
                   WHERE confirmation_id = ? ORDER BY file_id, page_number, start_offset, end_offset""",
                (existing_id,),
            )))
            if spans != previous_spans:
                continue
            if confirmation_id is not None and confirmation_id != existing_id:
                raise DateValidationError("The same confirmation already exists. Open it from the list to review it.")
            if not existing["needs_review"]:
                return existing_id
            confirmation_id = existing_id
            break

        if confirmation_id is None:
            confirmation_id = str(uuid4())
            database.execute(
                """INSERT INTO effective_date_confirmations
                   (confirmation_id, relation_id, boundary, source_date, normalized_date, basis, confirmed_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (confirmation_id, relation_id, boundary, source_date, day, basis, utc_now()),
            )
        else:
            database.execute(
                """UPDATE effective_date_confirmations
                   SET boundary = ?, source_date = ?, normalized_date = ?, basis = ?, confirmed_at = ?, needs_review = 0
                   WHERE confirmation_id = ?""",
                (boundary, source_date, day, basis, utc_now(), confirmation_id),
            )
            database.execute("DELETE FROM effective_date_sources WHERE confirmation_id = ?", (confirmation_id,))
        database.executemany(
            """INSERT INTO effective_date_sources
               (confirmation_id, file_id, page_number, start_offset, end_offset) VALUES (?, ?, ?, ?, ?)""",
            [(confirmation_id, *span) for span in spans],
        )
        return confirmation_id


def withdraw(settings: Settings, file_id: str, relation_id: str, confirmation_id: str) -> None:
    with closing(connect(settings)) as database, database:
        database.execute("BEGIN IMMEDIATE")
        relation_for_card(database, file_id, relation_id)
        removed = database.execute(
            "DELETE FROM effective_date_confirmations WHERE relation_id = ? AND confirmation_id = ?",
            (relation_id, confirmation_id),
        )
        if not removed.rowcount:
            raise FileNotFoundError("This date confirmation is no longer on the amendment.")


def records(settings, database, where: str, parameters: tuple, available: dict) -> list[dict]:
    confirmations = {}
    for row in database.execute(
        EVIDENCE_QUERY + where + " ORDER BY e.confirmation_id, s.file_id, s.page_number, s.start_offset, s.end_offset",
        parameters,
    ):
        source_id = row["file_id"]
        if source_id not in available:
            available[source_id] = original_available(settings, source_id, database)
        page = page_identity(settings, row)
        source = {
            "passage_id": page["passage_id"], "title": page["title"], "page_number": page["page_number"],
            "excerpt": row["text"][row["start_offset"]:row["end_offset"]],
            "original_available": available[source_id],
            "original_url": page["original_url"] if available[source_id] else None,
        }
        key = row["confirmation_id"]
        if key not in confirmations:
            confirmations[key] = {
                field: row[field] for field in ("confirmation_id", "relation_id", "boundary", "source_date",
                                                "normalized_date", "basis", "confirmed_at", "needs_review")
            } | {"sources": [], "spans": []}
        confirmations[key]["sources"].append(source)
        confirmations[key]["spans"].append({
            "passage_id": page["passage_id"], "start": row["start_offset"], "end": row["end_offset"],
        })
    return list(confirmations.values())


def admin_context(settings: Settings, file_id: str, relation_id: str) -> dict:
    with closing(connect(settings)) as database:
        database.execute("BEGIN")
        relation = relation_for_card(database, file_id, relation_id)
        target = database.execute(
            "SELECT text FROM file_pages WHERE file_id = ? AND page_number = ?",
            (file_id, relation["target_page_number"]),
        ).fetchone()
        source = database.execute(
            "SELECT text FROM file_pages WHERE file_id = ? AND page_number = ?",
            (relation["source_file_id"], relation["source_page_number"]),
        ).fetchone()
        return {
            "relation_id": relation_id, "revision": position_revision(relation),
            "target_locator": relation["target_locator"], "instruction_locator": relation["instruction_locator"],
            "affected_excerpt": excerpt(target["text"], relation, "affected"),
            "instruction_excerpt": excerpt(source["text"], relation, "instruction"),
            "confirmations": records(settings, database, " WHERE e.relation_id = ?", (relation_id,), {}),
        }


def resolve_boundary(confirmations: list[dict]) -> dict:
    evidence = [{key: item[key] for key in ("source_date", "normalized_date", "basis", "sources")}
                for item in confirmations]
    values = {item["normalized_date"] for item in confirmations}
    if not values:
        return {"status": "unknown", "date": None, "reason": None, "evidence": []}
    if len(values) > 1:
        return {"status": "conflicting", "date": None, "reason": "dates_disagree", "evidence": evidence}
    complete = [item for item in evidence if all(source["original_available"] for source in item["sources"])]
    if not complete:
        return {"status": "source_unavailable", "date": None, "reason": None, "evidence": evidence}
    return {"status": "confirmed", "date": next(iter(values)), "reason": None, "evidence": complete}


def for_page(settings, database, file_id, page_number, text, relations, available, match=None) -> dict:
    if not relations:
        return {"scopes": []}
    by_relation = defaultdict(list)
    for item in records(settings, database, """
        WHERE e.needs_review = 0 AND e.relation_id IN (
            SELECT relation_id FROM document_relations WHERE target_file_id = ? AND target_page_number = ?
        )""", (file_id, page_number), available):
        by_relation[item["relation_id"]].append(item)
    grouped = defaultdict(list)
    for relation in relations:
        grouped[relation["affected_start"], relation["affected_end"]].append(relation)
    scopes = []
    for (start, end), group in sorted(grouped.items()):
        relation_ids = [row["relation_id"] for row in group]
        evidence = {key: {} for key in BOUNDARIES}
        for relation_id in relation_ids:
            for item in by_relation[relation_id]:
                identity = (item["source_date"], item["basis"],
                            tuple((span["passage_id"], span["start"], span["end"]) for span in item["spans"]))
                evidence[item["boundary"]][identity] = item
        boundaries = {key: resolve_boundary(list(evidence[key].values())) for key in BOUNDARIES}
        first, last = (boundaries[key]["date"] for key in BOUNDARIES)
        if first is not None and last is not None and first > last:
            for boundary in boundaries.values():
                boundary.update(status="conflicting", date=None, reason="inverted_interval")
        scope = {
            "target_locator": group[0]["target_locator"], "affected_excerpt": text[start:end],
            "relation_ids": relation_ids, **boundaries,
        }
        if match is not None:
            first_offset, end_offset = match
            scope["applies_to_displayed_match"] = start < end_offset and first_offset < end
        scopes.append(scope)
    return {"scopes": scopes}
