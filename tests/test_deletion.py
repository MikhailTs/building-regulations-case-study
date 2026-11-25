"""Acceptance/fault checks for spec://mvp/SEARCH#delete-document."""

import http.client
import re
import sqlite3
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote, urlencode, urlsplit

from mcp import Client

from regulations import deletion
from regulations import imports as import_service
from regulations.mcp import create_server as create_mcp_server
from regulations.runtime import create_application
from regulations.search import PassageNotFound
from regulations.storage import connect
from test_imports import ImportFixture, pdf_bytes
from test_runtime import http_client


class DeletionTests(ImportFixture, unittest.TestCase):
    def add(self, text="control phrase", title="First", texts=None):
        return self.app.import_pdf("same.pdf", pdf_bytes(texts or (text,)), self.fields | {"title": title}).record

    def assert_gone(self, record):
        file_id = record["file_id"]
        with self.assertRaises(FileNotFoundError):
            self.app.get_import(file_id)
        with self.assertRaises(FileNotFoundError):
            self.app.open_original(file_id)
        with self.assertRaises(PassageNotFound):
            self.app.get_passage(file_id + ":1")
        for query in ("control", "nonexistent"):
            result = self.app.search(query)
            self.assertNotIn(file_id, [r["file_id"] for r in result["results"] + result["issues"]])
        with closing(connect(self.settings)) as db:
            for table in ("file_pages", "extraction_runs", "document_files"):
                self.assertEqual(db.execute(f"SELECT count(*) FROM {table} WHERE file_id = ?", (file_id,)).fetchone()[0], 0)
            self.assertIsNone(db.execute("SELECT 1 FROM documents WHERE document_id = ?", (record["document_id"],)).fetchone())

    def test_permanent_delete_preserves_other_same_name_source_and_reimport(self):
        first, second = self.add(), self.add("other control phrase", "Second")
        source = self.settings.data_dir / "user-source.pdf"
        content = self.app.original_path(first["file_id"]).read_bytes()
        source.write_bytes(content)
        second_bytes = self.app.original_path(second["file_id"]).read_bytes()
        self.app.delete_document(first["file_id"])
        self.assert_gone(first)
        self.assertFalse((self.settings.originals_dir / (first["file_id"] + ".pdf")).exists())
        self.assertFalse(self.app.deletion_pending(first["file_id"]))
        self.app = create_application(self.settings)
        self.assertEqual(self.app.original_path(second["file_id"]).read_bytes(), second_bytes)
        self.assertEqual(source.read_bytes(), content)
        with self.assertRaises(FileNotFoundError):
            self.app.delete_document(first["file_id"])
        new = self.app.import_pdf("same.pdf", content, self.fields | {"title": "First"}).record
        for key in ("file_id", "document_id", "document_family_id", "extraction_run_id"):
            self.assertNotEqual(first[key], new[key])
        self.assert_gone(first)

    def test_partial_failed_and_missing_original_are_removable(self):
        for texts in (("control phrase", None), (None,), ("missing control",)):
            with self.subTest(texts=texts):
                record = self.add(texts=texts)
                if texts == ("missing control",):
                    self.app.original_path(record["file_id"]).unlink()
                self.app.delete_document(record["file_id"])
                self.assert_gone(record)

    def test_commit_failure_and_failed_marker_recovery_keep_live_original(self):
        record = self.add()

        class FailingCommit(sqlite3.Connection):
            def commit(self):
                raise sqlite3.OperationalError("injected COMMIT failure")

        def failing_connect(settings):
            db = sqlite3.connect(settings.database_path, factory=FailingCommit)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            return db

        with patch.object(deletion, "connect", failing_connect), self.assertRaises(sqlite3.OperationalError):
            self.app.delete_document(record["file_id"])
        self.assertTrue(self.app.deletion_pending(record["file_id"]))
        with patch("pathlib.Path.unlink", side_effect=PermissionError("cannot clear marker")):
            create_application(self.settings)
            with self.app.open_original(record["file_id"]) as stream:
                self.assertEqual(stream.read(4), b"%PDF")
        self.assertEqual(self.app.search("control")["results"][0]["file_id"], record["file_id"])
        self.app = create_application(self.settings)
        self.assertFalse(self.app.deletion_pending(record["file_id"]))
        self.app.delete_document(record["file_id"])
        self.assert_gone(record)

    def test_postcommit_failure_retry_cleanup_and_new_same_bytes_card_survives(self):
        record = self.add()
        content = self.app.original_path(record["file_id"]).read_bytes()
        with patch.object(deletion, "_cleanup", side_effect=PermissionError("injected cleanup failure")), self.assertRaises(PermissionError):
            self.app.delete_document(record["file_id"])
        self.assert_gone(record)
        self.assertTrue(self.app.deletion_pending(record["file_id"]))
        new = self.app.import_pdf("same.pdf", content, self.fields).record
        self.app.delete_document(record["file_id"])
        with self.app.open_original(new["file_id"]) as stream:
            self.assertEqual(stream.read(), content)
        with self.assertRaises(FileNotFoundError):
            self.app.delete_document(record["file_id"])

    def test_failure_between_unlinks_and_startup_recovery(self):
        record = self.add()
        real_unlink = Path.unlink
        def fail_marker(path, *args, **kwargs):
            if path.name == record["file_id"]:
                raise PermissionError("marker unlink failed")
            return real_unlink(path, *args, **kwargs)
        with patch.object(Path, "unlink", fail_marker), self.assertRaises(PermissionError):
            self.app.delete_document(record["file_id"])
        self.assertFalse((self.settings.originals_dir / (record["file_id"] + ".pdf")).exists())
        self.assertTrue(self.app.deletion_pending(record["file_id"]))
        self.app = create_application(self.settings)
        self.assertFalse(self.app.deletion_pending(record["file_id"]))
        self.assert_gone(record)

    def test_process_stop_before_commit_keeps_original_and_recovers_marker(self):
        record = self.add()
        program = """
import os, sys
from pathlib import Path
from regulations.config import Settings
from regulations.storage import connect
from regulations.deletion import owned_paths
s=Settings(Path(sys.argv[1])); db=connect(s); db.execute('BEGIN IMMEDIATE')
original, marker=owned_paths(s, sys.argv[2]); marker.parent.mkdir(exist_ok=True)
marker.touch(); db.execute('DELETE FROM file_pages WHERE file_id=?',(sys.argv[2],))
os._exit(37)
"""
        result = subprocess.run([sys.executable, "-c", program, str(self.settings.data_dir), record["file_id"]], timeout=15, capture_output=True)
        self.assertEqual(result.returncode, 37, result.stderr)
        with self.app.open_original(record["file_id"]) as stream:
            self.assertTrue(stream.read().startswith(b"%PDF"))
        self.app = create_application(self.settings)
        self.assertFalse(self.app.deletion_pending(record["file_id"]))
        self.assertEqual(len(self.app.search("control")["results"]), 1)

    def test_concurrent_deletes_and_import_keep_new_identity_safe(self):
        record = self.add()
        content = self.app.original_path(record["file_id"]).read_bytes()
        with patch.object(deletion, "_cleanup", side_effect=PermissionError("pending")), self.assertRaises(PermissionError):
            self.app.delete_document(record["file_id"])
        def remove():
            try:
                self.app.delete_document(record["file_id"])
                return "deleted"
            except FileNotFoundError:
                return "absent"
        with ThreadPoolExecutor(max_workers=3) as pool:
            removals = [pool.submit(remove) for _ in range(2)]
            imported = pool.submit(self.app.import_pdf, "same.pdf", content, self.fields).result(timeout=10).record
            self.assertEqual(sorted(f.result(timeout=10) for f in removals), ["absent", "deleted"])
        with self.app.open_original(imported["file_id"]) as stream:
            self.assertEqual(stream.read(), content)

    def test_read_open_is_serialized_with_deletion_in_another_process(self):
        record = self.add()
        for mode in ("delete", "wal"):
            with self.subTest(mode=mode), closing(connect(self.settings)) as db:
                self.assertEqual(db.execute("PRAGMA journal_mode=" + mode).fetchone()[0], mode)
            program = """
import sys
from pathlib import Path
from regulations.config import Settings
from regulations.imports import open_original
with open_original(Settings(Path(sys.argv[1])),sys.argv[2]) as f: print(f.read(4).decode(),flush=True)
"""
            db = connect(self.settings)
            db.execute("BEGIN IMMEDIATE")
            worker = subprocess.Popen([sys.executable, "-c", program, str(self.settings.data_dir), record["file_id"]], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            try:
                with self.assertRaises(subprocess.TimeoutExpired):
                    worker.communicate(timeout=0.5)
                db.rollback()
                out, err = worker.communicate(timeout=15)
                self.assertEqual(worker.returncode, 0, err)
                self.assertEqual(out.strip(), "%PDF")
            finally:
                db.close()
                if worker.poll() is None:
                    worker.kill()
                    worker.communicate()

    def test_invalid_ids_and_unregistered_storage_never_delete_sources(self):
        record = self.add()
        original = self.app.original_path(record["file_id"])
        for bad in ("../source", record["file_id"].upper(), record["file_id"] + "/../file", "invalid"):
            with self.subTest(bad=bad), self.assertRaises(FileNotFoundError):
                self.app.delete_document(bad)
        with closing(connect(self.settings)) as db, db:
            db.execute("UPDATE document_files SET storage_key = '../user-source.pdf' WHERE file_id = ?", (record["file_id"],))
        with self.assertRaises(OSError):
            self.app.delete_document(record["file_id"])
        self.assertTrue(original.exists())


class DeletionAdapterTests(ImportFixture, unittest.IsolatedAsyncioTestCase):
    async def test_busy_database_returns_retryable_pdf_response_then_original(self):
        record = self.app.import_pdf("source.pdf", pdf_bytes(), self.fields).record
        content = self.app.original_path(record["file_id"]).read_bytes()
        def impatient_connect(settings):
            db = connect(settings)
            db.execute("PRAGMA busy_timeout = 10")
            return db
        with http_client(self.app) as base:
            address = urlsplit(base)
            def get():
                client = http.client.HTTPConnection(address.hostname, address.port, timeout=5)
                client.request("GET", "/files/" + record["file_id"])
                reply = client.getresponse()
                status, retry, body = reply.status, reply.getheader("Retry-After"), reply.read()
                client.close()
                return status, retry, body
            with closing(connect(self.settings)) as writer:
                writer.execute("BEGIN IMMEDIATE")
                with patch.object(import_service, "connect", impatient_connect):
                    status, retry, body = get()
                    self.assertEqual((status, retry), (503, "1"))
                    self.assertIn(b"Please retry", body)
                writer.rollback()
            status, retry, body = get()
            self.assertEqual((status, retry, body), (200, None, content))

    async def test_confirmation_cancel_security_delete_old_links_and_read_only_mcp(self):
        record = self.app.import_pdf("same.pdf", pdf_bytes(("control phrase", None)), self.fields | {"title": "<First>"}).record
        file_id = record["file_id"]
        with http_client(self.app) as base:
            address = urlsplit(base)
            def request(method, path, body=None, **headers):
                client = http.client.HTTPConnection(address.hostname, address.port, timeout=5)
                client.request(method, path, body=body, headers=headers)
                reply = client.getresponse()
                data = reply.read().decode("utf-8", errors="replace")
                status, location = reply.status, reply.getheader("Location")
                client.close()
                return status, data, location
            card = '/admin/files/' + file_id
            endpoint = card + '/delete'
            status, html, _ = request("GET", endpoint)
            self.assertEqual(status, 200)
            self.assertIn("&lt;First&gt;", html)
            self.assertIn("same.pdf", html)
            self.assertIn("Edition: Unknown", html)
            self.assertIn('href="' + card + '">Cancel', html)
            self.assertEqual(request("GET", card)[0], 200)
            self.assertEqual(request("GET", "/files/" + file_id)[0], 200)
            token = re.search('name="csrf_token" value="([^"]+)"', html)[1]
            body = urlencode({"csrf_token": token, "confirm": "delete"})
            headers = {"Content-Type": "application/x-www-form-urlencoded"}
            for rejected, code in (({"Origin": "http://evil.invalid"},403), ({"Sec-Fetch-Site":"cross-site"},403), ({"Host":"evil.invalid"},400)):
                self.assertEqual(request("POST", endpoint, body, **(headers | rejected))[0], code)
            for invalid, code in (("confirm=delete",403), (body + "&confirm=delete",403), (body.replace(token,"wrong"),403), ("x" * 4097,413), ("bad",400)):
                self.assertEqual(request("POST", endpoint, invalid, **headers)[0], code)
            self.assertEqual(request("GET", card)[0], 200)
            with patch.object(deletion, "_cleanup", side_effect=PermissionError("injected unlink failure")):
                self.assertEqual(request("POST", endpoint, body, **headers)[0], 500)
            self.assertEqual(request("GET", endpoint)[0], 200)
            status, _, location = request("POST", endpoint, body, **headers)
            self.assertEqual((status, location), (303, "/"))
            for path in (card, endpoint, '/files/' + file_id, '/passages/' + quote(file_id + ':1', safe='')):
                self.assertEqual(request("GET", path)[0], 404)
            self.assertEqual(request("POST", endpoint, body, **headers)[0], 404)
            async with Client(create_mcp_server(self.app)) as client:
                tools = (await client.list_tools()).tools
                self.assertEqual({tool.name for tool in tools}, {"search", "get_passage"})
                result = (await client.call_tool("search", {"query":"control"})).structured_content
                self.assertEqual(result["results"], [])
                self.assertEqual(result["issues"], [])
                missing = await client.call_tool("get_passage", {"passage_id":file_id + ":1"})
                self.assertTrue(missing.is_error)
