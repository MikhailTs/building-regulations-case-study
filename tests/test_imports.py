"""Import acceptance for spec://mvp/SEARCH#import and its storage/extraction dependencies."""

import hashlib
import http.client
import re
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from pypdf import PdfReader, PdfWriter
from pypdf.errors import PdfReadError
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from regulations.config import Settings
from regulations.extraction import extract_pdf
from regulations.imports import ImportConflict
from regulations.metadata import ImportValidationError
from regulations.runtime import create_application
from regulations.uploads import MAX_UPLOAD_BYTES
from regulations.views import document_card
from test_runtime import http_client
from test_uploads import multipart


def pdf_bytes(texts=("A test source page",), password=None):
    writer = PdfWriter()
    for text in texts:
        page = writer.add_blank_page(width=300, height=200)
        if text is not None:
            font = DictionaryObject({
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            })
            page[NameObject("/Resources")] = DictionaryObject({
                NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
            })
            stream = DecodedStreamObject()
            escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            stream.set_data(f"BT /F1 12 Tf 30 100 Td ({escaped}) Tj ET".encode("latin-1"))
            page[NameObject("/Contents")] = writer._add_object(stream)
    if password:
        writer.encrypt(password)
    with BytesIO() as output:
        writer.write(output)
        return output.getvalue()


def broken_content_pdf(good_first=True):
    """Real damaged inline-image operands that make pypdf 7.1.1 assert."""
    reader = PdfReader(BytesIO(pdf_bytes(("Good page", "Second page") if good_first else ("Only page",))))
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    stream = DecodedStreamObject()
    stream.set_data(b"1 BI /W 1 /H 1 /BPC 8 /CS /G ID x EI BT /F1 12 Tf (x) Tj ET")
    writer.pages[-1][NameObject("/Contents")] = writer._add_object(stream)
    with BytesIO() as output:
        writer.write(output)
        return output.getvalue()


class ImportFixture:
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.settings = Settings(Path(self.temp.name))
        self.app = create_application(self.settings)
        self.fields = {"title": "A document", "document_type": "act", "languages": "de"}

    def counts(self):
        with closing(sqlite3.connect(self.settings.database_path)) as database:
            return tuple(database.execute("SELECT count(*) FROM " + table).fetchone()[0]
                         for table in ("documents", "document_files", "file_pages", "extraction_runs"))


