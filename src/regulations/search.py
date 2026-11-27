"""Shared page search/retrieval: spec://mvp/SEARCH#search and its coverage contract."""

import re
from bisect import bisect_right
from contextlib import closing

from . import amendments, effective_dates, replacements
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


def replacement_results(settings: Settings, database, available: dict[str, bool], needle: str) -> list[dict]:
    results = []
    for relation, target, source in replacements.confirmed_variants(database, available):
        before, inserted, after = replacements.pieces(
            relation, target, source, relation["replacement_start"], relation["replacement_end"],
        )
        variant = before + inserted + after
        inserted_start, inserted_end = len(before), len(before) + len(inserted)
        normalized, offsets = normalized_text(variant)
        start = normalized.find(needle)
        while start != -1:
            first = offsets[start]
            last = offsets[start + len(needle) - 1] + 1
            if first >= inserted_end:
                break
            if last > inserted_start:
                left, right = max(0, first - 100), min(len(variant), last + 100)
                segments = []
                for origin, variant_start, length, source_start in (
                    ("original", 0, len(before), relation["target_start"]),
                    ("instruction", inserted_start, len(inserted), relation["replacement_start"]),
                    ("original", inserted_end, len(after), relation["affected_end"]),
                ):
                    segment_start = max(left, variant_start)
                    segment_end = min(right, variant_start + length)
                    if segment_start < segment_end:
                        segments.append({
                            "source": origin, "text": variant[segment_start:segment_end],
                            "start_offset": source_start + segment_start - variant_start,
                            "end_offset": source_start + segment_end - variant_start,
                        })
                results.append({
                    "kind": "confirmed_replacement",
                    "relation_id": relation["relation_id"],
                    "target_locator": relation["target_locator"],
                    "original": page_identity(settings, target),
                    "instruction": page_identity(settings, source) | {"locator": relation["instruction_locator"]},
                    "segments": segments,
                    "snippet": ("…" if left else "") + variant[left:right] + ("…" if right < len(variant) else ""),
                })
                break
            start = normalized.find(needle, start + 1)
    return results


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
        derived = replacement_results(settings, database, available, needle)
    return {"query": query, "results": results, "replacement_results": derived, "issues": issues}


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
