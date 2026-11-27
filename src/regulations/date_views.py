"""HTML for evidence curation and calendar boundaries at the point of reading."""

import json
from html import escape
from urllib.parse import quote

LABELS = {"effective_from": "Start date", "effective_to": "Last day (inclusive)"}


def base_url(file_id: str, relation_id: str) -> str:
    return f'/admin/files/{quote(file_id, safe="")}/amendments/{quote(relation_id, safe="")}/dates'


def sources_html(sources: list[dict]) -> str:
    body = '<ul class="date-sources">'
    for source in sources:
        label = f'{escape(source["title"])} · Physical page {source["page_number"]}'
        if source["original_available"]:
            url = escape(source["original_url"], quote=True)
            label = f'<a href="{url}" target="_blank" rel="noopener">{label}</a>'
        else:
            label += ' · PDF unavailable'
        body += f'<li>{label}<p class="passage-text">{escape(source["excerpt"])}</p></li>'
    return body + '</ul>'


def evidence_html(evidence: list[dict]) -> str:
    body = ""
    for item in evidence:
        if item["basis"] == "day_before_cessation":
            label = f'{item["normalized_date"]}, day before the stated cessation date {item["source_date"]}'
        else:
            label = item["source_date"]
        body += f'<p class="hint">{escape(label)}</p>' + sources_html(item["sources"])
    return body


def boundary_html(key: str, value: dict) -> str:
    status = value["status"]
    evidence = value["evidence"]
    if status == "confirmed":
        label = escape(value["date"])
        if len(evidence) == 1 and len(evidence[0]["sources"]) == 1:
            url = escape(evidence[0]["sources"][0]["original_url"], quote=True)
            label = f'<a href="{url}" target="_blank" rel="noopener">{label}</a>'
    elif status == "conflicting":
        label = ("Conflicting dates" if value["reason"] == "dates_disagree"
                 else "Conflict between the start date and last day")
    elif status == "source_unavailable":
        label = "Source unavailable for verification"
    else:
        label = "Unknown"
    body = f'<p class="date-boundary"><strong>{LABELS[key]}</strong> · {label}</p>'
    if evidence:
        opened = " open" if status == "conflicting" else ""
        body += f'<details{opened}><summary>Evidence</summary>' + evidence_html(evidence) + '</details>'
    return body


def reader_dates(values: dict) -> str:
    scopes = values["scopes"]
    body = '<section class="effective-dates"><h3>Effective dates</h3>'
    if not any(scope.get("applies_to_displayed_match", True) for scope in scopes):
        for key in LABELS:
            body += boundary_html(key, {"status": "unknown", "evidence": []})
    for scope in scopes:
        body += f'<section class="effective-scope"><h4>{escape(scope["target_locator"])}</h4>'
        if scope.get("applies_to_displayed_match") is False:
            body += '<p class="hint">Applies to a different occurrence on this page.</p>'
        body += f'<p class="passage-text">{escape(scope["affected_excerpt"])}</p>'
        for key in LABELS:
            body += boundary_html(key, scope[key])
        body += '</section>'
    return body + '</section>'


