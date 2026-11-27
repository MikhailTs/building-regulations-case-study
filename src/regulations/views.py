"""Server HTML for the local administrator; input is escaped on output."""

from html import escape
from importlib.resources import files
from string import Template
from urllib.parse import quote

from .metadata import CONTENT_EXTENTS, DOCUMENT_TYPES


def page(title: str, content: str) -> str:
    template = files("regulations").joinpath("templates/index.html").read_text(encoding="utf-8")
    return Template(template).substitute(title=escape(title), content=content)


def input_field(name: str, label: str, values: dict, required=False, kind="text") -> str:
    value = escape(str(values.get(name, "")), quote=True)
    return (
        f'<label for="{name}">{label}{" *" if required else ""}</label>'
        f'<input id="{name}" name="{name}" type="{kind}" value="{value}"'
        f'{" required" if required else ""}>'
    )


def select_field(name: str, label: str, choices: tuple, values: dict, required=False) -> str:
    options = '<option value="">Choose a type</option>' if required else ""
    value = values.get(name)
    if value and value not in choices:
        options += '<option selected value="' + escape(str(value), quote=True) + '">' + escape(str(value)) + ' (invalid)</option>'
    for choice in choices:
        selected = " selected" if values.get(name) == choice else ""
        options += f'<option value="{choice}"{selected}>{escape(choice.replace("_", " "))}</option>'
    return (
        f'<label for="{name}">{label}{" *" if required else ""}</label>'
        f'<select id="{name}" name="{name}"{" required" if required else ""}>{options}</select>'
    )


def upload_form(values: dict | None = None, error: str | None = None, csrf_token: str = "") -> str:
    values = values or {}
    alert = (f'<div class="notice error" role="alert" data-import-error>{escape(error)}</div>'
             '<p>Select the PDF again before importing.</p>') if error else ""
    body = '<header><p class="eyebrow">Administrator</p><h1>Import a PDF</h1><p>Save an original and prepare its pages for search.</p></header>' + alert
    body += '<form id="pdf-import" action="/admin/import" method="post" enctype="multipart/form-data">'
    body += '<input type="hidden" name="csrf_token" value="' + escape(csrf_token, quote=True) + '">'
    body += '<section class="panel"><h2>Original file</h2>'
    body += '<label for="pdf">PDF file *</label><input id="pdf" name="pdf" type="file" accept="application/pdf,.pdf" required>'
    body += '<p class="hint">One PDF per import. Maximum upload request: 64 MiB, including form fields.</p>'
    body += '<button id="preview-pdf" class="secondary" type="button" hidden>Refresh suggestions</button>'
    body += '<p id="preview-status" role="status" hidden></p></section>'
    body += '<p id="import-status" class="notice error" role="alert" hidden></p>'
    body += metadata_fields(values, suggestions=True)
    body += '<div class="actions"><button type="submit">Import PDF</button><a href="/">Cancel</a></div><p class="hint">Processing finishes before the document card opens. Fields marked * are required.</p></form>'
    return page("Import a PDF", body + '<script type="module" src="/assets/import-preview.js"></script>')


def metadata_fields(values: dict, *, suggestions: bool = False) -> str:
    body = '<section class="panel"><h2>Document details</h2><p class="hint">Use the document itself as your source. Dates are never inferred from the filename.</p><div class="grid">'
    for name, label, required, wide in (
        ("title", "Title", True, True),
        ("document_type", "Document type", True, False),
        ("languages", "Languages (for example de, en)", True, False),
        ("edition_label", "Edition / version", False, False),
        ("jurisdiction", "Declared jurisdiction", False, False),
    ):
        field = select_field(name, label, DOCUMENT_TYPES, values, required) if name == "document_type" else input_field(name, label, values, required)
        if suggestions and name in ("title", "languages", "edition_label"):
            field += f'<div class="suggestions" data-suggestions="{name}" hidden></div>'
        body += f'<div class="{"wide" if wide else ""}">{field}</div>'
    body += '</div><p class="hint">Jurisdiction describes the supplied document; it does not establish legal applicability.</p></section>'
    body += '<section class="panel"><h2>File provenance <span class="optional">Optional</span></h2><p class="hint">Leave unavailable information blank. For repository examples, enter “Provided example collection” as the source.</p><div class="grid">'
    for name, label, kind, wide in (
        ("source_page_url", "Official publication page URL", "url", True),
        ("content_extent", "File extent", "select", False),
        ("source_name", "Source name", "text", False),
        ("download_url", "File source / download URL", "url", True),
    ):
        field = select_field(name, label, CONTENT_EXTENTS, values) if kind == "select" else input_field(name, label, values, kind=kind)
        body += f'<div class="{"wide" if wide else ""}">{field}</div>'
    return body + '</div></section>'


