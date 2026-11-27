"""Local text evidence for spec://mvp/IMPORT-SUGGESTIONS#evidence."""

import re
from dataclasses import replace

from .extraction import extract_pdf

TITLE_LABEL = re.compile(r"^(?:Titel|Title)\s*:\s*(.+)$", re.I)
ACT_TITLE = re.compile(
    r"^(?:[\w-]*(?:ordnung|gesetz|richtlinie)\b|(?:Building|Construction|Planning)\s+"
    r"(?:Regulations|Code|Standards|Act)\b|(?:Technical|Building)\s+(?:Guidance|Manual)\b)",
    re.I,
)
TITLE_CONTINUATION = re.compile(r"^(?:für|über|zur|zum|und|of|for|on|and)\s", re.I)
TITLE_CONNECTOR = re.compile(r"\b(?:für|über|zur|zum|und|of|for|on|and)$", re.I)
EDITION = re.compile(
    r"^(?:Version|Ausgabe|Edition|Release|Fassung|Stand|Revision)(?:\s*:\s*|\s+)"
    r"(?P<value>[vV]?\d+(?:[./-]\d+)*(?:[a-zA-Z])?)\s*$", re.I,
)
LANGUAGE = re.compile(r"^(?:Sprache[n]?|Languages?)\s*:\s*(.+)$", re.I)
LANGUAGE_NAMES = {"deutsch": "de", "german": "de", "englisch": "en", "english": "en"}
STOP_WORDS = {
    "de": set("der die das den dem des ein eine einer eines und oder für mit auf ist sind werden wird nach nicht von zu im bei sich müssen muss".split()),
    "en": set("the a an and or is are shall must with of for from in to on this these that their not be by which may where".split()),
}
REFERENCE = re.compile(
    r"^\s*(?:[«»„“\"'‘’]|\[\d+\]|https?://|(?:siehe|vgl|see|references?|quellen|literatur|"
    r"cited|bibliograph\w*|previous|prior|earlier|frühere\w*)\b)", re.I,
)
SECTION_HEADING = re.compile(
    r"^(?:chapter|kapitel|section|abschnitt|appendix|anhang)\s+(?:\d+(?:\.\d+)*|[ivxlcdm]+)\.?$",
    re.I,
)
STANDARD_SECTION = re.compile(
    r"^(?P<number>\d+(?:\.\d+)*)[.)]?\s+"
    r"(?:terms and definitions|definitions|requirements|begriffe(?: und definitionen)?|anforderungen)$", re.I,
)
REFERENCE_HEADING = re.compile(
    r"^(?:(?P<number>\d+(?:\.\d+)*|[ivxlcdm]+)[.)]?\s+)?"
    r"(?:(?P<kind>normative|informative|bibliographic|bibliografische)\s+)?"
    r"(?:references|referenced documents|cited documents|sources|bibliography|works cited|further reading|"
    r"verweisungen|verweise|zitierte dokumente|quellen|literatur(?:verzeichnis)?|quellenverzeichnis)\s*:?\s*$",
    re.I,
)


def evidence(page: int, quote: str) -> dict:
    return {"page": page, "quote": quote}


def title_options(page) -> list[dict]:
    # The first readable page may follow a cover with no text layer.
    lines = list(re.finditer(r"[^\r\n]+(?:\r\n|\r|\n|$)|\r\n|\r|\n", page.text))
    start = next((index for index, line in enumerate(lines) if line[0].strip()), 0)
    options = []
    for index, raw in enumerate(lines[start:start + 8], start):
        line = raw[0].strip()
        label = TITLE_LABEL.fullmatch(line)
        if not label and not ACT_TITLE.match(line):
            continue
        value = label[1] if label else line
        end = raw.end()
        for following in lines[index + 1:index + 3]:
            continuation = following[0].strip()
            if not continuation or ":" in continuation:
                break
            if not (TITLE_CONTINUATION.match(continuation)
                    or (TITLE_CONNECTOR.search(value) and continuation[0].isalpha()
                        and not EDITION.fullmatch(continuation))):
                break
            value += " " + continuation
            end = following.end()
        excerpt = page.text[raw.start():end].strip()
        if ((not label and len(value.split()) < 2) or len(excerpt) > 240 or value.endswith((".", ";", ":"))
                or re.search(r"[„“«»\"§]|\b(?:vom|dated|siehe|see)\s+\d", value, re.I)):
            continue
        options.append({"value": value, "evidence": [evidence(page.number, excerpt.strip())]})
    return options


def language_option(items: dict) -> dict:
    tags = sorted(items)
    return {"value": ", ".join(tags), "evidence": [items[tag] for tag in tags]}