class ImportTests(ImportFixture, unittest.TestCase):
    def test_minimal_metadata_ids_exact_original_and_physical_pages(self):
        content = pdf_bytes(("First page", "Second page"))
        record = self.app.import_pdf("2025-12-31-title.pdf", content, self.fields).record
        self.assertEqual(self.app.original_path(record["file_id"]).read_bytes(), content)
        self.assertEqual(record["sha256"], hashlib.sha256(content).hexdigest())
        self.assertEqual(record["file_size_bytes"], len(content))
        for key in ("file_id", "document_id", "document_family_id", "extraction_run_id"):
            UUID(record[key])
        for key in ("edition_label", "jurisdiction", "source_name", "source_page_url", "download_url"):
            self.assertIsNone(record[key])
        self.assertEqual(record["languages"], ["de"])
        self.assertEqual(record["mime_type"], "application/pdf")
        self.assertEqual(record["extraction_status"], "succeeded")
        self.assertEqual(record["missing_pages"], [])
        for key in ("imported_at", "created_at", "updated_at", "started_at", "completed_at"):
            self.assertTrue(record[key].endswith("+00:00"))
        with closing(sqlite3.connect(self.settings.database_path)) as database:
            pages = database.execute("SELECT page_number, text, page_label FROM file_pages ORDER BY page_number").fetchall()
        self.assertEqual([row[0] for row in pages], [1, 2])
        self.assertIn("First page", pages[0][1])
        self.assertIn("Second page", pages[1][1])
        self.assertTrue(all(row[2] is None for row in pages))
        self.assertEqual(self.counts(), (1, 1, 2, 1))

    def test_repeat_conflict_and_same_name_different_bytes_survive_restart(self):
        content = pdf_bytes()
        record = self.app.import_pdf("same.pdf", content, self.fields).record
        repeated = self.app.import_pdf("renamed.pdf", content, self.fields)
        self.assertTrue(repeated.duplicate)
        self.assertEqual(repeated.record, record)
        with self.assertRaises(ImportConflict) as conflict:
            self.app.import_pdf("same.pdf", content, self.fields | {"title": "Different title"})
        self.assertEqual(conflict.exception.record["file_id"], record["file_id"])
        self.assertIn("title", str(conflict.exception))
        second = self.app.import_pdf("same.pdf", pdf_bytes(("Other bytes",)), self.fields).record
        self.assertNotEqual(second["file_id"], record["file_id"])
        restarted = create_application(self.settings)
        self.assertEqual(restarted.original_path(record["file_id"]).read_bytes(), content)
        self.assertEqual(restarted.get_import(record["file_id"]), record)
        self.assertEqual(self.counts(), (2, 2, 2, 2))

    def test_concurrent_identical_uploads_create_one_card_and_original(self):
        barrier = threading.Barrier(2)
        content = pdf_bytes()

        def upload():
            barrier.wait(timeout=5)
            return self.app.import_pdf("same.pdf", content, self.fields)

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(upload) for _ in range(2)]
            results = [future.result(timeout=15) for future in futures]
        self.assertEqual({result.record["file_id"] for result in results}, {results[0].record["file_id"]})
        self.assertEqual(sum(result.duplicate for result in results), 1)
        self.assertEqual(self.counts(), (1, 1, 1, 1))
        self.assertEqual(len(list(self.settings.originals_dir.iterdir())), 1)

    def test_original_write_failure_has_no_visible_or_partial_record(self):
        with patch("regulations.imports.os.fsync", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.app.import_pdf("a.pdf", pdf_bytes(), self.fields)
        self.assertEqual(self.counts(), (0, 0, 0, 0))
        self.assertEqual(self.app.list_imports(), [])
        self.assertEqual(list(self.settings.originals_dir.iterdir()), [])

    def test_partial_and_textless_pdf_report_physical_missing_pages(self):
        partial = self.app.import_pdf("partial.pdf", pdf_bytes(("Text", None, "  ", "Last page")), self.fields).record
        self.assertEqual(partial["extraction_status"], "partial")
        self.assertEqual(partial["missing_pages"], [2, 3])
        self.assertIn("cause may be unknown", document_card(partial))
        content = pdf_bytes((None, None))
        failed = self.app.import_pdf("scan.pdf", content, self.fields).record
        self.assertEqual(failed["extraction_status"], "failed")
        self.assertEqual(failed["missing_pages"], [1, 2])
        self.assertIn("No extractable text", failed["error_details"])
        self.assertEqual(self.app.import_pdf("scan.pdf", content, self.fields).record, failed)
        self.assertTrue(failed["original_available"])

    def test_malformed_and_password_protected_pdf_are_rejected(self):
        for content in (b"not a PDF", b"%PDF-1.7\ntruncated", pdf_bytes(password="secret")):
            with self.subTest(content=content[:20]), self.assertRaises(ImportValidationError):
                self.app.import_pdf("bad.pdf", content, self.fields)
        self.assertEqual(self.counts(), (0, 0, 0, 0))
        self.assertEqual(list(self.settings.originals_dir.iterdir()), [])

    def test_per_page_parser_error_is_reported_without_hiding_good_pages(self):
        class FakePage:
            def extract_text(self):
                raise PdfReadError("broken content stream")

        class GoodPage:
            def extract_text(self):
                return "A usable page"

        class Reader:
            is_encrypted = False
            pages = (GoodPage(), FakePage())

        with patch("regulations.extraction.pypdf.PdfReader", return_value=Reader()):
            result = extract_pdf(b"fixture")
        self.assertEqual(result.status, "partial")
        self.assertIn("Page 2", result.error_details)
        self.assertEqual(result.pages[0].text, "A usable page")
        self.assertEqual(result.pages[1].text, "")

    def test_real_damaged_content_stream_preserves_good_pages_and_original(self):
        for good_first in (True, False):
            with self.subTest(good_first=good_first):
                content = broken_content_pdf(good_first)
                record = self.app.import_pdf("damaged.pdf", content, self.fields).record
                self.assertEqual(record["extraction_status"], "partial" if good_first else "failed")
                self.assertEqual(record["missing_pages"], [2] if good_first else [1])
                self.assertIn("AssertionError", record["error_details"])
                self.assertEqual(self.app.original_path(record["file_id"]).read_bytes(), content)
                with closing(sqlite3.connect(self.settings.database_path)) as database:
                    pages = database.execute(
                        "SELECT text, extraction_error FROM file_pages WHERE file_id = ? ORDER BY page_number",
                        (record["file_id"],),
                    ).fetchall()
                if good_first:
                    self.assertIn("Good page", pages[0][0])
                self.assertTrue(pages[-1][1])

    def test_missing_original_and_user_paths_are_never_opened_as_sources(self):
        record = self.app.import_pdf("../../outside.pdf", pdf_bytes(), self.fields).record
        path = self.app.original_path(record["file_id"])
        self.assertEqual(path.parent, self.settings.originals_dir)
        for file_id in ("../../secret", str(uuid4()), "/etc/passwd"):
            with self.subTest(file_id=file_id), self.assertRaises(FileNotFoundError):
                self.app.original_path(file_id)
        path.unlink()
        card = self.app.get_import(record["file_id"])
        self.assertFalse(card["original_available"])
        self.assertNotIn('href="/files/', document_card(card))

    def test_all_three_real_text_pdfs_import_with_minimal_metadata(self):
        root = Path(__file__).resolve().parents[1] / "examples"
        samples = sorted((root / "baunvo-1990").glob("*.pdf")) + list((root / "betrsichv").glob("*.pdf"))
        self.assertEqual(len(samples), 3)
        for sample in samples:
            fields = self.fields | {"title": sample.stem}
            if sample.parent.name == "baunvo-1990":
                fields["source_name"] = "Provided example collection"
            record = self.app.import_pdf(sample.name, sample.read_bytes(), fields).record
            self.assertIn(record["extraction_status"], ("succeeded", "partial"))
            self.assertEqual(self.app.original_path(record["file_id"]).read_bytes(), sample.read_bytes())
            self.assertTrue(record["page_count"] > 0)
        self.assertEqual(len(self.app.list_imports()), 3)


class HttpImportTests(ImportFixture, unittest.TestCase):
    def request(self, base_url, method, path, body=None, headers=None):
        address = urlsplit(base_url)
        connection = http.client.HTTPConnection(address.hostname, address.port, timeout=5)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def form_upload(self, base_url, content, fields=None, token=True):
        status, _, form = self.request(base_url, "GET", "/admin/import")
        self.assertEqual(status, 200)
        csrf = re.search(rb'name="csrf_token" value="([^"]+)"', form).group(1)
        pairs = [(name, None, value.encode()) for name, value in (fields or self.fields).items()]
        if token:
            pairs.append(("csrf_token", None, csrf))
        pairs.append(("pdf", "source.pdf", content))
        content_type, body = multipart(pairs)
        return self.request(base_url, "POST", "/admin/import", body, {"Content-Type": content_type, "Origin": base_url})

    def test_http_form_to_card_to_exact_original_repeat_and_conflict(self):
        content = pdf_bytes()
        with http_client(self.app) as base_url:
            status, headers, _ = self.form_upload(base_url, content)
            self.assertEqual(status, 303)
            card_url = headers["Location"]
            status, _, body = self.request(base_url, "GET", card_url)
            self.assertEqual(status, 200)
            self.assertIn(b"succeeded", body)
            original_url = re.search(rb'href="(/files/[^"]+)"', body).group(1).decode()
            status, headers, original = self.request(base_url, "GET", original_url)
            self.assertEqual((status, headers["Content-Type"], original), (200, "application/pdf", content))
            self.assertEqual(self.form_upload(base_url, content)[0], 200)
            status, _, body = self.form_upload(base_url, content, self.fields | {"title": "Changed"})
            self.assertEqual(status, 409)
            self.assertIn(b"different metadata", body)
            self.assertEqual(self.counts(), (1, 1, 1, 1))

    def test_http_failures_are_visible_and_preserve_entered_fields(self):
        with http_client(self.app) as base_url:
            status, _, body = self.form_upload(base_url, pdf_bytes(), self.fields | {"document_type": ""})
            self.assertEqual(status, 400)
            self.assertIn(b'value="A document"', body)
            self.assertEqual(self.form_upload(base_url, b"not PDF")[0], 400)
            status, _, body = self.form_upload(base_url, pdf_bytes((None,)))
            self.assertEqual(status, 422)
            self.assertIn(b"No extractable text", body)
            self.assertIn(b'href="/files/', body)
            self.assertEqual(self.form_upload(base_url, pdf_bytes(("Text", None)))[0], 303)

    def test_http_size_csrf_origin_and_path_checks(self):
        with http_client(self.app) as base_url:
            self.assertEqual(self.form_upload(base_url, pdf_bytes(), token=False)[0], 403)
            self.assertEqual(self.request(base_url, "POST", "/admin/import", b"", {"Origin": "https://elsewhere.invalid"})[0], 403)
            self.assertEqual(self.request(base_url, "POST", "/admin/import", b"", {"Content-Length": str(MAX_UPLOAD_BYTES + 1)})[0], 413)
            self.assertEqual(self.request(base_url, "POST", "/admin/import", b"", {"Content-Length": "9" * 100})[0], 413)
            self.assertEqual(self.request(base_url, "GET", "/", headers={"Host": "untrusted.invalid"})[0], 400)
            self.assertEqual(self.request(base_url, "GET", "/files/../../secret")[0], 404)
            self.assertEqual(self.counts(), (0, 0, 0, 0))

    def test_http_user_text_is_escaped_on_form_and_card(self):
        with http_client(self.app) as base_url:
            fields = self.fields | {"title": '<script>alert("x")</script>'}
            status, headers, _ = self.form_upload(base_url, pdf_bytes(), fields)
            self.assertEqual(status, 303)
            _, _, body = self.request(base_url, "GET", headers["Location"])
            self.assertNotIn(b"<script>", body)
            self.assertIn(b"&lt;script&gt;", body)

    def test_http_damaged_content_stream_returns_partial_or_failed_card(self):
        with http_client(self.app) as base_url:
            for good_first in (True, False):
                with self.subTest(good_first=good_first):
                    content = broken_content_pdf(good_first)
                    status, headers, body = self.form_upload(base_url, content)
                    self.assertEqual(status, 303 if good_first else 422)
                    if good_first:
                        status, _, body = self.request(base_url, "GET", headers["Location"])
                        self.assertEqual(status, 200)
                    self.assertIn(b"partial" if good_first else b"failed", body)
                    self.assertIn(b"AssertionError", body)
                    original_url = re.search(rb'href="(/files/[^"]+)"', body).group(1).decode()
                    self.assertEqual(self.request(base_url, "GET", original_url)[2], content)