def edit_form(file_id: str, values: dict, csrf_token: str, error: str | None = None) -> str:
    values = dict(values)
    if isinstance(values.get("languages"), (list, tuple)):
        values["languages"] = ",".join(values["languages"])
    values = {key: value if value is not None else "" for key, value in values.items()}
    body = '<header><p class="eyebrow">Administrator</p><h1>Edit document metadata</h1><p>Correct the card details. The stored PDF and extracted pages are preserved.</p></header>'
    if error:
        body += '<div class="notice error" role="alert">' + escape(error) + '</div>'
    body += '<form method="post" action="/admin/files/' + quote(file_id, safe='') + '/edit">'
    body += '<input type="hidden" name="csrf_token" value="' + escape(csrf_token, quote=True) + '">'
    body += metadata_fields(values)
    body += '<div class="actions"><button type="submit">Save metadata</button><a href="/admin/files/' + quote(file_id, safe='') + '">Cancel</a></div></form>'
    return page("Edit document metadata", body)


def collection(records: list[dict]) -> str:
    body = '<header class="row"><div><p class="eyebrow">Administrator</p><h1>Documents</h1><p>Your imported originals and extraction results.</p></div><a class="button" href="/admin/import">Import PDF</a></header>'
    if not records:
        body += '<section class="panel empty"><h2>No documents yet</h2><p>Import one PDF to preserve its original and inspect the extraction result.</p><a href="/admin/import">Import your first PDF</a></section>'
    else:
        body += '<section class="panel"><ul class="documents">'
        for record in records:
            body += f'<li><a href="/admin/files/{record["file_id"]}">{escape(record["title"])}</a><span class="badge">{escape(record["extraction_status"])}</span><p class="hint">{escape(record["original_filename"])}</p></li>'
        body += '</ul></section>'
    body += '<p><a href="/search">Search the imported collection</a></p>'
    return page("Documents", body)


def document_card(record: dict, message: str | None = None) -> str:
    body = '<header><p class="eyebrow">Imported document</p><h1>' + escape(record["title"]) + '</h1></header>'
    if message:
        body += '<div class="notice" role="alert">' + escape(message) + '</div>'
    body += f'<section class="panel"><h2>Extraction <span class="badge">{escape(record["extraction_status"])}</span></h2>'
    if record["error_details"]:
        body += '<p class="notice error">' + escape(record["error_details"]) + '</p>'
    missing = record["missing_pages"]
    body += f'<p>{record["page_count"] - len(missing)} of {record["page_count"]} physical pages have extracted text.</p>'
    if missing:
        body += '<p>Pages without extracted text: <strong>' + ', '.join(map(str, missing)) + '</strong>.</p><p class="hint">The cause may be unknown. This alone does not identify scans or a need for OCR.</p>'
    body += '</section><section class="panel"><h2>Original</h2>'
    if record["original_available"]:
        body += f'<a class="button secondary" href="/files/{record["file_id"]}" target="_blank" rel="noopener">Open original PDF</a>'
    else:
        body += '<p class="notice error">The original file is unavailable. Its source cannot currently be verified.</p>'
    body += '</section><section class="panel"><h2>Document &amp; provenance</h2><dl>'
    labels = (
        ("Document type", "document_type"), ("Edition / version", "edition_label"),
        ("Declared jurisdiction", "jurisdiction"), ("File extent", "content_extent"),
        ("Source name", "source_name"), ("Official publication URL", "source_page_url"),
        ("File source URL", "download_url"), ("Original filename", "original_filename"),
        ("MIME type", "mime_type"), ("Size (bytes)", "file_size_bytes"),
    )
    body += '<dt>Languages</dt><dd>' + escape(', '.join(record["languages"])) + '</dd>'
    for label, key in labels:
        value = record[key]
        body += '<dt>' + label + '</dt><dd>' + escape(str(value) if value is not None else "Unknown") + '</dd>'
    body += '</dl></section><details class="panel"><summary>Import details</summary><dl>'
    technical_labels = (
        ("SHA-256", "sha256"), ("Imported at (UTC)", "imported_at"),
        ("Created at", "created_at"), ("Updated at", "updated_at"),
        ("Document ID", "document_id"), ("Family ID", "document_family_id"),
        ("File ID", "file_id"), ("Storage key", "storage_key"), ("Extractor", "extractor_name"),
        ("Extractor version", "extractor_version"), ("Started at", "started_at"),
        ("Completed at", "completed_at"),
    )
    for label, key in technical_labels:
        value = record[key]
        body += '<dt>' + label + '</dt><dd>' + escape(str(value) if value is not None else "Unknown") + '</dd>'
    body += '</dl></details><div class="actions"><a href="/admin/import">Import another PDF</a><a href="/">All documents</a>'
    body += f'<a href="/admin/files/{record["file_id"]}/edit">Edit metadata</a>'
    body += f'<a href="/admin/files/{record["file_id"]}/delete">Delete document</a></div>'
    return page(record["title"], body)


