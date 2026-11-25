"""Bounded HTTP multipart parsing, independent of PDF extraction."""

from dataclasses import dataclass
from email import policy
from email.parser import BytesParser

from .metadata import ImportValidationError

MAX_UPLOAD_BYTES = 64 * 1024 * 1024
FIELD_NAMES = {
    "title", "document_type", "languages", "edition_label", "jurisdiction",
    "source_page_url", "content_extent", "source_name", "download_url", "csrf_token",
}


@dataclass
class Upload:
    filename: str
    content: bytes
    fields: dict[str, str]


def parse_upload(content_type: str, body: bytes) -> Upload:
    if "\r" in content_type or "\n" in content_type:
        raise ImportValidationError("Invalid upload content type.")
    try:
        header = ("Content-Type: " + content_type + "\r\nMIME-Version: 1.0\r\n\r\n").encode("ascii")
    except UnicodeEncodeError as error:
        raise ImportValidationError("Invalid upload content type.") from error
    message = BytesParser(policy=policy.default).parsebytes(header + body)
    if message.get_content_type() != "multipart/form-data" or not message.is_multipart():
        raise ImportValidationError("Choose one PDF using the upload form.")
    if any(part.defects for part in message.walk()):
        raise ImportValidationError("The upload is incomplete or malformed. Please select the file again.")
    fields = {}
    uploaded = None
    for part in message.iter_parts():
        if part.is_multipart() or part.get_content_disposition() != "form-data":
            raise ImportValidationError("Invalid multipart form.")
        if part.get("Content-Transfer-Encoding") not in (None, "binary", "8bit"):
            raise ImportValidationError("Encoded multipart files are not supported.")
        name = part.get_param("name", header="Content-Disposition")
        payload = part.get_payload(decode=True)
        if not isinstance(payload, bytes):
            raise ImportValidationError("Invalid upload content.")
        filename = part.get_filename()
        if name == "pdf":
            if uploaded is not None or not filename or not payload:
                raise ImportValidationError("Select exactly one non-empty PDF.")
            # A browser may include a display path; it never controls storage paths.
            filename = filename.replace("\\", "/").rsplit("/", 1)[-1]
            if not filename or len(filename) > 512 or any(ord(c) < 32 for c in filename):
                raise ImportValidationError("Invalid original filename.")
            uploaded = (filename, payload)
        else:
            if name not in FIELD_NAMES or name in fields or filename is not None:
                raise ImportValidationError("Unexpected or repeated form field.")
            if len(payload) > 4096:
                raise ImportValidationError("A metadata field is too long (maximum 4096 bytes).")
            try:
                fields[name] = payload.decode("utf-8")
            except UnicodeDecodeError as error:
                raise ImportValidationError("Metadata must use UTF-8 text.") from error
    if uploaded is None:
        raise ImportValidationError("Choose one non-empty PDF.")
    return Upload(uploaded[0], uploaded[1], fields)
