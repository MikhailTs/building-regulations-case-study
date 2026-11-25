"""Administrator input for spec://common/METADATA#import-minimum."""

import re
from dataclasses import asdict, dataclass
from urllib.parse import urlsplit

DOCUMENT_TYPES = (
    "act", "ordinance", "municipal_bylaw", "administrative_provision",
    "model_provision", "certification_manual", "technical_guidance", "other",
)
CONTENT_EXTENTS = ("unknown", "complete", "excerpt", "selected_pages")


class ImportValidationError(ValueError):
    """Invalid administrator input or an unreadable PDF."""


@dataclass(frozen=True)
class ImportMetadata:
    title: str
    document_type: str
    languages: tuple[str, ...]
    edition_label: str | None = None
    jurisdiction: str | None = None
    source_page_url: str | None = None
    content_extent: str = "unknown"
    source_name: str | None = None
    download_url: str | None = None

    @classmethod
    def from_fields(cls, fields: dict[str, str]) -> "ImportMetadata":
        values = {key: value.strip() for key, value in fields.items()}
        title = values.get("title", "")
        if not title:
            raise ImportValidationError("Enter the document title.")
        document_type = values.get("document_type", "")
        if document_type not in DOCUMENT_TYPES:
            raise ImportValidationError("Select a document type.")
        languages = tuple(sorted(set(re.split(r"[,\s]+", values.get("languages", "").lower()))))
        pattern = r"(?:[a-z]{2,8}(?:-[a-z0-9]{1,8})*|[ix](?:-[a-z0-9]{1,8})+)"
        if not languages or any(not re.fullmatch(pattern, item) for item in languages):
            raise ImportValidationError("Enter language tags, for example de or de, en.")
        extent = values.get("content_extent") or "unknown"
        if extent not in CONTENT_EXTENTS:
            raise ImportValidationError("Select a valid file extent.")
        for key in ("source_page_url", "download_url"):
            if values.get(key):
                try:
                    url = urlsplit(values[key])
                    valid = url.scheme in ("http", "https") and bool(url.hostname)
                except ValueError:
                    valid = False
                if not valid:
                    raise ImportValidationError("Source URLs must be absolute HTTP or HTTPS URLs.")
        optional = {
            key: values.get(key) or None
            for key in ("edition_label", "jurisdiction", "source_page_url", "source_name", "download_url")
        }
        return cls(title, document_type, languages, content_extent=extent, **optional)

    def as_record(self) -> dict:
        record = asdict(self)
        record["languages"] = list(self.languages)
        return record
