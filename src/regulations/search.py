"""Shared page search/retrieval: spec://mvp/SEARCH#search and its coverage contract."""

import re
from contextlib import closing
from uuid import UUID

from .config import Settings
from .imports import CARD_QUERY, original_path
from .storage import connect

PAGE_QUERY = """
SELECT d.document_id, d.title, d.edition_label, d.jurisdiction,
       f.file_id, p.page_number, p.page_label, p.text
FROM file_pages p
JOIN document_files f ON f.file_id = p.file_id
JOIN documents d ON d.document_id = f.document_id
JOIN extraction_runs r ON r.file_id = f.file_id
WHERE r.extraction_status IN ('succeeded', 'partial') AND trim(p.text) <> ''
"""


class InvalidQuery(ValueError):
    pass


class PassageNotFound(LookupError):
    pass


class OriginalUnavailable(FileNotFoundError):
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


def original_available(settings: Settings, file_id: str) -> bool:
    try:
        with original_path(settings, file_id).open("rb"):
            return True
    except OSError:
        return False


def page_identity(settings: Settings, row) -> dict:
    return {
        "passage_id": f'{row["file_id"]}:{row["page_number"]}',
        "document_id": row["document_id"], "file_id": row["file_id"],
        "title": row["title"], "edition_label": row["edition_label"],
        "jurisdiction": row["jurisdiction"], "page_number": row["page_number"],
        "page_label": row["page_label"],
        "original_url": f'{settings.http_base_url}/files/{row["file_id"]}#page={row["page_number"]}',
    }


def search(settings: Settings, query: str) -> dict:
    if not isinstance(query, str) or not (needle := " ".join(query.casefold().split())):
        raise InvalidQuery("Enter a word or phrase to search for.")
    results, issues, available = [], [], {}
    with closing(connect(settings)) as database:
        database.execute("BEGIN")  # One snapshot of committed extraction results.
        for row in database.execute(CARD_QUERY + " ORDER BY d.title COLLATE NOCASE, f.file_id"):
            file_id = row["file_id"]
            available[file_id] = original_available(settings, file_id)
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
            normalized, offsets = normalized_text(row["text"])
            start = normalized.find(needle)
            if start == -1:
                continue
            first, last = offsets[start], offsets[start + len(needle) - 1] + 1
            left, right = max(0, first - 100), min(len(row["text"]), last + 100)
            snippet = ("…" if left else "") + row["text"][left:right] + ("…" if right < len(row["text"]) else "")
            results.append(page_identity(settings, row) | {"snippet": snippet})
    return {"query": query, "results": results, "issues": issues}


def get_passage(settings: Settings, passage_id: str) -> dict:
    try:
        file_id, number = passage_id.rsplit(":", 1)
        page_number = int(number)
        if (str(UUID(file_id)) != file_id or str(page_number) != number
                or not 1 <= page_number <= 2**63 - 1):
            raise ValueError
    except (AttributeError, ValueError) as error:
        raise PassageNotFound("Unknown passage identifier.") from error
    with closing(connect(settings)) as database:
        row = database.execute(PAGE_QUERY + " AND f.file_id = ? AND p.page_number = ?", (file_id, page_number)).fetchone()
    if row is None:
        raise PassageNotFound("Unknown passage or no extracted text is available for that page.")
    if not original_available(settings, file_id):
        raise OriginalUnavailable("The original PDF is unavailable; this page cannot currently be verified.")
    return page_identity(settings, row) | {"text": row["text"]}
