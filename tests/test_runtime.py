"""Smoke checks for spec://mvp/SEARCH#runtime, not full MVP acceptance."""

import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import closing, contextmanager
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import urlopen

from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client

from regulations.application import Application
from regulations.config import Settings
from regulations.http import create_server as create_http_server
from regulations.mcp import create_server as create_mcp_server
from regulations.runtime import create_application


@contextmanager
def http_client(application):
    with create_http_server(application, port=0) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            worker.join(timeout=5)


class RecordingApplication(Application):
    """A test double at the shared application boundary, not fake production data."""

    def __init__(self):
        self.calls = []

    def search(self, query):
        self.calls.append(("search", query))
        return {"query": query, "results": [self.source() | {"snippet": "<search result>"}], "issues": []}

    def get_passage(self, passage_id):
        self.calls.append(("get_passage", passage_id))
        return self.source() | {"text": "<passage result>"}

    def source(self):
        return {"passage_id": "file-1:2", "file_id": "file-1", "document_id": "document-1",
                "title": "Test source", "edition_label": None, "jurisdiction": None,
                "page_number": 2, "page_label": None,
                "original_url": "http://127.0.0.1:8000/files/file-1#page=2", "amendments": [],
                "effective_dates": {"scopes": []}}


class RuntimeTests(unittest.TestCase):
    def test_configuration_and_import_do_not_create_storage(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "not-created"
            with patch.dict(os.environ, {"REGULATIONS_DATA_DIR": str(target)}):
                self.assertEqual(Settings.from_env().data_dir, target)
            result = subprocess.run(
                [sys.executable, "-c", "import regulations.http, regulations.mcp"],
                env=os.environ | {"REGULATIONS_DATA_DIR": str(target)},
                capture_output=True,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr.decode())
            self.assertEqual(result.stdout, b"")
            self.assertFalse(target.exists())

    def test_storage_initialization_is_repeatable_and_preserves_data(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(Path(directory) / "store")
            create_application(settings)
            self.assertTrue(settings.originals_dir.is_dir())
            with closing(sqlite3.connect(settings.database_path)) as database:
                self.assertEqual(database.execute("PRAGMA integrity_check").fetchone(), ("ok",))
                tables = {row[0] for row in database.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
                self.assertEqual(tables, {
                    "documents", "document_files", "file_pages", "extraction_runs", "document_relations",
                    "effective_date_confirmations", "effective_date_sources", "replacement_selections",
                })
                database.execute("CREATE TABLE sentinel (value TEXT)")
                database.execute("INSERT INTO sentinel VALUES ('preserved')")
                database.execute("PRAGMA user_version = 7")
                database.commit()
            original = settings.originals_dir / "sentinel.pdf"
            original.write_bytes(b"unchanged")
            create_application(settings)
            with closing(sqlite3.connect(settings.database_path)) as database:
                self.assertEqual(database.execute("SELECT value FROM sentinel").fetchone(), ("preserved",))
                self.assertEqual(database.execute("PRAGMA user_version").fetchone(), (7,))
            self.assertEqual(original.read_bytes(), b"unchanged")

    def test_http_renders_html_and_handles_search_and_unknown_passages(self):
        with tempfile.TemporaryDirectory() as directory:
            application = create_application(Settings(Path(directory)))
            with http_client(application) as base_url:
                with urlopen(base_url, timeout=5) as response:
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.headers.get_content_type(), "text/html")
                    self.assertIn(b"Search the imported collection", response.read())
                with urlopen(base_url + "/search?q=word", timeout=5) as response:
                    self.assertIn(b"No matches among available pages", response.read())
                with self.assertRaises(HTTPError) as error:
                    urlopen(base_url + "/passages/page-1", timeout=5)
                error.exception.close()
                self.assertEqual(error.exception.code, 404)
                with self.assertRaises(HTTPError) as error:
                    urlopen(base_url + "/missing", timeout=5)
                error.exception.close()
                self.assertEqual(error.exception.code, 404)


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_both_adapters_forward_to_the_same_application(self):
        application = RecordingApplication()
        query = "zulässige  Geschoßfläche"
        passage_id = "file-1:2"
        with http_client(application) as base_url:
            for target in ("/search?q=" + quote(query), "/passages/" + quote(passage_id)):
                with urlopen(base_url + target, timeout=5) as response:
                    page = response.read()
                    self.assertEqual(response.status, 200)
                    self.assertIn(b"&lt;", page)
                    self.assertNotIn(b"<search result>", page)
            async with Client(create_mcp_server(application), read_timeout_seconds=15) as client:
                tools = (await client.list_tools()).tools
                self.assertEqual({tool.name for tool in tools}, {"search", "get_passage"})
                for tool in tools:
                    self.assertTrue(tool.annotations.read_only_hint)
                    self.assertFalse(tool.annotations.open_world_hint)
                search = await client.call_tool("search", {"query": query})
                passage = await client.call_tool("get_passage", {"passage_id": passage_id})
                self.assertFalse(search.is_error)
                self.assertFalse(passage.is_error)
                self.assertEqual(search.structured_content["results"][0]["snippet"], "<search result>")
                self.assertEqual(passage.structured_content["text"], "<passage result>")
        self.assertEqual(application.calls, [
            ("search", query), ("get_passage", passage_id),
            ("search", query), ("get_passage", passage_id),
        ])

    async def test_real_mcp_stdio_search_errors_and_keeps_diagnostics_on_stderr(self):
        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(Path(directory) / "store")
            uv = shutil.which("uv")
            self.assertIsNotNone(uv, "Run the tests with uv available on PATH.")
            parameters = StdioServerParameters(
                command=uv,
                args=["--directory", str(Path(__file__).resolve().parents[1]),
                      "run", "--no-sync", "regulations-mcp"],
                env={"REGULATIONS_DATA_DIR": str(settings.data_dir)},
                cwd=directory,
            )
            with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as diagnostics:
                async with Client(stdio_client(parameters, errlog=diagnostics), read_timeout_seconds=15) as client:
                    self.assertEqual({tool.name for tool in (await client.list_tools()).tools}, {"search", "get_passage"})
                    valid = await client.call_tool("search", {"query": "word"})
                    self.assertFalse(valid.is_error)
                    self.assertEqual(valid.structured_content["results"], [])
                    for name, arguments, message in (
                        ("search", {"query": " "}, "Enter a word"),
                        ("get_passage", {"passage_id": "page-1"}, "Unknown passage"),
                    ):
                        response = await client.call_tool(name, arguments)
                        self.assertTrue(response.is_error)
                        self.assertIn(message, response.content[0].text)
                diagnostics.seek(0)
                self.assertIn("Starting MCP service on stdio", diagnostics.read())
            self.assertTrue(settings.database_path.is_file())
            self.assertTrue(settings.originals_dir.is_dir())
            result = subprocess.run(
                [sys.executable, "-m", "regulations.mcp"],
                input=b"",
                env=os.environ | {"REGULATIONS_DATA_DIR": str(settings.data_dir)},
                capture_output=True,
                timeout=30,
                cwd=directory,
            )
            self.assertEqual(result.returncode, 0, result.stderr.decode())
            self.assertEqual(result.stdout, b"")
            self.assertIn(b"Starting MCP service on stdio", result.stderr)


if __name__ == "__main__":
    unittest.main()
