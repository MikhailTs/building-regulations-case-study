"""Local server-rendered HTML adapter for spec://mvp/SEARCH#runtime."""

import argparse
import json
import logging
import os
import re
import secrets
import shutil
import sqlite3
from dataclasses import replace
from html import escape
from importlib.resources import files
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

from .application import Application
from .amendments import FORM_FIELDS as AMENDMENT_FIELDS, AmendmentConflict, AmendmentValidationError
from .runtime import create_application
from . import date_views, views
from .effective_dates import FORM_FIELDS as DATE_FIELDS, DateValidationError
from .imports import ImportConflict
from .metadata import ImportValidationError
from .replacements import CONFIRMATION_FIELDS, SELECTION_FIELDS, ReplacementConflict
from .uploads import FIELD_NAMES, MAX_UPLOAD_BYTES, parse_upload
from .search import InvalidQuery, OriginalUnavailable, PassageNotFound
from .suggestions import preview_pdf

logger = logging.getLogger(__name__)

AMENDMENT_EDITOR = re.compile(r"/admin/files/([0-9a-f-]{36})/amendments/(?:(new)|([0-9a-f-]{36})/(edit|delete))")
AMENDMENT_PAGES = re.compile(r"/admin/files/([0-9a-f-]{36})/amendment-pages(?:/([0-9]{1,19}))?")
DATE_EDITOR = re.compile(r"/admin/files/([0-9a-f-]{36})/amendments/([0-9a-f-]{36})/dates(?:/([0-9a-f-]{36})/(edit|remove))?")
REPLACEMENT_EDITOR = re.compile(r"/admin/files/([0-9a-f-]{36})/amendments/([0-9a-f-]{36})/replacement(/confirm)?")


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
            if target.path in ("/assets/import-preview.js", "/assets/amendment-editor.js", "/assets/effective-date-editor.js"):
                script = files("regulations").joinpath("templates", target.path.rsplit("/", 1)[1]).read_bytes()
                self.send_content(200, script, "text/javascript; charset=utf-8")
                return
            if dates := DATE_EDITOR.fullmatch(target.path):
                self.show_date_form(*dates.groups())
                return
            if (replacement := REPLACEMENT_EDITOR.fullmatch(target.path)) and replacement[3] is None:
                self.show_replacement_form(replacement[1], replacement[2])
                return
            if editor := AMENDMENT_EDITOR.fullmatch(target.path):
                file_id, new, relation_id, action = editor.groups()
                self.show_amendment_form(file_id, relation_id, new or action)
                return
            if pages := AMENDMENT_PAGES.fullmatch(target.path):
                self.amendment_page_data(*pages.groups())
                return
            if target.path.startswith("/admin/files/") and target.path.endswith("/edit"):
                file_id = unquote(target.path[len("/admin/files/"):-len("/edit")])
                try:
                    self.send_html(200, views.edit_form(file_id, application.get_import(file_id), csrf_token))
                except FileNotFoundError as error:
                    self.send_html(404, views.page("Document unavailable", escape(str(error))))
                except (OSError, sqlite3.Error):
                    logger.exception("Could not open metadata editor")
                    self.send_html(500, views.page("Editor unavailable", "<h1>Could not open the editor. Try again.</h1>"))
                return
            if target.path.startswith("/admin/files/") and target.path.endswith("/delete"):
                file_id = unquote(target.path[len("/admin/files/"):-len("/delete")])
                try:
                    record = self.deletion_record(file_id)
                    count = application.count_amendments(file_id) if record is not None else 0
                    self.send_html(200, views.delete_confirmation(file_id, record, csrf_token, link_count=count))
                except FileNotFoundError as error:
                    self.send_html(404, views.page("Not found", escape(str(error))))
                except (OSError, sqlite3.Error):
                    logger.exception("Could not read deletion confirmation")
                    self.send_html(500, views.page("Deletion unavailable", "<h1>Could not open deletion confirmation. Try again.</h1>"))
                return
            if target.path.startswith("/admin/files/"):
                try:
                    record = application.get_import(unquote(target.path[len("/admin/files/"):]))
                    self.send_document_card(200, record)
                except FileNotFoundError as error:
                    self.send_html(404, views.page("Not found", escape(str(error))))
                return
            if target.path.startswith("/files/"):
                try:
                    file_id = unquote(target.path[len("/files/"):])
                    original = application.open_original(file_id)
                except FileNotFoundError as error:
                    self.send_html(404, views.page("Original unavailable", escape(str(error))))
                    return
                except (sqlite3.Error, OSError):
                    logger.exception("Original temporarily unavailable")
                    self.send_html(503, views.page("Original temporarily unavailable", "<h1>Original temporarily unavailable</h1><p>Please retry this link shortly.</p>"), retry_after=1)
                    return
                with original:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/pdf")
                    self.send_header("Content-Length", str(os.fstat(original.fileno()).st_size))
                    self.send_header("Content-Disposition", f'inline; filename="{file_id}.pdf"')
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()
                    shutil.copyfileobj(original, self.wfile)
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
            path = urlsplit(self.path).path
            if dates := DATE_EDITOR.fullmatch(path):
                self.write_date(*dates.groups())
                return
            if replacement := REPLACEMENT_EDITOR.fullmatch(path):
                self.write_replacement(*replacement.groups())
                return
            if editor := AMENDMENT_EDITOR.fullmatch(path):
                file_id, new, relation_id, action = editor.groups()
                self.write_amendment(file_id, relation_id, new or action)
                return
            if path.startswith("/admin/files/") and path.endswith("/edit"):
                self.edit_metadata(unquote(path[len("/admin/files/"):-len("/edit")]))
                return
            if path.startswith("/admin/files/") and path.endswith("/delete"):
                self.delete_document(unquote(path[len("/admin/files/"):-len("/delete")]))
                return
            if path not in ("/admin/import", "/admin/import/preview"):
                self.send_html(404, views.page("Not found", "<h1>Page not found</h1>"))
                return
            preview = path.endswith("/preview")

            def upload_error(status: int, message: str) -> None:
                if preview:
                    self.send_json(status, {"message": message})
                else:
                    self.send_html(status, views.upload_form(fields, message, csrf_token))

            fields = {}
            expected_origin = "http://" + self.headers["Host"].lower()
            if (self.headers.get("Origin") not in (None, expected_origin)
                    or self.headers.get("Sec-Fetch-Site") == "cross-site"):
                upload_error(403, "Open the upload form on this server.")
                return
            lengths = self.headers.get_all("Content-Length", [])
            if (len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit()
                    or self.headers.get("Transfer-Encoding") is not None):
                upload_error(400, "A valid upload length is required.")
                return
            if len(lengths[0]) > 20 or int(lengths[0]) > MAX_UPLOAD_BYTES:
                upload_error(413, "Upload exceeds 64 MiB. Choose a smaller PDF.")
                return
            length = int(lengths[0])
            try:
                self.connection.settimeout(30)
                body = self.rfile.read(length)
                if len(body) != length:
                    raise ImportValidationError("The upload was interrupted. Please select the PDF again.")
                upload = parse_upload(self.headers.get("Content-Type", ""), body)
                fields = upload.fields
                token = fields.pop("csrf_token", "")
                if not secrets.compare_digest(token.encode("utf-8"), csrf_token.encode("ascii")):
                    upload_error(403, "This form expired or is invalid. Open the import form again.")
                    return
                if preview:
                    try:
                        result = preview_pdf(upload.content)
                    except ImportValidationError:
                        raise
                    except Exception:
                        logger.exception("Metadata preview failed")
                        upload_error(500, "Could not prepare suggestions. You can still try importing manually.")
                        return
                    self.send_json(200, result)
                    return
                outcome = application.import_pdf(upload.filename, upload.content, fields)
                record = outcome.record
                if record["extraction_status"] == "failed":
                    self.send_document_card(422, record, "The PDF was saved, but extraction failed.")
                elif outcome.duplicate:
                    self.send_document_card(200, record, "Already imported. The existing record has been preserved.")
                else:
                    self.send_response(303)
                    self.send_header("Location", "/admin/files/" + record["file_id"])
                    self.send_header("Content-Length", "0")
                    self.end_headers()
            except ImportConflict as error:
                self.send_document_card(409, error.record, str(error))
            except ImportValidationError as error:
                upload_error(400, str(error))
            except TimeoutError:
                upload_error(408, "Upload timed out. Please try again.")
            except (OSError, sqlite3.Error):
                logger.exception("PDF import could not be saved")
                upload_error(500, "Import could not be saved. Check server diagnostics and try again.")

        def send_document_card(self, status: int, record: dict, message: str | None = None) -> None:
            links = application.list_amendments(record["file_id"])
            amended_cards = application.list_amended_cards(record["file_id"])
            self.send_html(status, views.document_card(record, message, links=links, amended_cards=amended_cards))

        def amendment_page_data(self, file_id: str, number: str | None) -> None:
            try:
                result = ({"pages": application.amendment_pages(file_id)} if number is None
                          else application.amendment_page(file_id, number))
                self.send_json(200, result)
            except OriginalUnavailable as error:
                self.send_json(410, {"message": str(error)})
            except PassageNotFound as error:
                self.send_json(404, {"message": str(error)})
            except (OSError, sqlite3.Error):
                logger.exception("Could not load amendment page")
                self.send_json(500, {"message": "Could not load the page. Try again."})

        def show_amendment_form(self, file_id: str, relation_id: str | None, action: str,
                                *, status: int = 200, values: dict | None = None,
                                error: str | None = None, conflict_id: str | None = None) -> None:
            try:
                card = application.get_import(file_id)
                if values is None:
                    values = application.get_amendment(file_id, relation_id) if relation_id else {}
                if action == "delete":
                    body = views.remove_amendment_form(file_id, relation_id, values, csrf_token, error)
                else:
                    body = views.amendment_form(
                        card, application.list_imports(), values, csrf_token, relation_id, error, conflict_id
                    )
                self.send_html(status, body)
            except FileNotFoundError as read_error:
                back = f"/admin/files/{file_id}#amendments"
                self.send_html(404, views.page("Amendment editor unavailable",
                    f'<h1>Amendment editor unavailable</h1><p>{escape(str(read_error))}</p><a href="{back}">Back to document</a>'))
            except (OSError, sqlite3.Error):
                logger.exception("Could not open amendment editor")
                self.send_html(500, views.page("Amendment editor unavailable",
                    '<h1>Could not open the amendment editor. Try again.</h1>'))

        def read_admin_fields(self, allowed, label: str, max_bytes: int):
            expected_origin = "http://" + self.headers["Host"].lower()
            if (self.headers.get("Origin") not in (None, expected_origin)
                    or self.headers.get("Sec-Fetch-Site") == "cross-site"):
                self.send_html(403, views.page("Request rejected", f"<h1>Open the {label} form on this server.</h1>"))
                return None
            lengths = self.headers.get_all("Content-Length", [])
            if (len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit()
                    or len(lengths[0]) > 10 or self.headers.get("Transfer-Encoding") is not None):
                self.send_html(400, views.page("Invalid request", "<h1>A valid request length is required.</h1>"))
                return None
            length = int(lengths[0])
            if length > max_bytes:
                self.send_html(413, views.page("Invalid request", f"<h1>{label.capitalize()} form is too large.</h1>"))
                return None
            if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/x-www-form-urlencoded":
                self.send_html(400, views.page("Invalid request", f"<h1>Use the {label} form.</h1>"))
                return None
            self.connection.settimeout(30)
            body = self.rfile.read(length)
            if len(body) != length:
                raise ValueError("Interrupted request")
            encoded = body.decode("ascii")
            if re.search(r"%(?![0-9a-fA-F]{2})", encoded):
                raise ValueError("Invalid percent encoding")
            allowed = allowed | {"csrf_token"}
            parsed = parse_qs(encoded, keep_blank_values=True, strict_parsing=True, max_num_fields=len(allowed), errors="strict")
            if set(parsed) - allowed or any(len(value) != 1 for value in parsed.values()):
                raise ValueError("Unexpected or repeated field")
            fields = {key: value[0] for key, value in parsed.items()}
            token = fields.pop("csrf_token", "")
            if not secrets.compare_digest(token.encode("utf-8"), csrf_token.encode("ascii")):
                self.send_html(403, views.page("Request rejected", f"<h1>Use the current {label} form.</h1>"))
                return None
            return fields

        def write_amendment(self, file_id: str, relation_id: str | None, action: str) -> None:
            fields = {}
            try:
                fields = self.read_admin_fields({"confirm"} if action == "delete" else AMENDMENT_FIELDS,
                                                "amendment", 3 * 4096 * 3 + 2048)
                if fields is None:
                    return
                if action == "delete":
                    if fields.get("confirm") != "delete":
                        self.send_html(403, views.page("Request rejected", "<h1>Confirm removal using the current form.</h1>"))
                        return
                    application.delete_amendment(file_id, relation_id)
                else:
                    application.save_amendment(file_id, fields, relation_id)
                self.send_response(303)
                self.send_header("Location", f"/admin/files/{file_id}#amendments")
                self.send_header("Content-Length", "0")
                self.end_headers()
            except AmendmentConflict as error:
                self.show_amendment_form(file_id, relation_id, action, status=409,
                                         values=fields, error=str(error), conflict_id=error.relation_id)
            except AmendmentValidationError as error:
                self.show_amendment_form(file_id, relation_id, action, status=400, values=fields, error=str(error))
            except FileNotFoundError as error:
                self.show_amendment_form(file_id, relation_id, action, status=404, error=str(error))
            except ValueError:
                self.send_html(400, views.page("Invalid request", "<h1>Invalid amendment form.</h1>"))
            except TimeoutError:
                self.send_html(408, views.page("Request timed out", "<h1>The request timed out. Try again.</h1>"))
            except (OSError, sqlite3.Error):
                logger.exception("Amendment change could not be saved")
                self.show_amendment_form(file_id, relation_id, action, status=500,
                                         values=fields if action != "delete" else None,
                                         error="The change could not be saved. Try again.")

        def show_replacement_form(self, file_id: str, relation_id: str,
                                  *, status: int = 200, error: str | None = None) -> None:
            try:
                context = application.replacement_editor(file_id, relation_id)
                self.send_html(status, views.replacement_form(file_id, relation_id, context, csrf_token, error))
            except OriginalUnavailable as read_error:
                self.replacement_unavailable(410, file_id, str(read_error))
            except FileNotFoundError as read_error:
                self.replacement_unavailable(404, file_id, str(read_error))
            except AmendmentValidationError as read_error:
                self.replacement_unavailable(409, file_id, str(read_error))
            except (OSError, sqlite3.Error):
                logger.exception("Could not open replacement editor")
                self.replacement_unavailable(500, file_id, "Could not open the editor. Try again.")

        def replacement_unavailable(self, status: int, file_id: str, error: str) -> None:
            self.send_html(status, views.page("Replacement unavailable",
                f'<h1>Replacement unavailable</h1><p>{escape(error)}</p>'
                f'<p><a href="/admin/files/{file_id}#amendments">Back to document</a></p>'))

        def write_replacement(self, file_id: str, relation_id: str, confirmation: str | None) -> None:
            try:
                fields = self.read_admin_fields(
                    CONFIRMATION_FIELDS if confirmation else SELECTION_FIELDS, "replacement", 2048,
                )
                if fields is None:
                    return
                if confirmation:
                    application.confirm_replacement(file_id, relation_id, fields.get("selection_id", ""))
                else:
                    application.save_replacement(file_id, relation_id, fields)
                self.send_response(303)
                self.send_header("Location", f"{views.amendment_base(file_id)}/{relation_id}/replacement")
                self.send_header("Content-Length", "0")
                self.end_headers()
            except ReplacementConflict as error:
                self.show_replacement_form(file_id, relation_id, status=409, error=str(error))
            except AmendmentValidationError as error:
                self.show_replacement_form(file_id, relation_id, status=400, error=str(error))
            except OriginalUnavailable as error:
                self.replacement_unavailable(410, file_id, str(error))
            except FileNotFoundError as error:
                self.replacement_unavailable(404, file_id, str(error))
            except ValueError:
                self.send_html(400, views.page("Invalid request", "<h1>Invalid replacement form.</h1>"))
            except TimeoutError:
                self.send_html(408, views.page("Request timed out", "<h1>The request timed out. Try again.</h1>"))
            except (OSError, sqlite3.Error):
                logger.exception("Replacement change could not be saved")
                self.replacement_unavailable(500, file_id, "The change could not be saved. Try again.")

        def show_date_form(self, file_id: str, relation_id: str, confirmation_id: str | None, action: str | None,
                           *, status: int = 200, fields: dict | None = None, error: str | None = None) -> None:
            try:
                card = application.get_import(file_id)
                context = application.date_confirmations(file_id, relation_id)
                selected = next((item for item in context["confirmations"] if item["confirmation_id"] == confirmation_id), None)
                if confirmation_id is not None and selected is None:
                    raise FileNotFoundError("This date confirmation is no longer on the amendment.")
                if action == "remove":
                    body = date_views.remove_form(file_id, relation_id, selected, csrf_token, error)
                else:
                    picker = views.amendment_page_picker("evidence-INDEX", {}, (("evidence-INDEX", "Mark evidence"),))
                    body = date_views.editor(
                        card, context, application.list_imports(), picker, csrf_token, selected, fields, error,
                    )
                self.send_html(status, views.page("Effective dates", body))
            except FileNotFoundError as read_error:
                self.send_html(404, views.page("Confirmation unavailable", '<h1>Confirmation unavailable</h1><p>'
                    + escape(str(read_error)) + f'</p><a href="/admin/files/{file_id}#amendments">Back to document</a>'))
            except (OSError, sqlite3.Error):
                logger.exception("Could not open date confirmation")
                self.send_html(500, views.page("Confirmation unavailable", "<h1>Could not open the form. Try again.</h1>"))

        def write_date(self, file_id: str, relation_id: str, confirmation_id: str | None, action: str | None) -> None:
            fields = {}
            try:
                fields = self.read_admin_fields({"confirm"} if action == "remove" else DATE_FIELDS, "date confirmation", 131072)
                if fields is None:
                    return
                if action == "remove":
                    if fields.get("confirm") != "remove":
                        self.send_html(403, views.page("Request rejected", "<h1>Confirm removal using the current form.</h1>"))
                        return
                    application.withdraw_date_confirmation(file_id, relation_id, confirmation_id)
                else:
                    application.save_date_confirmation(file_id, relation_id, fields, confirmation_id)
                self.send_response(303)
                self.send_header("Location", date_views.base_url(file_id, relation_id))
                self.send_header("Content-Length", "0")
                self.end_headers()
            except DateValidationError as error:
                self.show_date_form(file_id, relation_id, confirmation_id, action, status=400, fields=fields, error=str(error))
            except FileNotFoundError as error:
                self.show_date_form(file_id, relation_id, confirmation_id, action, status=404, error=str(error))
            except ValueError:
                self.send_html(400, views.page("Invalid request", "<h1>Invalid date confirmation form.</h1>"))
            except TimeoutError:
                self.send_html(408, views.page("Request timed out", "<h1>The request timed out. Try again.</h1>"))
            except (OSError, sqlite3.Error):
                logger.exception("Date confirmation could not be saved")
                self.show_date_form(file_id, relation_id, confirmation_id, action, status=500, fields=fields,
                                    error="The change could not be saved. Try again.")

        def deletion_record(self, file_id: str):
            try:
                return application.get_import(file_id)
            except FileNotFoundError:
                if not application.deletion_pending(file_id):
                    raise
                return None

        def edit_metadata(self, file_id: str) -> None:
            expected_origin = "http://" + self.headers["Host"].lower()
            if (self.headers.get("Origin") not in (None, expected_origin)
                    or self.headers.get("Sec-Fetch-Site") == "cross-site"):
                self.send_html(403, views.page("Save rejected", "<h1>Open the editor on this server.</h1>"))
                return
            lengths = self.headers.get_all("Content-Length", [])
            if (len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit()
                    or len(lengths[0]) > 10 or self.headers.get("Transfer-Encoding") is not None):
                self.send_html(400, views.page("Invalid request", "<h1>A valid request length is required.</h1>"))
                return
            # A UTF-8 byte may occupy three percent-encoded bytes on the wire.
            if int(lengths[0]) > 3 * 4096 * len(FIELD_NAMES) + 2048:
                self.send_html(413, views.page("Invalid request", "<h1>Metadata request is too large.</h1>"))
                return
            if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/x-www-form-urlencoded":
                self.send_html(400, views.page("Invalid request", "<h1>Use the metadata form.</h1>"))
                return
            fields = {}
            try:
                self.connection.settimeout(30)
                body = self.rfile.read(int(lengths[0]))
                if len(body) != int(lengths[0]):
                    raise ValueError("Interrupted request")
                encoded = body.decode("ascii")
                if re.search(r"%(?![0-9a-fA-F]{2})", encoded):
                    raise ValueError("Invalid percent encoding")
                parsed = parse_qs(encoded, keep_blank_values=True, strict_parsing=True, max_num_fields=len(FIELD_NAMES), errors="strict")
                if set(parsed) - FIELD_NAMES or any(len(values) != 1 for values in parsed.values()):
                    raise ValueError("Unexpected or repeated field")
                fields = {key: values[0] for key, values in parsed.items()}
                token = fields.pop("csrf_token", "")
                if not secrets.compare_digest(token.encode("utf-8"), csrf_token.encode("ascii")):
                    self.send_html(403, views.page("Save rejected", "<h1>Use the current metadata form.</h1>"))
                    return
                application.update_metadata(file_id, fields)
                self.send_response(303)
                self.send_header("Location", "/admin/files/" + file_id)
                self.send_header("Content-Length", "0")
                self.end_headers()
            except FileNotFoundError as error:
                self.send_html(404, views.page("Document unavailable", escape(str(error))))
            except ImportValidationError as error:
                self.send_html(400, views.edit_form(file_id, fields, csrf_token, str(error)))
            except (ValueError, UnicodeError):
                self.send_html(400, views.page("Invalid request", "<h1>Invalid metadata form.</h1>"))
            except TimeoutError:
                self.send_html(408, views.page("Request timed out", "<h1>Save request timed out. Try again.</h1>"))
            except (OSError, sqlite3.Error):
                logger.exception("Metadata could not be saved")
                self.send_html(500, views.edit_form(file_id, fields, csrf_token, "Metadata could not be saved. Try again."))

        def delete_document(self, file_id: str) -> None:
            expected_origin = "http://" + self.headers["Host"].lower()
            if (self.headers.get("Origin") not in (None, expected_origin)
                    or self.headers.get("Sec-Fetch-Site") == "cross-site"):
                self.send_html(403, views.page("Deletion rejected", "<h1>Open the confirmation on this server.</h1>"))
                return
            lengths = self.headers.get_all("Content-Length", [])
            if (len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit()
                    or len(lengths[0]) > 10 or self.headers.get("Transfer-Encoding") is not None):
                self.send_html(400, views.page("Invalid request", "<h1>A valid request length is required.</h1>"))
                return
            length = int(lengths[0])
            if length > 4096:
                self.send_html(413, views.page("Invalid request", "<h1>Confirmation request is too large.</h1>"))
                return
            if self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/x-www-form-urlencoded":
                self.send_html(400, views.page("Invalid request", "<h1>Use the deletion confirmation form.</h1>"))
                return
            try:
                self.connection.settimeout(30)
                body = self.rfile.read(length)
                if len(body) != length:
                    raise ValueError("Interrupted request")
                fields = parse_qs(body.decode("utf-8"), keep_blank_values=True, strict_parsing=True, max_num_fields=4, errors="strict")
                if (set(fields) != {"csrf_token", "confirm"} or fields["confirm"] != ["delete"]
                        or len(fields["csrf_token"]) != 1
                        or not secrets.compare_digest(fields["csrf_token"][0].encode("utf-8"), csrf_token.encode("ascii"))):
                    self.send_html(403, views.page("Deletion rejected", "<h1>Confirm deletion using the current form.</h1>"))
                    return
                application.delete_document(file_id)
                self.send_response(303)
                self.send_header("Location", "/")
                self.send_header("Content-Length", "0")
                self.end_headers()
            except FileNotFoundError as error:
                self.send_html(404, views.page("Not found", escape(str(error))))
            except (ValueError, UnicodeError):
                self.send_html(400, views.page("Invalid request", "<h1>Invalid deletion confirmation.</h1>"))
            except TimeoutError:
                self.send_html(408, views.page("Request timed out", "<h1>Deletion request timed out. Try again.</h1>"))
            except (OSError, sqlite3.Error):
                logger.exception("Document deletion did not finish")
                retry = '/admin/files/' + escape(file_id, quote=True) + '/delete'
                self.send_html(500, views.page("Deletion did not finish", '<h1>Deletion did not finish</h1><p>Retry the same document to finish deletion.</p><a href="' + retry + '">Return to deletion confirmation</a>'))

        def send_html(self, status: int, page: str, *, retry_after: int | None = None) -> None:
            self.send_content(status, page.encode("utf-8"), "text/html; charset=utf-8", retry_after=retry_after)

        def send_json(self, status: int, result: dict) -> None:
            self.send_content(status, json.dumps(result).encode("utf-8"), "application/json")

        def send_content(self, status: int, body: bytes, mime: str, *, retry_after: int | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            if retry_after is not None:
                self.send_header("Retry-After", str(retry_after))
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
