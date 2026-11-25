"""Request validation independently of PDF parsing or persistence."""

import unittest

from regulations.metadata import ImportMetadata, ImportValidationError
from regulations.uploads import parse_upload


def multipart(parts):
    body = bytearray()
    for name, filename, payload in parts:
        disposition = f'Content-Disposition: form-data; name="{name}"'
        if filename is not None:
            disposition += f'; filename="{filename}"'
        body.extend(b"--test-boundary\r\n" + disposition.encode() + b"\r\n\r\n")
        body.extend(payload + b"\r\n")
    body.extend(b"--test-boundary--\r\n")
    return "multipart/form-data; boundary=test-boundary", bytes(body)


class UploadParsingTests(unittest.TestCase):
    def test_binary_bytes_and_unicode_metadata_are_preserved(self):
        binary = b"%PDF-1.7\r\n\x00\xff\xfe\r\n"
        result = parse_upload(*multipart([
            ("title", None, "Zulässige Geschoßfläche".encode()),
            ("pdf", "../../original.pdf", binary),
        ]))
        self.assertEqual(result.content, binary)
        self.assertEqual(result.filename, "original.pdf")
        self.assertEqual(result.fields["title"], "Zulässige Geschoßfläche")

    def test_missing_multiple_and_malformed_files_are_rejected(self):
        invalid = [
            multipart([("title", None, b"Title")]),
            multipart([("pdf", "a.pdf", b"a"), ("pdf", "b.pdf", b"b")]),
            multipart([("pdf", "a.pdf", b"")]),
            multipart([("pdf", "a.pdf", b"a"), ("title", None, b"a"), ("title", None, b"b")]),
            ("multipart/form-data; boundary=missing", b"not multipart"),
            ("application/pdf", b"%PDF-1.7"),
        ]
        for request in invalid:
            with self.subTest(request=request), self.assertRaises(ImportValidationError):
                parse_upload(*request)

    def test_metadata_unknowns_and_distinct_source_urls(self):
        metadata = ImportMetadata.from_fields({
            "title": "  Title  ", "document_type": "act", "languages": "de, EN de",
            "source_page_url": "https://example.org/publication", "download_url": "https://example.org/file.pdf",
        })
        self.assertEqual(metadata.title, "Title")
        self.assertEqual(metadata.languages, ("de", "en"))
        self.assertIsNone(metadata.edition_label)
        self.assertIsNone(metadata.source_name)
        self.assertNotEqual(metadata.source_page_url, metadata.download_url)
        for change in ({"title": " "}, {"document_type": "invented"}, {"languages": ""}, {"download_url": "javascript:alert(1)"}):
            fields = {"title": "Title", "document_type": "act", "languages": "de"} | change
            with self.subTest(change=change), self.assertRaises(ImportValidationError):
                ImportMetadata.from_fields(fields)
