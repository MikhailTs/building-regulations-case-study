"""Synchronous page extraction for spec://mvp/SEARCH#extraction; no OCR."""

from dataclasses import dataclass
from datetime import datetime, timezone
from io import BytesIO

import pypdf
from pypdf.errors import PyPdfError

from .metadata import ImportValidationError


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class ExtractedPage:
    number: int
    text: str
    error: str | None = None


@dataclass(frozen=True)
class Extraction:
    pages: tuple[ExtractedPage, ...]
    status: str
    error_details: str | None
    started_at: str
    completed_at: str
    extractor_name: str = "pypdf"
    extractor_version: str = pypdf.__version__


def extract_pdf(content: bytes) -> Extraction:
    started_at = utc_now()
    try:
        reader = pypdf.PdfReader(BytesIO(content))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ImportValidationError("This PDF requires a password. Upload an unencrypted copy.")
        count = len(reader.pages)
        if not count:
            raise ImportValidationError("The PDF contains no pages.")
    except (PyPdfError, ValueError, TypeError, KeyError, IndexError, OverflowError) as error:
        raise ImportValidationError("The PDF could not be read: " + str(error)) from error
    pages = []
    for index in range(count):
        try:
            text = reader.pages[index].extract_text() or ""
            pages.append(ExtractedPage(index + 1, text if text.strip() else ""))
        except (PyPdfError, ValueError, TypeError, KeyError, IndexError, OverflowError, NotImplementedError, AssertionError) as error:
            detail = str(error).strip() or f"The PDF parser rejected this page ({type(error).__name__})."
            pages.append(ExtractedPage(index + 1, "", "Text extraction failed: " + detail))
    missing = [page.number for page in pages if not page.text.strip()]
    if len(missing) == count:
        status, reason = "failed", "No extractable text was found in this PDF. OCR is not available."
    elif missing:
        status, reason = "partial", "Some pages have no extracted text. The cause may be unknown."
    else:
        status, reason = "succeeded", None
    if any(page.error for page in pages):
        reason = (reason or "") + " " + "; ".join(
            f"Page {page.number}: {page.error}" for page in pages if page.error
        )
    return Extraction(tuple(pages), status, reason, started_at, utc_now())
