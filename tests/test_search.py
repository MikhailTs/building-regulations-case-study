"""Search/page/coverage contracts shared by HTML and real MCP transports."""

import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import urlopen
from uuid import uuid4

from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client

from regulations.config import Settings
from regulations.mcp import create_server as create_mcp_server
from regulations.runtime import create_application
from regulations.search import InvalidQuery, OriginalUnavailable, PassageNotFound
from test_imports import ImportFixture, pdf_bytes
from test_runtime import http_client


class SearchTests(ImportFixture, unittest.TestCase):
    def add(self, texts, title="Test document"):
        return self.app.import_pdf(title + ".pdf", pdf_bytes(texts), self.fields | {"title": title}).record

    def test_unicode_case_whitespace_and_original_snippet(self):
        record = self.add(("Placeholder",))
        text = "Vorher\nDie zulässige\u00a0\tGeschoßfläche\nbleibt unverändert."
        with closing(sqlite3.connect(self.settings.database_path)) as database, database:
            database.execute("UPDATE file_pages SET text = ? WHERE file_id = ?", (text, record["file_id"]))
        for query in ("DIE ZULÄSSIGE GESCHOSSFLÄCHE", "die\t zulässige\nGeschoßfläche", "fläche", "ssfläche"):
            with self.subTest(query=query):
                result = self.app.search(query)["results"]
                self.assertEqual(len(result), 1)
                self.assertEqual(result[0]["snippet"], text)
                self.assertIn("Geschoßfläche", result[0]["snippet"])
        self.assertEqual(self.app.search("unveränderte") ["results"], [])

    def test_literal_punctuation_one_hit_per_page_and_no_cross_page_match(self):
        self.add(("One 5%_target .* literal needle needle", "next page needle"))
        for query in ("%_", ".*", "needle"):
            self.assertEqual(len(self.app.search(query)["results"]), 2 if query == "needle" else 1)
        self.assertEqual(self.app.search("needle next")["results"], [])
        self.assertEqual(self.app.search("5%target")["results"], [])

    def test_ids_order_page_text_unknowns_and_duplicate_import_survive_restart(self):
        first = self.add(("needle first", "needle second"), "Z document")
        self.add(("needle another",), "A document")
        results = self.app.search("needle")["results"]
        self.assertEqual([r["title"] for r in results], ["A document", "Z document", "Z document"])
        self.assertEqual([r["page_number"] for r in results], [1, 1, 2])
        self.assertIsNone(results[0]["edition_label"])
        self.assertIsNone(results[0]["jurisdiction"])
        self.assertIsNone(results[0]["page_label"])
        original = self.app.original_path(first["file_id"]).read_bytes()
        self.app.import_pdf("renamed.pdf", original, self.fields | {"title": "Z document"})
        restarted = create_application(self.settings)
        self.assertEqual(restarted.search("NEEDLE")["results"], results)
        source = restarted.get_passage(results[-1]["passage_id"])
        self.assertEqual(source["page_number"], 2)
        self.assertIn("needle second", source["text"])
        self.assertEqual(source["original_url"], results[-1]["original_url"])
        self.assertTrue(source["original_url"].endswith("#page=2"))
        with closing(sqlite3.connect(self.settings.database_path)) as database, database:
            database.execute("UPDATE file_pages SET page_label = '141' WHERE file_id = ? AND page_number = 2", (first["file_id"],))
        self.assertEqual(restarted.get_passage(source["passage_id"])["page_label"], "141")
        self.assertEqual(restarted.get_passage(source["passage_id"])["page_number"], 2)

    def test_coverage_with_and_without_matches_and_missing_original(self):
        self.add(("available needle",), "Healthy")
        self.add(("partial needle", None), "Partial")
        self.add((None,), "Failed")
        missing = self.add(("unverifiable needle",), "Missing original")
        self.app.original_path(missing["file_id"]).unlink()
        response = self.app.search("needle")
        self.assertEqual({r["title"] for r in response["results"]}, {"Healthy", "Partial"})
        issues = {issue["title"]: issue for issue in response["issues"]}
        self.assertEqual(set(issues), {"Partial", "Failed", "Missing original"})
        self.assertEqual(issues["Partial"]["missing_pages"], [2])
        self.assertIn("extraction_failed", issues["Failed"]["reasons"])
        self.assertIn("original_unavailable", issues["Missing original"]["reasons"])
        self.assertNotIn(missing["file_id"], str(response["results"]))
        self.assertEqual(self.app.search("absent phrase")["issues"], response["issues"])
        self.assertEqual(self.app.search("absent phrase")["results"], [])
        with self.assertRaises(OriginalUnavailable):
            self.app.get_passage(missing["file_id"] + ":1")

    def test_only_committed_completed_extractions_are_searchable(self):
        record = self.add(("old committed needle",))
        with closing(sqlite3.connect(self.settings.database_path)) as database:
            database.execute("BEGIN IMMEDIATE")
            database.execute("UPDATE file_pages SET text = 'uncommitted secret'")
            self.assertEqual(len(self.app.search("committed needle")["results"]), 1)
            self.assertEqual(self.app.search("uncommitted secret")["results"], [])
            database.rollback()
        with closing(sqlite3.connect(self.settings.database_path)) as database, database:
            database.execute("UPDATE extraction_runs SET extraction_status = 'running'")
        result = self.app.search("needle")
        self.assertEqual(result["results"], [])
        self.assertIn("extraction_not_complete", result["issues"][0]["reasons"])
        with self.assertRaises(PassageNotFound):
            self.app.get_passage(record["file_id"] + ":1")

    def test_invalid_queries_ids_and_unreadable_original_have_explicit_errors(self):
        for query in ("", " \n\t\u00a0", None):
            with self.subTest(query=query), self.assertRaises(InvalidQuery):
                self.app.search(query)
        for identifier in ("bad", str(uuid4()) + ":1", str(uuid4()) + ":0", str(uuid4()) + ":" + "9" * 100):
            with self.subTest(identifier=identifier), self.assertRaises(PassageNotFound):
                self.app.get_passage(identifier)
        record = self.add(("needle",))
        with patch("pathlib.Path.open", side_effect=PermissionError("unreadable original")):
            result = self.app.search("needle")
            self.assertEqual(result["results"], [])
            self.assertIn("original_unavailable", result["issues"][0]["reasons"])
            with self.assertRaises(OriginalUnavailable):
                self.app.get_passage(record["file_id"] + ":1")

    def test_real_baunvo_control_phrases_and_same_page_retrieval(self):
        root = Path(__file__).resolve().parents[1] / "examples/baunvo-1990"
        for sample in root.glob("*.pdf"):
            self.app.import_pdf(sample.name, sample.read_bytes(), self.fields | {"title": sample.stem})
        for query, expected_page in (("26. JANUAR\t1990 geltenden Fassung", 10), ("die zulässige Geschoßfläche", 10), ("Die Absätze 2 und 3 werden aufgehoben.", 2)):
            with self.subTest(query=query):
                result = self.app.search(query)["results"]
                self.assertTrue(result)
                self.assertIn(expected_page, [item["page_number"] for item in result])
                control = next(item for item in result if item["page_number"] == expected_page)
                source = self.app.get_passage(control["passage_id"])
                normalized = " ".join(source["text"].casefold().split())
                self.assertIn(" ".join(query.casefold().split()), normalized)
                self.assertTrue(source["original_url"].endswith(f"#page={expected_page}"))


class ResultHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.passage_ids, self.issue_ids, self.original_urls, self.snippets = [], [], [], []
        self.in_snippet = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "article" and "data-passage-id" in attrs:
            self.passage_ids.append(attrs["data-passage-id"])
        if "data-issue-file" in attrs:
            self.issue_ids.append(attrs["data-issue-file"])
        if tag == "a" and "/files/" in attrs.get("href", ""):
            self.original_urls.append(attrs["href"])
        if tag == "blockquote":
            self.in_snippet = True
            self.snippets.append("")

    def handle_data(self, data):
        if self.in_snippet:
            self.snippets[-1] += data

    def handle_endtag(self, tag):
        if tag == "blockquote":
            self.in_snippet = False


class SearchAdapterTests(ImportFixture, unittest.IsolatedAsyncioTestCase):
    async def test_real_html_and_mcp_results_snippets_links_and_coverage_match(self):
        record = self.app.import_pdf("source.pdf", pdf_bytes(("Exact <needle> source text", None)), self.fields).record
        query = "<NEEDLE>"
        with http_client(self.app) as base_url:
            origin, port = base_url.rsplit(":", 1)
            self.app.settings = replace(self.settings, http_base_url=f"{origin}:0{port}")
            expected = self.app.search(query)
            with urlopen(base_url + "/search?" + urlencode({"q": query}), timeout=5) as response:
                html = response.read().decode()
            parsed = ResultHTML()
            parsed.feed(html)
            self.assertEqual(parsed.passage_ids, [r["passage_id"] for r in expected["results"]])
            self.assertEqual(parsed.snippets, [r["snippet"] for r in expected["results"]])
            self.assertEqual(parsed.original_urls, [r["original_url"] for r in expected["results"]])
            self.assertEqual(parsed.issue_ids, [r["file_id"] for r in expected["issues"]])
            self.assertIn("&lt;needle&gt;", html)
            self.assertIn("Edition: Unknown", html)
            with urlopen(base_url + "/search?q=absent", timeout=5) as response:
                page = response.read().decode()
                self.assertIn("No matches among available pages", page)
                self.assertIn("Collection coverage is limited", page)
            async with Client(create_mcp_server(self.app), read_timeout_seconds=15) as client:
                result = await client.call_tool("search", {"query": query})
                self.assertEqual(result.structured_content, expected)
                source = (await client.call_tool("get_passage", {"passage_id": expected["results"][0]["passage_id"]})).structured_content
                self.assertEqual(source, self.app.get_passage(source["passage_id"]))
            with urlopen(base_url + "/passages/" + quote(source["passage_id"], safe=""), timeout=5) as response:
                self.assertIn("Exact &lt;needle&gt; source text", response.read().decode())
            with urlopen(source["original_url"], timeout=5) as response:
                self.assertEqual(response.read(), self.app.original_path(record["file_id"]).read_bytes())
            for path, code in (("/search?q=%20", 400), ("/passages/not-an-id", 404)):
                with self.assertRaises(HTTPError) as error:
                    urlopen(base_url + path, timeout=5)
                error.exception.close()
                self.assertEqual(error.exception.code, code)
            self.app.original_path(record["file_id"]).unlink()
            with self.assertRaises(HTTPError) as error:
                urlopen(base_url + "/passages/" + quote(source["passage_id"], safe=""), timeout=5)
            error.exception.close()
            self.assertEqual(error.exception.code, 410)

    async def test_real_stdio_search_then_page_on_nondefault_http_port(self):
        record = self.app.import_pdf("source.pdf", pdf_bytes(("Needle from real stdio",)), self.fields).record
        with http_client(self.app) as base_url, tempfile.TemporaryFile(mode="w+", encoding="utf-8") as diagnostics:
            origin, port = base_url.rsplit(":", 1)
            parameters = StdioServerParameters(
                command=shutil.which("uv"),
                args=["--directory", str(Path(__file__).resolve().parents[1]), "run", "--no-sync", "regulations-mcp"],
                env={"REGULATIONS_DATA_DIR": str(self.settings.data_dir),
                     "REGULATIONS_HTTP_BASE_URL": f"{origin}:0{port}"},
            )
            async with Client(stdio_client(parameters, errlog=diagnostics), read_timeout_seconds=15) as client:
                result = await client.call_tool("search", {"query": "NEEDLE"})
                self.assertFalse(result.is_error)
                hits = result.structured_content["results"]
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0]["file_id"], record["file_id"])
                source = await client.call_tool("get_passage", {"passage_id": hits[0]["passage_id"]})
                self.assertFalse(source.is_error)
                self.assertIn("Needle from real stdio", source.structured_content["text"])
                url = source.structured_content["original_url"]
                self.assertEqual(url, base_url + "/files/" + record["file_id"] + "#page=1")
                with urlopen(url, timeout=5) as response:
                    self.assertEqual(response.read(), self.app.original_path(record["file_id"]).read_bytes())
            diagnostics.seek(0)
            self.assertIn("Starting MCP service on stdio", diagnostics.read())

    async def test_http_base_url_configuration(self):
        with patch.dict(os.environ, {"REGULATIONS_HTTP_BASE_URL": "http://localhost:8123/"}):
            self.assertEqual(Settings.from_env().http_base_url, "http://localhost:8123")
        self.assertEqual(Settings(self.settings.data_dir, "http://localhost:08123/").http_base_url, "http://localhost:8123")
        for invalid in (
            "https://external.invalid", "http://127.0.0.1:8000/path",
            "http://user@localhost:8000", "http://localhost:0",
            "http://127.0.0.1:8001?", "http://127.0.0.1:8001/?",
            "http://127.0.0.1:8001#", "http://127.0.0.1:8001/#",
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                Settings(self.settings.data_dir, invalid)
