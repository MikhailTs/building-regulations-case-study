"""Shared page search/retrieval: spec://mvp/SEARCH#search and its coverage contract."""

import re
from bisect import bisect_right
from contextlib import closing

from . import amendments, effective_dates
from .config import Settings
from .imports import CARD_QUERY
from .passages import (
    PAGE_QUERY, OriginalUnavailable, PassageNotFound, original_available,
    page_identity, parse_passage_id, require_page,
)
from .storage import connect

class InvalidQuery(ValueError):
    pass


def normalized_text(text: str) -> tuple[str, list[int]]:
    """Keep original character offsets even when casefold expands ß to ss."""
    characters, offsets = [], []
    for token in re.finditer(r"\s+|\S", text):
        value = token.group()
        if value.isspace():
            if characters:
                characters.append(" ")
                offsets.append(token.start())
        else:
            folded = value.casefold()
            characters.extend(folded)
            offsets.extend([token.start()] * len(folded))
    if characters and characters[-1] == " ":
        characters.pop()
        offsets.pop()
    return "".join(characters), offsets


def match_overlap(normalized, offsets, needle, start):
    starts, ends = [], []
    while start != -1:
        starts.append(offsets[start])
        ends.append(offsets[start + len(needle) - 1] + 1)
        start = normalized.find(needle, start + 1)

    def overlaps(left: int, right: int) -> bool:
        # Includes overlapping hits and casefold expansions mapped to one character.
        index = bisect_right(ends, left)
        return index < len(starts) and starts[index] < right

    return overlaps


def search(settings: Settings, query: str) -> dict:
    if not isinstance(query, str) or not (needle := " ".join(query.casefold().split())):
        raise InvalidQuery("Enter a word or phrase to search for.")
    results, issues, available = [], [], {}
    with closing(connect(settings)) as database:
        database.execute("BEGIN")  # One snapshot of committed extraction results.
        for row in database.execute(CARD_QUERY + " ORDER BY d.title COLLATE NOCASE, f.file_id"):
            file_id = row["file_id"]
            available[file_id] = original_available(settings, file_id, database)
            reasons = []
            if row["extraction_status"] == "failed":
                reasons.append("extraction_failed")
            elif row["extraction_status"] == "partial":
                reasons.append("partial_extraction")
            elif row["extraction_status"] != "succeeded":
                reasons.append("extraction_not_complete")
            if not available[file_id]:
                reasons.append("original_unavailable")
            if reasons:
                missing = [p[0] for p in database.execute(
                    "SELECT page_number FROM file_pages WHERE file_id = ? AND trim(text) = '' ORDER BY page_number",
                    (file_id,),
                )]
                issues.append({
                    "document_id": row["document_id"], "file_id": file_id,
                    "title": row["title"], "extraction_status": row["extraction_status"],
                    "reasons": reasons, "missing_pages": missing,
                    "original_available": available[file_id], "error_details": row["error_details"],
                })
        for row in database.execute(PAGE_QUERY + " ORDER BY d.title COLLATE NOCASE, f.file_id, p.page_number"):
            if not available.get(row["file_id"], False):
                continue
            text = row["text"]
            normalized, offsets = normalized_text(text)
            start = normalized.find(needle)
            if start == -1:
                continue
            first, last = offsets[start], offsets[start + len(needle) - 1] + 1
            left, right = max(0, first - 100), min(len(text), last + 100)
            snippet = ("…" if left else "") + text[left:right] + ("…" if right < len(text) else "")
            relations = amendments.rows_for_page(database, row["file_id"], row["page_number"])
            links, dated_ranges = [], []
            if relations:
                overlaps = match_overlap(normalized, offsets, needle, start)
                for relation in relations:
                    if overlaps(relation["target_start"], relation["target_end"]):
                        changed = overlaps(relation["affected_start"], relation["affected_end"])
                        links.append(amendments.reader_record(settings, relation, text, available[relation["source_file_id"]])
                                     | {"match_overlaps_change": changed})
                        if changed:
                            dated_ranges.append(relation)
            results.append(page_identity(settings, row) | {
                "snippet": snippet, "amendments": links,
                "effective_dates": effective_dates.for_page(
                    settings, database, row["file_id"], row["page_number"], text, dated_ranges, available, (first, last),
                ),
            })
    return {"query": query, "results": results, "issues": issues}


def get_passage(settings: Settings, passage_id: str) -> dict:
    file_id, page_number = parse_passage_id(passage_id)
    with closing(connect(settings)) as database:
        database.execute("BEGIN")
        row = require_page(settings, database, file_id, page_number)
        relations = amendments.rows_for_page(database, file_id, page_number)
        available = {
            source_id: original_available(settings, source_id, database)
            for source_id in {relation["source_file_id"] for relation in relations}
        }
        return page_identity(settings, row) | {
            "text": row["text"],
            "amendments": [
                amendments.reader_record(settings, relation, row["text"], available[relation["source_file_id"]])
                for relation in relations
            ],
            "effective_dates": effective_dates.for_page(
                settings, database, file_id, page_number, row["text"], relations, available,
            ),
        }