def editor(card: dict, context: dict, documents: list[dict], picker: str, csrf: str,
           selected: dict | None = None, fields: dict | None = None, error: str | None = None) -> str:
    relation_id = context["relation_id"]
    base = base_url(card["file_id"], relation_id)
    if fields is None:
        selected_values = selected or {}
        fields = {
            "boundary": selected_values.get("boundary", "effective_from"),
            "source_date": selected_values.get("source_date", ""),
            "basis": selected_values.get("basis", "stated"),
            "source_spans": json.dumps(selected_values.get("spans", [])),
        }
    action = f'{base}/{selected["confirmation_id"]}/edit' if selected else base
    back = f'/admin/files/{card["file_id"]}#amendment-{relation_id}'
    body = (
        f'<header><h1>Effective dates</h1><p>{escape(card["title"])} · {escape(context["target_locator"])}</p>'
        f'<a href="{back}">Back to amendment</a></header>'
        '<section class="panel"><h2>Affected text in the original</h2>'
        f'<blockquote class="snippet">{escape(context["affected_excerpt"])}</blockquote>'
        f'<h2>Amendment instruction · {escape(context["instruction_locator"])}</h2>'
        f'<blockquote class="snippet">{escape(context["instruction_excerpt"])}</blockquote></section>'
        '<section class="panel"><h2>Date confirmations</h2>'
    )
    if not context["confirmations"]:
        body += '<p>No dates have been confirmed for this link.</p>'
    else:
        body += '<ul class="documents">'
        for item in context["confirmations"]:
            path = f'{base}/{item["confirmation_id"]}'
            body += f'<li><strong>{LABELS[item["boundary"]]} · {escape(item["normalized_date"])}</strong>'
            if item["needs_review"]:
                body += '<p class="notice">The amendment selections changed. Confirm this evidence again to use it.</p>'
            body += evidence_html([item])
            edit_label = "Review and confirm again" if item["needs_review"] else "Edit confirmation"
            body += f'<div class="actions"><a href="{path}/edit">{edit_label}</a><a href="{path}/remove">Remove confirmation</a></div></li>'
        body += '</ul>'
    body += '</section>'
    if error:
        body += f'<p class="notice error" role="alert">{escape(error)}</p>'
    form_title = "Edit date confirmation" if selected else "Add date confirmation"
    body += (
        f'<form class="panel" id="date-editor" method="post" action="{action}"><h2>{form_title}</h2>'
        f'<input type="hidden" name="csrf_token" value="{escape(csrf, quote=True)}">'
        f'<input type="hidden" name="revision" value="{context["revision"]}">'
        f'<input type="hidden" name="source_spans" value="{escape(fields.get("source_spans", "[]"), quote=True)}">'
        '<noscript><p class="notice">Enable JavaScript to mark evidence on the source pages.</p></noscript>'
        '<div class="grid"><div><label for="boundary">Date boundary</label><select id="boundary" name="boundary">'
    )
    for key, label in LABELS.items():
        current = " selected" if fields.get("boundary") == key else ""
        body += f'<option value="{key}"{current}>{label}</option>'
    body += (
        '</select></div><div><label for="source_date">Date stated in the source</label>'
        f'<input type="date" id="source_date" name="source_date" value="{escape(fields.get("source_date", ""), quote=True)}" required>'
        '</div><div class="wide"><label for="basis">How the source establishes this boundary</label>'
        '<select id="basis" name="basis">'
    )
    for key, label in (("stated", "The source states this boundary date"), ("day_before_cessation", "The source states the day the text ceases to apply")):
        current = " selected" if fields.get("basis") == key else ""
        body += f'<option value="{key}"{current}>{label}</option>'
    body += (
        '</select></div></div><h3>Source evidence</h3>'
        '<p class="hint">Mark the excerpts that establish both the date and the affected text. Add a page for each excerpt you need.</p>'
        '<div id="date-source-rows"></div>'
        '<template id="date-source-template"><fieldset class="panel date-source"><legend>Evidence excerpt</legend>'
        '<label for="evidence-INDEX-document">Source document</label>'
        '<select id="evidence-INDEX-document" data-document><option value="">Choose a document</option>'
    )
    for document in documents:
        label = document["title"] + (" · " + document["edition_label"] if document["edition_label"] else "")
        body += f'<option value="{document["file_id"]}">{escape(label)}</option>'
    body += (
        '</select>' + picker
        + '<p><button type="button" class="secondary" data-remove>Remove excerpt</button></p></fieldset></template>'
        '<button type="button" id="add-date-source" class="secondary">Add evidence excerpt</button>'
        '<label class="date-verify"><input type="checkbox" name="verified" value="yes" required> '
        'I checked the date and its scope against the original PDFs.</label>'
        '<div class="actions"><button type="submit" disabled>Save confirmation</button>'
        + f'<a href="{base if selected else back}">Cancel</a></div></form>'
        '<script type="module" src="/assets/effective-date-editor.js"></script>'
    )
    return body


def remove_form(file_id: str, relation_id: str, selected: dict, csrf: str, error: str | None) -> str:
    base = base_url(file_id, relation_id)
    body = '<header><h1>Remove date confirmation?</h1></header>'
    if error:
        body += f'<p class="notice error" role="alert">{escape(error)}</p>'
    return (
        body + f'<p>{LABELS[selected["boundary"]]} · {escape(selected["normalized_date"])}</p>'
        f'<form class="panel" method="post" action="{base}/{selected["confirmation_id"]}/remove">'
        f'<input type="hidden" name="csrf_token" value="{escape(csrf, quote=True)}">'
        '<button type="submit" name="confirm" value="remove">Remove confirmation</button></form>'
        f'<a href="{base}">Cancel</a>'
    )
