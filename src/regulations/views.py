"""Server HTML for the local administrator; input is escaped on output."""

import json
from html import escape
from importlib.resources import files
from string import Template
from urllib.parse import quote

from . import date_views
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


def document_card(record: dict, message: str | None = None, *, links: list[dict] | None = None,
                  amended_cards: list[dict] | None = None) -> str:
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
    body += '</dl></details>'
    if links is not None:
        body += amendment_card_links(record["file_id"], links, amended_cards)
    body += '<div class="actions"><a href="/admin/import">Import another PDF</a><a href="/">All documents</a>'
    body += f'<a href="/admin/files/{record["file_id"]}/edit">Edit metadata</a>'
    body += f'<a href="/admin/files/{record["file_id"]}/delete">Delete document</a></div>'
    return page(record["title"], body)


def delete_confirmation(file_id: str, record: dict | None, csrf_token: str, error: str | None = None, *, link_count: int = 0) -> str:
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
    if link_count:
        body += f'<p>This will also remove {link_count} dependent amendment link{"s" if link_count != 1 else ""}.</p>'
    body += '<p>Other documents and the file you originally uploaded are preserved.</p>'
    body += '<form class="panel" method="post" action="/admin/files/' + escape(file_id, quote=True) + '/delete">'
    body += '<input type="hidden" name="csrf_token" value="' + escape(csrf_token, quote=True) + '">'
    body += '<button type="submit" name="confirm" value="delete">Delete document permanently</button></form>'
    cancel = '/admin/files/' + quote(file_id, safe='') if record is not None else '/'
    body += '<p><a href="' + cancel + '">Cancel</a></p>'
    return page("Delete document", body)


def amendment_base(file_id: str) -> str:
    return f'/admin/files/{quote(file_id, safe="")}/amendments'


def amendment_card_links(file_id: str, links: list[dict], amended_cards: list[dict] | None) -> str:
    base = amendment_base(file_id)
    body = f'<section class="panel" id="amendments"><h2>Amendment links</h2><a class="button secondary" href="{base}/new">Add amendment link</a>'
    if links:
        body += '<ul class="documents amendment-list">'
        for link in links:
            relation_id = link["relation_id"]
            path = f"{base}/{relation_id}"
            dates_path = date_views.base_url(file_id, relation_id)
            source_id = link["source_file_id"]
            edition = link["edition_label"] or "Unknown"
            body += (
                f'<li><details class="amendment-detail"><summary>View amendment for <strong>{escape(link["target_locator"])}</strong>'
                f' · Physical page {link["target_page_number"]}</summary>'
                f'<div id="amendment-{relation_id}">'
                '<p class="hint">Description of the change</p>'
                f'<p class="amendment-description">{escape(link["description"])}</p>'
                '<p class="hint">Affected text in the original</p>'
                f'<blockquote class="snippet">{escape(link["affected_excerpt"])}</blockquote>'
                + amendment_pdf(file_id, link["target_page_number"], link["target_original_available"], "Original position")
                + '<p class="hint">Amendment instruction</p>'
                + f'<blockquote class="snippet">{escape(link["instruction_excerpt"])}</blockquote>'
                + amendment_pdf(source_id, link["source_page_number"], link["source_original_available"], "Amendment instruction")
                + '</div></details>'
                + f'<p><a href="/admin/files/{source_id}#amendments">{escape(link["title"])}</a>'
                  f' · {escape(edition)} · {escape(link["instruction_locator"])}</p>'
                + f'<div class="actions"><a href="{path}/replacement">Replacement</a>'
                  f'<a href="{dates_path}">Date confirmations</a><a href="{path}/edit">Edit link</a>'
                  f'<a href="{path}/delete">Remove link</a></div></li>'
            )
        body += '</ul>'
    else:
        body += '<p>No amendments to this document are registered.</p>'
    if amended_cards:
        body += '<h3>Documents amended by this act</h3><ul class="documents">'
        for link in amended_cards:
            target = f'/admin/files/{link["target_file_id"]}#amendment-{link["relation_id"]}'
            edition = link["edition_label"] or "Unknown"
            body += (
                f'<li><a href="{target}">{escape(link["title"])} · {escape(link["target_locator"])}</a>'
                f'<span class="hint"> · {escape(edition)} · {escape(link["instruction_locator"])}</span>'
                f'<p class="amendment-description">{escape(link["description"])}</p></li>'
            )
        body += '</ul>'
    return body + '</section>'


def amendment_pdf(file_id: str, number: int, available: bool, label: str) -> str:
    if not available:
        return f'<p class="hint">{label} PDF unavailable for verification.</p>'
    return f'<p><a href="/files/{file_id}#page={number}" target="_blank" rel="noopener">Open {label.lower()} PDF</a></p>'


