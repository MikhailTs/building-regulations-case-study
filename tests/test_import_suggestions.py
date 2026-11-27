"""Local preview and confirmation contract for spec://mvp/IMPORT-SUGGESTIONS."""

import http.client
import json
import re
import unittest
from urllib.parse import urlsplit
from unittest.mock import patch

from regulations.extraction import extract_pdf
from regulations.metadata import ImportValidationError
from regulations.suggestions import preview_pdf
from test_imports import ImportFixture, pdf_bytes
from test_runtime import http_client
from test_uploads import multipart


COVER_A = "Musterordnung für Bauvorhaben\nSprache: Deutsch\nAusgabe 2025/1"
COVER_B = "Building Regulations\nSprachen: Deutsch / Englisch\nVersion 1.2\n\nVersion 1.3"


class EvidenceTests(unittest.TestCase):
    def test_cover_evidence_and_partial_page_numbers(self):
        content = pdf_bytes((None, COVER_A))
        result = preview_pdf(content)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["missing_pages"], [1])
        page = extract_pdf(content).pages[1]
        for field, value in {"title": "Musterordnung für Bauvorhaben", "languages": "de", "edition_label": "2025/1"}.items():
            option, = result["fields"][field]["options"]
            self.assertEqual(option["value"], value)
            self.assertEqual(option["evidence"][0]["page"], 2)
            self.assertIn(option["evidence"][0]["quote"], page.text)

    def test_bilingual_conflict_and_same_version_repeated(self):
        result = preview_pdf(pdf_bytes((COVER_B, "Version 1.2")))
        language, = result["fields"]["languages"]["options"]
        self.assertEqual(language["value"], "de, en")
        self.assertEqual([item["tag"] for item in language["evidence"]], ["de", "en"])
        edition = result["fields"]["edition_label"]
        self.assertEqual(edition["status"], "conflict")
        self.assertEqual([item["value"] for item in edition["options"]], ["1.2", "1.3"])

    def test_wrapped_title_and_incompatible_language_declarations(self):
        content = pdf_bytes(("Musterordnung für\nBauvorhaben\nSprache: Deutsch", "Language: English"))
        result = preview_pdf(content)
        title, = result["fields"]["title"]["options"]
        self.assertEqual(title["value"], "Musterordnung für Bauvorhaben")
        self.assertIn(title["evidence"][0]["quote"], extract_pdf(content).pages[0].text)
        languages = result["fields"]["languages"]
        self.assertEqual(languages["status"], "conflict")
        self.assertEqual([item["value"] for item in languages["options"]], ["de", "en"])

    def test_bibliography_metadata_is_ignored(self):
        reference = "Article 3 of the cited legislation\nBuilding Regulations\nLanguage: English\nVersion 1.2"
        for heading in ("References", "7 References", "7.1 References", "IV. Bibliography"):
            with self.subTest(heading=heading):
                bibliography = heading + "\n" + reference
                result = preview_pdf(pdf_bytes((bibliography, reference)))
                self.assertTrue(all(item["status"] == "unavailable" for item in result["fields"].values()))
                result = preview_pdf(pdf_bytes((COVER_A + "\n\n" + bibliography,)))
                for name, value in {"title": "Musterordnung für Bauvorhaben", "languages": "de", "edition_label": "2025/1"}.items():
                    self.assertEqual([option["value"] for option in result["fields"][name]["options"]], [value])
        result = preview_pdf(pdf_bytes(("7 References\n" + reference + "\n\nChapter 2\nVersion 2.0",)))
        self.assertEqual([o["value"] for o in result["fields"]["edition_label"]["options"]], ["2.0"])
        citation = "References\n[1] International Building Code\nChapter 2\nEdition 2021"
        self.assertEqual(preview_pdf(pdf_bytes((citation,)))["fields"]["edition_label"]["status"], "unavailable")

    def test_normative_references_are_not_evidence_even_across_pages(self):
        citation = "Title: Building Regulations\nLanguage: English\nEdition 2021"
        for heading in ("Normative references", "Referenced documents", "2 Normative Verweisungen"):
            with self.subTest(heading=heading):
                excerpt = f"417\nAbschnitt 3\n{heading}\n{citation}"
                result = preview_pdf(pdf_bytes((excerpt,)))
                self.assertTrue(all(item["status"] == "unavailable" for item in result["fields"].values()))
                result = preview_pdf(pdf_bytes((COVER_A + "\n" + heading, citation)))
                expected = {"title": "Musterordnung für Bauvorhaben", "languages": "de", "edition_label": "2025/1"}
                for name, value in expected.items():
                    self.assertEqual([option["value"] for option in result["fields"][name]["options"]], [value])

    def test_numbered_standard_resumes_main_text_after_normative_references(self):
        prefix = "Building Regulations\n2 Normative references\n[1] International Building Code\nEdition 2021"
        prose = "The applicant must submit the documents to the local authority and retain a copy of the plans for use in the review."
        for pages in ((prefix + "\n\n3 Terms and definitions\n" + prose,),
                      (prefix, "3 Terms and definitions\n" + prose)):
            with self.subTest(pages=len(pages)):
                result = preview_pdf(pdf_bytes(pages))
                self.assertEqual(result["fields"]["languages"]["options"][0]["value"], "en")
                self.assertEqual(result["fields"]["edition_label"]["status"], "unavailable")

    def test_explicit_language_and_textual_translation_both_get_evidence(self):
        english = "The applicant must submit the documents to the local authority and retain a copy of the plans for use in the review."
        content = pdf_bytes(("Titel: Baunutzungsverordnung\nSprache: Deutsch", english))
        result = preview_pdf(content)
        self.assertEqual(result["fields"]["title"]["options"][0]["value"], "Baunutzungsverordnung")
        language, = result["fields"]["languages"]["options"]
        self.assertEqual(language["value"], "de, en")
        self.assertEqual([(item["tag"], item["page"]) for item in language["evidence"]], [("de", 1), ("en", 2)])

    def test_excerpt_does_not_use_publication_date_or_reference(self):
        for reference in ("Siehe frühere Ausgabe\nAusgabe 2019/2",
                          "See also:\nInternational Building Code\nEdition 2021",
                          "[1] International Building Code\nInternational Code Council\nEdition 2021"):
            with self.subTest(reference=reference):
                result = preview_pdf(pdf_bytes(("417\nAbschnitt 3\nVeröffentlicht am 5. Mai 2025\n" + reference,)))
                self.assertEqual(result["fields"]["title"]["status"], "unavailable")
                self.assertEqual(result["fields"]["edition_label"]["status"], "unavailable")
        result = preview_pdf(pdf_bytes(("417\nSee also:\nInternational Building Code", "Edition 2021")))
        self.assertEqual(result["fields"]["edition_label"]["status"], "unavailable")

    def test_connected_prose_and_foreign_reference(self):
        prose = {
            "de": "Die Unterlagen sind der Gemeinde mit dem Antrag vorzulegen und werden\nim Verfahren von der zuständigen Stelle nach den Vorschriften geprüft.",
            "en": "The applicant must submit the documents to the local authority and retain a copy of the plans for use in the review.",
        }
        for tag, paragraph in prose.items():
            other = prose["en" if tag == "de" else "de"]
            with self.subTest(tag=tag):
                result = preview_pdf(pdf_bytes((paragraph + '\n\n[1] ' + other,)))
                self.assertEqual(result["fields"]["languages"]["options"][0]["value"], tag)

    def test_no_text_and_unreadable_pdf(self):
        result = preview_pdf(pdf_bytes((None,)))
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["missing_pages"], [1])
        self.assertTrue(all(field["status"] == "unavailable" for field in result["fields"].values()))
        for content in (b"bad PDF", pdf_bytes(password="protected")):
            with self.assertRaises(ImportValidationError):
                preview_pdf(content)


