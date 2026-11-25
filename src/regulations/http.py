"""Local server-rendered HTML adapter for spec://mvp/SEARCH#runtime."""

import argparse
import logging
import os
import secrets
import shutil
import sqlite3
from dataclasses import replace
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

from .application import Application
from .runtime import create_application
from . import views
from .imports import ImportConflict
from .metadata import ImportValidationError
from .uploads import MAX_UPLOAD_BYTES, parse_upload
from .search import InvalidQuery, OriginalUnavailable, PassageNotFound

logger = logging.getLogger(__name__)


def create_server(
    application: Application, port: int = 8000
) -> ThreadingHTTPServer:
    """Bind only to the loopback interface; port 0 is useful for isolated tests."""
    csrf_token = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        def valid_host(self) -> bool:
            hosts = self.headers.get_all("Host", [])
            allowed = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
            if self.server.server_port == 80:
                allowed.update({"127.0.0.1", "localhost"})
            if len(hosts) != 1 or hosts[0].lower() not in allowed:
                self.send_html(400, views.page("Invalid host", "<h1>Use the local server URL.</h1>"))
                return False
            return True

        def do_GET(self) -> None:
            if not self.valid_host():
                return
            target = urlsplit(self.path)
            if target.path == "/":
                self.send_html(200, views.collection(application.list_imports()))
                return
            if target.path == "/admin/import":
                self.send_html(200, views.upload_form(csrf_token=csrf_token))
                return
            if target.path.startswith("/admin/files/"):
                try:
                    record = application.get_import(unquote(target.path[len("/admin/files/"):]))
                    self.send_html(200, views.document_card(record))
                except FileNotFoundError as error:
                    self.send_html(404, views.page("Not found", escape(str(error))))
                return
            if target.path.startswith("/files/"):
                try:
                    file_id = unquote(target.path[len("/files/"):])
                    path = application.original_path(file_id)
                    with path.open("rb") as original:
                        self.send_response(200)
                        self.send_header("Content-Type", "application/pdf")
                        self.send_header("Content-Length", str(os.fstat(original.fileno()).st_size))
                        self.send_header("Content-Disposition", f'inline; filename="{file_id}.pdf"')
                        self.send_header("X-Content-Type-Options", "nosniff")
                        self.end_headers()
                        shutil.copyfileobj(original, self.wfile)
                except FileNotFoundError as error:
                    self.send_html(404, views.page("Original unavailable", escape(str(error))))
                return
            try:
                if target.path == "/search":
                    queries = parse_qs(target.query, keep_blank_values=True).get("q")
                    if queries is None:
                        self.send_html(200, views.search_form())
                        return
                    query = queries[0]
                    self.send_html(200, views.search_form(query, application.search(query)))
                elif target.path.startswith("/passages/"):
                    result = application.get_passage(unquote(target.path[len("/passages/"):]))
                    self.send_html(200, views.passage_page(result))
                else:
                    self.send_html(404, "<h1>Page not found</h1>")
                    return
            except InvalidQuery as error:
                self.send_html(400, views.search_form(query, error=str(error)))
            except PassageNotFound as error:
                self.send_html(404, views.page("Page not found", '<h1>Page not found</h1><p>' + escape(str(error)) + '</p>'))
            except OriginalUnavailable as error:
                self.send_html(410, views.page("Original unavailable", '<h1>Original unavailable</h1><p>' + escape(str(error)) + '</p>'))

        def do_POST(self) -> None:
            if not self.valid_host():
                return
            if urlsplit(self.path).path != "/admin/import":
                self.send_html(404, views.page("Not found", "<h1>Page not found</h1>"))
                return
            expected_origin = "http://" + self.headers["Host"].lower()
            if (self.headers.get("Origin") not in (None, expected_origin)
                    or self.headers.get("Sec-Fetch-Site") == "cross-site"):
                self.send_html(403, views.page("Upload rejected", "<h1>Open the upload form on this server.</h1>"))
                return
            lengths = self.headers.get_all("Content-Length", [])
            if (len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit()
                    or self.headers.get("Transfer-Encoding") is not None):
                self.send_html(400, views.upload_form(error="A valid upload length is required.", csrf_token=csrf_token))
                return
            if len(lengths[0]) > 20 or int(lengths[0]) > MAX_UPLOAD_BYTES:
                self.send_html(413, views.upload_form(error="Upload exceeds 64 MiB. Choose a smaller PDF.", csrf_token=csrf_token))
                return
            length = int(lengths[0])
            fields = {}
            try:
                self.connection.settimeout(30)
                body = self.rfile.read(length)
                if len(body) != length:
                    raise ImportValidationError("The upload was interrupted. Please select the PDF again.")
                upload = parse_upload(self.headers.get("Content-Type", ""), body)
                fields = upload.fields
                token = fields.pop("csrf_token", "")
                if not secrets.compare_digest(token.encode("utf-8"), csrf_token.encode("ascii")):
                    self.send_html(403, views.upload_form(fields, "This form expired or is invalid. Select the PDF again.", csrf_token))
                    return
                outcome = application.import_pdf(upload.filename, upload.content, fields)
                record = outcome.record
                if record["extraction_status"] == "failed":
                    self.send_html(422, views.document_card(record, "The PDF was saved, but extraction failed."))
                elif outcome.duplicate:
                    self.send_html(200, views.document_card(record, "Already imported. The existing record has been preserved."))
                else:
                    self.send_response(303)
                    self.send_header("Location", "/admin/files/" + record["file_id"])
                    self.send_header("Content-Length", "0")
                    self.end_headers()
            except ImportConflict as error:
                self.send_html(409, views.document_card(error.record, str(error)))
            except ImportValidationError as error:
                self.send_html(400, views.upload_form(fields, str(error), csrf_token))
            except TimeoutError:
                self.send_html(408, views.upload_form(fields, "Upload timed out. Please try again.", csrf_token))
            except (OSError, sqlite3.Error):
                logger.exception("PDF import could not be saved")
                self.send_html(500, views.upload_form(fields, "Import could not be saved. Check server diagnostics and try again.", csrf_token))

        def send_html(self, status: int, page: str) -> None:
            body = page.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            logger.info(format, *args)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local application scaffold.")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    application = create_application()
    with create_server(application, args.port) as server:
        # Resolve the actual listening port before accepting requests, including --port 0.
        if "REGULATIONS_HTTP_BASE_URL" not in os.environ:
            application.settings = replace(application.settings, http_base_url=f"http://127.0.0.1:{server.server_port}")
        elif (urlsplit(application.settings.http_base_url).port or 80) != server.server_port:
            parser.error("REGULATIONS_HTTP_BASE_URL port must match --port.")
        logger.info("HTTP scaffold at http://127.0.0.1:%s", server.server_port)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