def amendment_form(card: dict, documents: list[dict], values: dict, csrf_token: str,
                   relation_id: str | None = None, error: str | None = None,
                   conflict_id: str | None = None) -> str:
    file_id = card["file_id"]
    base = amendment_base(file_id)
    title = "Edit amendment link" if relation_id else "Add amendment link"
    action = f"{base}/{relation_id}/edit" if relation_id else f"{base}/new"
    body = f'<header><h1>{title}</h1><p>{escape(card["title"])}</p></header>'
    if error:
        body += f'<div class="notice error" role="alert">{escape(error)}'
        if conflict_id:
            body += f' <a href="{base}/{conflict_id}/edit">Open existing link</a>'
        body += '</div>'
    body += (
        f'<form method="post" action="{action}" id="amendment-form" data-target-file="{file_id}">'
        f'<input type="hidden" name="csrf_token" value="{escape(csrf_token, quote=True)}">'
        '<noscript><p class="notice">Enable JavaScript to select passages for this form.</p></noscript>'
        '<fieldset class="panel"><legend>Original position</legend>'
        + amendment_page_picker("target", values, (("target", "Mark full position"), ("affected", "Mark affected text")))
        + input_field("target_locator", "Position label", values, required=True)
        + '</fieldset><fieldset class="panel"><legend>Amending instruction</legend>'
        '<label for="instruction_file_id">Amending document</label>'
        '<select name="instruction_file_id" id="instruction_file_id" required>'
        '<option value="">Choose a document</option>'
    )
    saved_file = values.get("instruction_file_id", "")
    for record in documents:
        candidate = record["file_id"]
        if candidate == file_id:
            continue
        label = record["title"] + (" · " + record["edition_label"] if record["edition_label"] else "")
        selected = " selected" if candidate == saved_file else ""
        body += f'<option value="{candidate}"{selected}>{escape(label)}</option>'
    body += (
        '</select>'
        + amendment_page_picker("instruction", values, (("instruction", "Mark instruction"),))
        + input_field("instruction_locator", "Instruction label", values, required=True)
        + f'</fieldset><div class="panel"><label for="description">Description of the change</label>'
        f'<textarea id="description" name="description" rows="3" required>{escape(str(values.get("description", "")))}</textarea></div>'
        '<p id="amendment-range-error" class="notice error" role="status" hidden>Mark the affected text within the full position.</p>'
        f'<div class="actions"><button type="submit" disabled>Save link</button>'
        f'<a href="/admin/files/{file_id}#amendments">Cancel</a></div></form>'
        '<script type="module" src="/assets/amendment-editor.js"></script>'
    )
    return page(title, body)


def amendment_page_picker(side: str, values: dict, marks: tuple) -> str:
    saved = escape(str(values.get(f"{side}_passage_id", "")), quote=True)
    body = (
        f'<label for="{side}_passage_id">Physical PDF page</label>'
        f'<select id="{side}_passage_id" name="{side}_passage_id" data-saved="{saved}" required disabled>'
        '<option value="">Choose a page</option></select>'
        f'<p id="{side}-status" class="hint" role="status"></p>'
        f'<button id="{side}-retry" type="button" class="secondary" hidden>Retry loading page data</button>'
        f'<p><a id="{side}-original" target="_blank" rel="noopener" hidden>Open PDF at this page</a></p>'
        f'<label for="{side}-text">Extracted page text</label>'
        f'<textarea id="{side}-text" class="selection-text" rows="10" readonly disabled></textarea>'
        '<p class="hint">Select text in the page above, then mark the selection.</p>'
    )
    for key, label in marks:
        start = escape(str(values.get(f"{key}_start", "")), quote=True)
        end = escape(str(values.get(f"{key}_end", "")), quote=True)
        body += (
            f'<input type="hidden" name="{key}_start" value="{start}">'
            f'<input type="hidden" name="{key}_end" value="{end}">'
            f'<button type="button" class="secondary" data-mark="{key}" disabled>{label}</button>'
            f'<blockquote class="snippet" id="{key}-selection" aria-live="polite" hidden></blockquote>'
        )
    return body


def remove_amendment_form(file_id: str, relation_id: str, values: dict, csrf_token: str,
                          error: str | None = None) -> str:
    title = "Remove amendment link?"
    action = f"{amendment_base(file_id)}/{relation_id}/delete"
    body = f'<header><h1>{title}</h1></header>'
    if error:
        body += f'<p class="notice error" role="alert">{escape(error)}</p>'
    body += (
        f'<p>{escape(values["target_locator"])} · {escape(values["instruction_locator"])}</p>'
        '<p>This removes the selected annotation.</p>'
        f'<form class="panel" method="post" action="{action}">'
        f'<input type="hidden" name="csrf_token" value="{escape(csrf_token, quote=True)}">'
        '<button type="submit" name="confirm" value="delete">Remove link</button></form>'
        f'<p><a href="/admin/files/{file_id}#amendments">Cancel</a></p>'
    )
    return page(title, body)


