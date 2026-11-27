"""Acceptance for spec://mvp/SEARCH#edit-metadata; fixtures never edit user data."""

import http.client
import sqlite3
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from html.parser import HTMLParser
from urllib.parse import quote, urlencode, urlsplit

from mcp import Client

from regulations.imports import ImportConflict
from regulations.metadata import ImportValidationError
from regulations.mcp import create_server as create_mcp_server
from regulations.storage import connect
from test_imports import ImportFixture, pdf_bytes
from test_runtime import http_client
from test_uploads import multipart


class FormValues(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.values = {}
        self.current = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "input" and "name" in attrs:
            self.values[attrs["name"]] = attrs.get("value", "")
        if tag == "select":
            self.current = attrs.get("name")
        if tag == "option" and self.current and "selected" in attrs:
            self.values[self.current] = attrs.get("value", "")

    def handle_endtag(self, tag):
        if tag == "select":
            self.current = None


def snapshot(settings):
    with closing(connect(settings)) as db:
        return {table: [tuple(row) for row in db.execute("SELECT * FROM " + table)]
                for table in ("documents", "document_files", "file_pages", "extraction_runs")}


class EditMetadataTests(ImportFixture, unittest.TestCase):
    def add(self, texts=("control phrase",)):
        return self.app.import_pdf("same.pdf", pdf_bytes(texts), self.fields).record

    def test_all_fields_update_preserves_identity_original_extraction_and_duplicate_rules(self):
        record = self.add()
        before = snapshot(self.settings)
        content = self.app.original_path(record["file_id"]).read_bytes()
        source = self.app.get_passage(record["file_id"] + ":1")
        fields = {
            "title": " Corrected title ", "document_type": "act", "languages": "EN, de de",
            "edition_label": " Corrected edition ", "jurisdiction": "DE",
            "source_name": "Official collection", "source_page_url": "https://example.org/publication",
            "content_extent": "excerpt", "download_url": "https://example.org/source.pdf",
        }
        self.app.update_metadata(record["file_id"], fields)
        changed = self.app.get_import(record["file_id"])
        self.assertEqual(changed["title"], "Corrected title")
        self.assertEqual(changed["languages"], ["de", "en"])
        for key in ("document_type", "jurisdiction", "source_name", "source_page_url", "content_extent", "download_url"):
            self.assertEqual(changed[key], fields[key])
        admin_fields = {"title", "document_type", "languages", "edition_label", "jurisdiction", "source_name", "source_page_url", "content_extent", "download_url", "updated_at"}
        for key in set(record) - admin_fields:
            self.assertEqual(changed[key], record[key], key)
        after = snapshot(self.settings)
        self.assertEqual(after["file_pages"], before["file_pages"])
        self.assertEqual(after["extraction_runs"], before["extraction_runs"])
        self.assertEqual(self.app.original_path(record["file_id"]).read_bytes(), content)
        updated_source = self.app.get_passage(source["passage_id"])
        for key in ("text", "file_id", "document_id", "passage_id", "page_number", "original_url"):
            self.assertEqual(updated_source[key], source[key])
        duplicate = self.app.import_pdf("renamed.pdf", content, fields)
        self.assertTrue(duplicate.duplicate)
        self.assertEqual(duplicate.record["file_id"], record["file_id"])
        with self.assertRaises(ImportConflict):
            self.app.import_pdf("same.pdf", content, self.fields)

    def test_invalid_values_rollback_and_optional_fields_clear(self):
        record = self.add()
        before = snapshot(self.settings)
        for changes in ({"title":" "}, {"document_type":"bad"}, {"languages":""}, {"download_url":"javascript:alert(1)"}, {"content_extent":"bad"}, {"title":"文" * 1366}):
            with self.subTest(changes=changes), self.assertRaises(ImportValidationError):
                self.app.update_metadata(record["file_id"], self.fields | changes)
            self.assertEqual(snapshot(self.settings), before)
        self.app.update_metadata(record["file_id"], self.fields | {"edition_label":"new", "jurisdiction":"DE", "source_name":"known", "source_page_url":"https://example.org/", "download_url":"https://example.org/f", "content_extent":"complete"})
        self.app.update_metadata(record["file_id"], self.fields | {key:" " for key in ("edition_label", "jurisdiction", "source_name", "source_page_url", "download_url", "content_extent")})
        cleared = self.app.get_import(record["file_id"])
        for key in ("edition_label", "jurisdiction", "source_name", "source_page_url", "download_url"):
            self.assertIsNone(cleared[key])
        self.assertEqual(cleared["content_extent"], "unknown")

    def test_second_table_write_failure_rolls_back_entire_edit(self):
        record = self.add()
        before = snapshot(self.settings)
        with closing(connect(self.settings)) as db:
            db.executescript("CREATE TRIGGER fail_metadata BEFORE UPDATE ON document_files BEGIN SELECT RAISE(ABORT, 'injected file update failure'); END;")
        with self.assertRaises(sqlite3.IntegrityError):
            self.app.update_metadata(record["file_id"], self.fields | {"title":"Must not persist", "source_name":"Must not persist"})
        self.assertEqual(snapshot(self.settings), before)

    def test_missing_original_partial_and_failed_cards_can_be_edited(self):
        for texts in (("partial control", None), (None,), ("missing original",)):
            record = self.add(texts)
            if texts == ("missing original",):
                self.app.original_path(record["file_id"]).unlink()
            self.app.update_metadata(record["file_id"], self.fields | {"title":"Corrected"})
            updated = self.app.get_import(record["file_id"])
            self.assertEqual(updated["title"], "Corrected")
            self.assertEqual(updated["extraction_status"], record["extraction_status"])

    def test_concurrent_edit_and_delete_never_resurrect_card(self):
        record = self.add()
        barrier = threading.Barrier(2)
        def edit():
            barrier.wait(timeout=5)
            try:
                self.app.update_metadata(record["file_id"], self.fields | {"title":"Concurrent update"})
                return "saved"
            except FileNotFoundError:
                return "absent"
        def delete():
            barrier.wait(timeout=5)
            self.app.delete_document(record["file_id"])
        with ThreadPoolExecutor(max_workers=2) as pool:
            edited, removed = pool.submit(edit), pool.submit(delete)
            self.assertIn(edited.result(timeout=10), ("saved", "absent"))
            removed.result(timeout=10)
        with self.assertRaises(FileNotFoundError):
            self.app.update_metadata(record["file_id"], {"title":""})
        self.assertEqual(self.app.list_imports(), [])


class EditMetadataAdapterTests(ImportFixture, unittest.IsolatedAsyncioTestCase):
    def request(self, base, method, path, fields=None, body=None, headers=None):
        address = urlsplit(base)
        if fields is not None:
            body = urlencode(fields)
        supplied = {"Content-Type":"application/x-www-form-urlencoded"} if method == "POST" else {}
        supplied.update(headers or {})
        client = http.client.HTTPConnection(address.hostname, address.port, timeout=5)
        client.request(method, path, body=body, headers=supplied)
        reply = client.getresponse()
        status, location, data = reply.status, reply.getheader("Location"), reply.read()
        client.close()
        return status, location, data

    async def test_form_prefill_invalid_cancel_save_views_and_mcp_share_updated_metadata(self):
        old = self.app.import_pdf("same.pdf", pdf_bytes(("control phrase",)), self.fields | {"source_name":"Old source", "edition_label":"Old edition"}).record
        card = '/admin/files/' + old["file_id"]
        endpoint = card + '/edit'
        immutable = snapshot(self.settings)
        content = self.app.original_path(old["file_id"]).read_bytes()
        with http_client(self.app) as base:
            status, _, body = self.request(base,"GET",endpoint)
            self.assertEqual(status,200)
            html = body.decode()
            fields = FormValues(html).values
            self.assertEqual(fields["source_name"], "Old source")
            self.assertEqual(fields["edition_label"], "Old edition")
            self.assertEqual(fields["languages"], ",".join(old["languages"]))
            self.assertNotIn('type="file"', html)
            self.assertIn('href="' + card + '">Cancel', html)
            self.assertEqual(self.request(base,"GET",card)[0],200)
            self.assertEqual(snapshot(self.settings), immutable)
            invalid = fields | {"title":"", "edition_label":"<script>"}
            status, _, body = self.request(base,"POST",endpoint,invalid)
            self.assertEqual(status,400)
            self.assertIn(b"&lt;script&gt;",body)
            self.assertEqual(snapshot(self.settings), immutable)
            fields |= {"title":"<Corrected title>","edition_label":"", "jurisdiction":"DE", "source_name":"New source", "source_page_url":"https://example.org/pub", "download_url":"https://example.org/pdf", "content_extent":"excerpt"}
            status, location, _ = self.request(base,"POST",endpoint,fields)
            self.assertEqual((status,location),(303,card))
            for path in (card, '/', '/search?q=control', '/passages/' + quote(old["file_id"] + ':1',safe='')):
                status,_,body = self.request(base,"GET",path)
                self.assertEqual(status,200)
                self.assertIn(b"&lt;Corrected title&gt;",body)
            self.assertEqual(self.request(base,"GET",'/files/'+old["file_id"])[2],content)
            async with Client(create_mcp_server(self.app)) as client:
                result = (await client.call_tool("search",{"query":"control"})).structured_content
                self.assertEqual(result["results"][0]["title"],"<Corrected title>")
                self.assertIsNone(result["results"][0]["edition_label"])
                source = (await client.call_tool("get_passage",{"passage_id":old["file_id"]+':1'})).structured_content
                self.assertEqual(source["jurisdiction"],"DE")
                self.assertEqual(source["file_id"],old["file_id"])

    async def test_stale_form_after_delete_reports_unavailable_even_for_invalid_values(self):
        old = self.app.import_pdf("same.pdf", pdf_bytes(), self.fields).record
        endpoint = '/admin/files/'+old["file_id"]+'/edit'
        with http_client(self.app) as base:
            fields = FormValues(self.request(base,"GET",endpoint)[2].decode()).values
            self.app.delete_document(old["file_id"])
            for changes in ({"title":""}, {"title":"文" * 1366}, {}):
                status,_,body = self.request(base,"POST",endpoint,fields | changes)
                self.assertEqual(status,404)
                self.assertIn(b"Document unavailable",body)
            self.assertEqual(self.request(base,"GET",endpoint)[0],404)

    async def test_long_multilingual_import_can_be_saved_without_changes(self):
        fields = self.fields | {key:"文"*1365 for key in ("title","edition_label","jurisdiction","source_name")}
        fields["languages"] = ",".join(f"de-x-{index:04x}" for index in range(400))
        fields |= {key:"https://example.org/"+"文"*1350 for key in ("source_page_url","download_url")}
        with http_client(self.app) as base:
            token = FormValues(self.request(base,"GET",'/admin/import')[2].decode()).values["csrf_token"]
            mime, body = multipart([(key,None,value.encode()) for key,value in (fields | {"csrf_token":token}).items()]+[("pdf","source.pdf",pdf_bytes())])
            status, location, _ = self.request(base,"POST",'/admin/import',body=body,headers={"Content-Type":mime})
            self.assertEqual(status,303)
            record = self.app.get_import(self.app.list_imports()[0]["file_id"])
            before = snapshot(self.settings)
            values = FormValues(self.request(base,"GET",location+'/edit')[2].decode()).values
            self.assertGreater(len(urlencode(values)),64*1024)
            self.assertEqual(values["title"],fields["title"])
            self.assertEqual(values["languages"],fields["languages"])
            self.assertLessEqual(len(values["languages"].encode("utf-8")),4096)
            self.assertEqual(self.request(base,"POST",location+'/edit',values)[0],303)
            after = self.app.get_import(record["file_id"])
            for key in fields:
                self.assertEqual(after[key], record[key])
            current = snapshot(self.settings)
            self.assertEqual(current["file_pages"],before["file_pages"])
            self.assertEqual(current["extraction_runs"],before["extraction_runs"])

    async def test_security_limits_and_database_failure_leave_metadata_unchanged(self):
        old = self.app.import_pdf("same.pdf",pdf_bytes(),self.fields).record
        endpoint='/admin/files/'+old["file_id"]+'/edit'
        with http_client(self.app) as base:
            fields=FormValues(self.request(base,"GET",endpoint)[2].decode()).values
            before=snapshot(self.settings)
            for headers,code in (({"Origin":"http://evil.invalid"},403),({"Sec-Fetch-Site":"cross-site"},403),({"Host":"evil.invalid"},400),({"Content-Type":"application/pdf"},400)):
                self.assertEqual(self.request(base,"POST",endpoint,fields,headers=headers)[0],code)
            for body,code in ((urlencode(fields)+"&title=duplicate",400),(urlencode(fields)+"&file_id=other",400),(urlencode(fields | {"csrf_token":"wrong"}),403),(urlencode(fields)+"&title=%GG",400),("x"*125000,413)):
                self.assertEqual(self.request(base,"POST",endpoint,body=body)[0],code)
            self.assertEqual(self.request(base,"POST",endpoint,fields | {"title":"文"*1366})[0],400)
            self.assertEqual(snapshot(self.settings),before)
            with closing(connect(self.settings)) as db:
                db.executescript("CREATE TRIGGER fail_metadata BEFORE UPDATE ON document_files BEGIN SELECT RAISE(ABORT, 'injected failure'); END;")
            self.assertEqual(self.request(base,"POST",endpoint,fields | {"title":"Cannot persist"})[0],500)
            self.assertEqual(snapshot(self.settings),before)
