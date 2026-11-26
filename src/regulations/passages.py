"""Identity, availability and queries shared by page readers and curation."""

from uuid import UUID

from .config import Settings
from .imports import original_path

PAGE_QUERY = """
SELECT d.document_id, d.title, d.edition_label, d.jurisdiction,
       f.file_id, p.page_number, p.page_label, p.text
FROM file_pages p
JOIN document_files f ON f.file_id = p.file_id
JOIN documents d ON d.document_id = f.document_id
JOIN extraction_runs r ON r.file_id = f.file_id
WHERE r.extraction_status IN ('succeeded', 'partial') AND trim(p.text) <> ''
"""


class PassageNotFound(LookupError):
    pass


class OriginalUnavailable(FileNotFoundError):
    pass


def parse_passage_id(passage_id: str) -> tuple[str, int]:
    try:
        file_id, number = passage_id.rsplit(":", 1)
        page_number = int(number)
        if (str(UUID(file_id)) != file_id or str(page_number) != number
                or not 1 <= page_number <= 2**63 - 1):
            raise ValueError
    except (AttributeError, ValueError) as error:
        raise PassageNotFound("Unknown passage identifier.") from error
    return file_id, page_number


def original_available(settings: Settings, file_id: str, database) -> bool:
    try:
        with original_path(settings, file_id, database).open("rb"):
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


def require_page(settings: Settings, database, file_id: str, page_number: int):
    row = database.execute(
        PAGE_QUERY + " AND f.file_id = ? AND p.page_number = ?", (file_id, page_number)
    ).fetchone()
    if row is None:
        raise PassageNotFound("Unknown passage or no extracted text is available for that page.")
    if not original_available(settings, file_id, database):
        raise OriginalUnavailable("The original PDF is unavailable; this page cannot currently be verified.")
    return row