def language_options(pages) -> list[dict]:
    explicit, inferred = [], {}
    for page in pages:
        for raw in page.text.splitlines():
            label = LANGUAGE.fullmatch(raw.strip())
            if not label or len(raw) > 240:
                continue
            names = re.split(r"\s*(?:[/,;]|\bund\b|\band\b)\s*", label[1].casefold())
            tags = {LANGUAGE_NAMES[name] for name in names if name in LANGUAGE_NAMES}
            if tags:
                explicit.append(language_option({
                    tag: evidence(page.number, raw.strip()) | {"tag": tag} for tag in tags
                }))
        # Keep single line breaks from PDF layout, but stop at paragraph breaks.
        for paragraph in re.split(r"\n[ \t]*\n", page.text):
            infer_languages(paragraph, page.number, inferred)
    unique = field(explicit)["options"]
    if len(unique) > 1:
        return unique
    if unique:
        inferred.update({item["tag"]: item for item in unique[0]["evidence"]})
    return [language_option(inferred)] if inferred else []


def infer_languages(paragraph: str, page: int, inferred: dict) -> None:
    if REFERENCE.match(paragraph):
        return
    for match in re.finditer(r"[^.!?]+(?:[.!?]|$)", paragraph):
        excerpt = match[0].strip()
        if not excerpt or REFERENCE.match(excerpt) or re.search(r"https?://|[„“«»\"]", excerpt):
            continue
        # Score a short continuous excerpt of prose, never isolated words.
        words = list(re.finditer(r"[^\W\d_]+", excerpt, re.UNICODE))[:32]
        if len(words) < 16:
            continue
        counts = {tag: [m[0].casefold() for m in words if m[0].casefold() in markers]
                  for tag, markers in STOP_WORDS.items()}
        quote = excerpt[:words[-1].end()]
        for tag, hits in counts.items():
            other = counts["en" if tag == "de" else "de"]
            if len(quote) <= 240 and len(hits) >= 6 and len(set(hits)) >= 4 and len(hits) >= 3 * len(other):
                inferred.setdefault(tag, evidence(page, quote) | {"tag": tag})


def edition_options(pages) -> list[dict]:
    options = []
    for page in pages:
        for raw in page.text.splitlines():
            line = raw.strip()
            match = EDITION.fullmatch(line)
            if match and len(line) <= 120:
                options.append({"value": match["value"], "evidence": [evidence(page.number, line)]})
    return options


def field(options: list[dict]) -> dict:
    unique = {}
    for option in options:
        unique.setdefault(option["value"], option)
    return {"status": ("conflict" if len(unique) > 1 else "suggested" if unique else "unavailable"),
            "options": list(unique.values())}


def document_sections(pages):
    """Yield contiguous document text outside references, retaining page numbers."""
    bibliography = False
    reference = False
    separated = False
    next_standard_section = None
    for page in pages:
        section = []
        # A page break alone does not end a citation. Ignore trailing layout
        # whitespace when looking for a separator between blocks.
        for raw in page.text.rstrip().splitlines(keepends=True):
            line = raw.strip()
            heading = REFERENCE_HEADING.fullmatch(line)
            standard_section = STANDARD_SECTION.fullmatch(line)
            if heading:
                bibliography = True
                next_standard_section = None
                number = heading["number"] or ""
                kind = (heading["kind"] or "").casefold()
                if kind in {"normative", "informative"} and re.fullmatch(r"\d{1,6}(?:\.\d{1,6})*", number):
                    level = number.split(".")
                    level[-1] = str(int(level[-1]) + 1)
                    next_standard_section = ".".join(level)
            elif (separated and SECTION_HEADING.fullmatch(line)) or (
                    standard_section and standard_section["number"] == next_standard_section):
                bibliography = reference = False
                next_standard_section = None
            elif REFERENCE.match(line):
                reference = True
            elif not line:
                reference = False
            if bibliography or reference:
                if section:
                    yield replace(page, text="".join(section))
                    section = []
            else:
                section.append(raw)
            separated = not line
        if section:
            yield replace(page, text="".join(section))


def preview_pdf(content: bytes) -> dict:
    extraction = extract_pdf(content)
    readable = [page for page in extraction.pages if page.text]
    pages = list(document_sections(readable))
    first = pages[0] if pages and pages[0].number == readable[0].number else None
    return {
        "status": extraction.status,
        "message": extraction.error_details,
        "missing_pages": [page.number for page in extraction.pages if not page.text],
        "fields": {
            "title": field(title_options(first) if first else []),
            "languages": field(language_options(pages)),
            "edition_label": field(edition_options(pages)),
        },
    }