class PreviewHttpTests(ImportFixture, unittest.TestCase):
    def request(self, base, method, path, parts=None, headers=None):
        address = urlsplit(base)
        body = None
        supplied = {}
        if parts is not None:
            mime, body = multipart(parts)
            supplied["Content-Type"] = mime
        supplied.update(headers or {})
        client = http.client.HTTPConnection(address.hostname, address.port, timeout=10)
        try:
            client.request(method, path, body, supplied)
            response = client.getresponse()
            return response.status, response.getheader("Location"), response.read()
        finally:
            client.close()

    def token(self, base):
        _, _, html = self.request(base, "GET", "/admin/import")
        return re.search(rb'name="csrf_token" value="([^"]+)"', html)[1]

    def test_preview_does_not_store_and_only_final_values_are_saved(self):
        with http_client(self.app) as base:
            parts = [("pdf", "wrong-1999-12-31.pdf", pdf_bytes((COVER_A,))),
                     ("csrf_token", None, self.token(base))]
            status, _, data = self.request(base, "POST", "/admin/import/preview", parts)
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(data)["fields"]["title"]["options"][0]["value"], "Musterordnung für Bauvorhaben")
            self.assertEqual(self.app.list_imports(), [])
            self.assertEqual(self.app.search("Bauvorhaben")["results"], [])
            self.assertEqual(list(self.settings.originals_dir.iterdir()), [])
            final = parts + [("document_type", None, b"ordinance"), ("languages", None, b"de, en")]
            self.assertEqual(self.request(base, "POST", "/admin/import", final)[0], 400)
            self.assertEqual(self.app.list_imports(), [])
            self.assertEqual(self.request(base, "POST", "/admin/import", final + [("title", None, COVER_A.splitlines()[0].encode())])[0], 303)
            record = self.app.get_import(self.app.list_imports()[0]["file_id"])
            self.assertEqual(record["languages"], ["de", "en"])
            self.assertIsNone(record["edition_label"])
            self.assertEqual(self.request(base, "POST", "/admin/import", final + [("title", None, record["title"].encode())])[0], 200)
            self.assertEqual(self.request(base, "POST", "/admin/import", final + [("title", None, b"Other")])[0], 409)
            self.assertEqual(len(self.app.list_imports()), 1)

    def test_preview_uses_upload_guards_and_returns_an_error_without_writing(self):
        with http_client(self.app) as base:
            path = "/admin/import/preview"
            token = ("csrf_token", None, self.token(base))
            parts = [("pdf", "same.pdf", pdf_bytes((COVER_A,))), token]
            for headers, code in (({"Origin": "http://other.invalid"}, 403),
                                  ({"Host": "other.invalid"}, 400),
                                  ({"Content-Length": str(64 * 1024 * 1024 + 1)}, 413)):
                self.assertEqual(self.request(base, "POST", path, parts, headers)[0], code)
            self.assertEqual(self.request(base, "POST", path, parts[:1])[0], 403)
            self.assertEqual(self.request(base, "POST", path, [("pdf", "bad.pdf", b"bad"), token])[0], 400)
            with patch("regulations.http.preview_pdf", side_effect=RuntimeError("mock failure")):
                status, _, data = self.request(base, "POST", path, parts)
            self.assertEqual(status, 500)
            self.assertIn("manually", json.loads(data)["message"])
            self.assertEqual(self.app.list_imports(), [])