def delete_confirmation(file_id: str, record: dict | None, csrf_token: str, error: str | None = None) -> str:
    body = '<header><p class="eyebrow">Administrator</p><h1>Delete document permanently?</h1></header>'
    if error:
        body += '<div class="notice error" role="alert">' + escape(error) + '</div>'
    if record is not None:
        body += '<section class="panel"><h2>' + escape(record["title"]) + '</h2>'
        body += '<p>Edition: ' + escape(record["edition_label"] or "Unknown") + '</p>'
        body += '<p>PDF: ' + escape(record["original_filename"]) + '</p></section>'
    else:
        body += '<p>The document is no longer in the collection. Finish the pending cleanup.</p>'
    body += '<p>The document, stored PDF and extracted pages will be permanently removed. Old links to its PDF and pages will stop opening. This cannot be undone.</p>'
    body += '<p>Other documents and the file you originally uploaded are preserved.</p>'
    body += '<form class="panel" method="post" action="/admin/files/' + escape(file_id, quote=True) + '/delete">'
    body += '<input type="hidden" name="csrf_token" value="' + escape(csrf_token, quote=True) + '">'
    body += '<button type="submit" name="confirm" value="delete">Delete document permanently</button></form>'
    cancel = '/admin/files/' + quote(file_id, safe='') if record is not None else '/'
    body += '<p><a href="' + cancel + '">Cancel</a></p>'
    return page("Delete document", body)


def search_form(query: str = "", response: dict | None = None, error: str | None = None) -> str:
    body = '<header><p class="eyebrow">Reader</p><h1>Search documents</h1><p>Find a source page and check its original PDF.</p></header>'
    body += '<form class="panel" action="/search" method="get"><label for="query">Word or phrase</label>'
    body += '<input id="query" name="q" type="search" value="' + escape(query, quote=True) + '" required>'
    body += '<p class="hint">Case and whitespace are ignored. Matches stay within one physical page.</p><button type="submit">Search</button></form>'
    if error:
        body += '<div class="notice error" role="alert">' + escape(error) + '</div>'
    if response is None:
        return page("Search documents", body)
    if response["issues"]:
        body += '<section class="notice" role="status"><h2>Collection coverage is limited</h2><p>Results cover accessible extracted pages. Some documents cannot be fully checked.</p><ul>'
        labels = {
            "extraction_failed": "Text extraction failed",
            "partial_extraction": "Text extraction is incomplete",
            "original_unavailable": "Original PDF is unavailable",
            "extraction_not_complete": "Extraction has not completed",
        }
        for issue in response["issues"]:
            body += '<li data-issue-file="' + escape(issue["file_id"], quote=True) + '"><strong>' + escape(issue["title"]) + '</strong>: '
            body += escape('; '.join(labels[reason] for reason in issue["reasons"]))
            if issue["missing_pages"]:
                body += '. Physical pages without text: ' + ', '.join(map(str, issue["missing_pages"]))
            if issue["error_details"]:
                body += '<p>' + escape(issue["error_details"]) + '</p>'
            body += '</li>'
        body += '</ul></section>'
    if not response["results"]:
        body += '<section class="panel empty"><h2>No matches among available pages</h2><p>Try another word or phrase. Any collection limitations are listed above.</p></section>'
    else:
        body += f'<p>Matching pages among available pages: {len(response["results"])}.</p>'
        for result in response["results"]:
            passage_url = "/passages/" + quote(result["passage_id"], safe="")
            body += '<article class="panel" data-passage-id="' + escape(result["passage_id"], quote=True) + '">'
            body += '<h2><a href="' + passage_url + '">' + escape(result["title"]) + '</a></h2>'
            body += source_metadata(result)
            body += '<blockquote class="snippet">' + escape(result["snippet"]) + '</blockquote>'
            body += '<div class="actions"><a href="' + passage_url + '">Read full page</a><a href="' + escape(result["original_url"], quote=True) + '" target="_blank" rel="noopener">Open original PDF</a></div></article>'
    return page("Search results", body)


def source_metadata(record: dict) -> str:
    edition = "Unknown" if record["edition_label"] is None else str(record["edition_label"])
    jurisdiction = "Unknown" if record["jurisdiction"] is None else str(record["jurisdiction"])
    label = "Unknown" if record["page_label"] is None else str(record["page_label"])
    return (
        '<p class="hint">Edition: ' + escape(edition) + ' · Jurisdiction: ' + escape(jurisdiction)
        + f' · Physical PDF page: {record["page_number"]} · Printed label: ' + escape(label) + '</p>'
    )


def passage_page(record: dict) -> str:
    body = '<header><p class="eyebrow">Source page</p><h1>' + escape(record["title"]) + '</h1>'
    body += source_metadata(record) + '</header><p><a class="button" href="' + escape(record["original_url"], quote=True) + '" target="_blank" rel="noopener">Open original PDF at this page</a></p>'
    body += '<section class="panel"><h2>Full extracted page text</h2><p class="hint">Compare quotations with the original; PDF layout and extraction can differ.</p>'
    body += '<pre class="passage-text" data-passage-id="' + escape(record["passage_id"], quote=True) + '">' + escape(record["text"]) + '</pre></section><a href="/search">Back to search</a>'
    return page(record["title"], body)