def replacement_form(file_id: str, relation_id: str, context: dict, csrf_token: str,
                     error: str | None = None) -> str:
    action = f"{amendment_base(file_id)}/{relation_id}/replacement"
    token = f'<input type="hidden" name="csrf_token" value="{escape(csrf_token, quote=True)}">'
    selection = context["selection"]
    start = selection["replacement_start"] if selection else ""
    end = selection["replacement_end"] if selection else ""
    original, instruction = context["original"], context["instruction"]
    data = escape(json.dumps(context["instruction_text"]), quote=True)
    body = '<header><h1>Confirm a replacement</h1>'
    body += f'<p>{escape(original["title"])} · {escape(context["target_locator"])}</p></header>'
    if error:
        body += f'<p class="notice error" role="alert">{escape(error)}</p>'
    body += (
        '<section class="panel"><h2>Original position</h2>'
        f'<blockquote class="snippet">{escape(context["position_text"])}</blockquote>'
        '<h3>Affected text</h3>'
        f'<blockquote class="snippet">{escape(context["affected_text"])}</blockquote>'
        + source_page_links(original, "original position")
        + '</section><section class="panel"><h2>Amendment instruction</h2>'
        f'<p>{escape(instruction["title"])} · {escape(context["instruction_locator"])}</p>'
        + source_page_links(instruction, "amendment instruction")
        + f'<form method="post" action="{action}" id="replacement-selection" '
        f'data-instruction="{data}" data-instruction-start="{context["instruction_start"]}">'
        + token
        + f'<input type="hidden" name="position_revision" value="{context["position_revision"]}">'
        f'<input type="hidden" name="replacement_start" value="{start}">'
        f'<input type="hidden" name="replacement_end" value="{end}">'
        '<label for="replacement-instruction">Select the exact new words in the marked instruction</label>'
        '<textarea id="replacement-instruction" class="selection-text" rows="6" readonly></textarea>'
        '<noscript><p class="notice">Enable JavaScript to select the new words.</p></noscript>'
        '<button id="mark-replacement" type="button" class="secondary" disabled>Mark new words</button>'
        '<p id="replacement-selection-status" role="status"></p>'
        '<blockquote class="snippet" id="replacement-selection-text" hidden></blockquote>'
        '<button type="submit" disabled>Save selection and preview</button></form></section>'
    )
    if selection:
        before, inserted, after = (escape(part) for part in context["preview"])
        body += (
            '<section class="panel"><h2>Reconstructed position</h2>'
            f'<blockquote class="snippet">{before}<mark>{inserted}</mark>{after}</blockquote>'
        )
        if selection["confirmed"]:
            body += '<p>This replacement is confirmed and included in search.</p>'
        else:
            selection_id = escape(selection["selection_id"], quote=True)
            body += (
                f'<form method="post" action="{action}/confirm" id="confirm-replacement">'
                + token
                + f'<input type="hidden" name="selection_id" value="{selection_id}">'
                '<button type="submit">Confirm replacement</button></form>'
            )
        body += '</section>'
    body += f'<p><a href="/admin/files/{file_id}#amendment-{relation_id}">Back to amendment link</a></p>'
    body += '<script type="module" src="/assets/amendment-editor.js"></script>'
    return page("Confirm a replacement", body)


def search_form(query: str = "", response: dict | None = None, error: str | None = None) -> str:
    body = '<header><p class="eyebrow">Reader</p><h1>Search documents</h1><p>Find a source page and check its original PDF.</p></header>'
    body += '<form class="panel" action="/search" method="get"><label for="query">Word or phrase</label>'
    body += '<input id="query" name="q" type="search" value="' + escape(query, quote=True) + '" required>'
    body += '<p class="hint">Search ignores case and whitespace.</p><button type="submit">Search</button></form>'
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
    reconstructed = response.get("replacement_results", [])
    if not response["results"] and not reconstructed:
        body += '<section class="panel empty"><h2>No matches among available pages</h2><p>Try another word or phrase. Any collection limitations are listed above.</p></section>'
    if response["results"]:
        body += f'<p>Matching pages among available pages: {len(response["results"])}.</p>'
        for result in response["results"]:
            passage_url = "/passages/" + quote(result["passage_id"], safe="")
            body += '<article class="panel" data-passage-id="' + escape(result["passage_id"], quote=True) + '">'
            body += '<h2><a href="' + passage_url + '">' + escape(result["title"]) + '</a></h2>'
            body += source_metadata(result)
            body += '<blockquote class="snippet">' + escape(result["snippet"]) + '</blockquote>'
            body += date_views.reader_dates(result["effective_dates"])
            body += '<div class="actions"><a href="' + passage_url + '">Read full page</a><a href="' + escape(result["original_url"], quote=True) + '" target="_blank" rel="noopener">Open original PDF</a></div>'
            body += known_amendments(result) + '</article>'
    for result in reconstructed:
        original, instruction = result["original"], result["instruction"]
        scope = escape(instruction["jurisdiction"] or "Unknown")
        snippet = "".join(
            f'<mark>{escape(segment["text"])}</mark>' if segment["source"] == "instruction" else escape(segment["text"])
            for segment in result["segments"]
        )
        body += (
            f'<article class="panel" data-replacement-relation="{result["relation_id"]}">'
            f'<h2>Reconstructed match · {scope}</h2>'
            f'<h3>{escape(original["title"])} · {escape(result["target_locator"])}</h3>'
            + source_metadata(original)
            + '<p class="hint">Highlighted words come from the amendment instruction. The surrounding text comes from the original position.</p>'
            + f'<blockquote class="snippet">{snippet}</blockquote>'
            + source_page_links(original, "original position")
            + f'<h3>{escape(instruction["title"])} · {escape(instruction["locator"])}</h3>'
            + source_metadata(instruction)
            + source_page_links(instruction, "amendment instruction")
            + '</article>'
        )
    return page("Search results", body)


def source_page_links(record: dict, label: str) -> str:
    passage = quote(record["passage_id"], safe="")
    pdf = escape(record["original_url"], quote=True)
    return (
        f'<div class="actions"><a href="/passages/{passage}">Read {label} page</a>'
        f'<a href="{pdf}" target="_blank" rel="noopener">Open {label} PDF</a></div>'
    )


def source_metadata(record: dict) -> str:
    edition = "Unknown" if record["edition_label"] is None else str(record["edition_label"])
    jurisdiction = "Unknown" if record["jurisdiction"] is None else str(record["jurisdiction"])
    label = "Unknown" if record["page_label"] is None else str(record["page_label"])
    return (
        '<p class="hint">Edition: ' + escape(edition) + ' · Jurisdiction: ' + escape(jurisdiction)
        + f' · Physical PDF page: {record["page_number"]} · Printed label: ' + escape(label) + '</p>'
    )


def known_amendments(record: dict) -> str:
    if not record["amendments"]:
        return ""
    body = '<section class="known-amendments"><h2>Known amendments</h2>'
    for link in record["amendments"]:
        instruction = link["instruction"]
        body += (
            f'<article data-relation-id="{link["relation_id"]}"><h3>{escape(link["target_locator"])}</h3>'
            '<p class="hint">Affected text in the original</p>'
            f'<blockquote class="snippet">{escape(link["affected_excerpt"])}</blockquote>'
        )
        if "match_overlaps_change" in link:
            match = ("The search match overlaps the affected text." if link["match_overlaps_change"]
                     else "The change affects a different part of this position.")
            body += f'<p class="hint">{match}</p>'
        body += (
            f'<p class="amendment-description">{escape(link["description"])}</p>'
            f'<p><strong>{escape(instruction["title"])} · {escape(instruction["locator"])}</strong></p>'
            + source_metadata(instruction)
            + f'<blockquote class="snippet">{escape(instruction["excerpt"])}</blockquote>'
            + f'<div class="actions"><a href="{escape(record["original_url"], quote=True)}" target="_blank" rel="noopener">Open original position PDF</a>'
        )
        if instruction["original_available"]:
            body += f'<a href="{escape(instruction["original_url"], quote=True)}" target="_blank" rel="noopener">Open amendment instruction PDF</a>'
        else:
            body += '<span class="hint">Amendment original unavailable for verification.</span>'
        body += '</div></article>'
    return body + '</section>'


def passage_page(record: dict) -> str:
    body = '<header><p class="eyebrow">Source page</p><h1>' + escape(record["title"]) + '</h1>'
    body += source_metadata(record) + '</header><p><a class="button" href="' + escape(record["original_url"], quote=True) + '" target="_blank" rel="noopener">Open original PDF at this page</a></p>'
    body += '<section class="panel"><h2>Full extracted page text</h2><p class="hint">Compare quotations with the original; PDF layout and extraction can differ.</p>'
    body += '<pre class="passage-text" data-passage-id="' + escape(record["passage_id"], quote=True) + '">' + escape(record["text"]) + '</pre></section>'
    body += '<div class="panel">' + date_views.reader_dates(record["effective_dates"]) + '</div>'
    body += known_amendments(record) + '<p><a href="/search">Back to search</a></p>'
    return page(record["title"], body)
