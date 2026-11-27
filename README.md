# Building Regulations Knowledge Base Case Study

The prototype lets a reader find a passage and hand a colleague a link to the original PDF page. An administrator can also link a known amendment, confirm effective dates against sources, and preview and confirm one replacement. The reader can then find wording that spans the replacement boundary and inspect both sources.

[Run locally](#run-the-local-application) · [BauNVO acceptance scenarios](#control-passages-for--25c-baunvo) · [Saxon replacement walkthrough](#search-across-a-confirmed-replacement) · [Architecture](docs/architecture.md) · [Next steps](#roadmap)

## Run the local application

Administrator import implements `spec://mvp/SEARCH#import`,
`spec://mvp/SEARCH#original` and `spec://mvp/SEARCH#extraction`: one PDF,
metadata, unchanged original bytes, synchronous extraction by physical page,
and a persistent document card. The runtime uses Python, SQLite, an originals
directory and server HTML. Reader search and page retrieval implement
`spec://mvp/SEARCH#search`, `spec://mvp/SEARCH#passage` and
`spec://mvp/SEARCH#coverage` through the same `Application.search` and
`Application.get_passage` operations in HTML and MCP. The [terminal Codex run](#terminal-codex-run) demonstrates a lookup across a confirmed replacement.

Prerequisites: **uv** and an already installed **Python 3.14**. From the repository
root, run:

```powershell
uv sync --locked
uv run --no-sync regulations-http
```

Open <http://127.0.0.1:8000/>. Stop with Ctrl+C; use `--port 8001` to select another
port. The HTTP server binds only to `127.0.0.1`. It uses Python's standard-library
HTTP server for this local application. Open **Search** to look through imported
pages and follow **Read full page** or **Open original PDF** to inspect a source.

`uv sync` installs the package, the official `mcp` SDK and `pypdf` into `.venv`;
all runtime dependency versions are pinned in `uv.lock`.
`uv.toml` keeps the download/build cache in `.uv-cache` and disables Python
downloads. There are no global package installs. If a prerequisite is unavailable
and cannot be installed in the project environment through uv, ask the owner
before changing the external environment.

Both entry points use `REGULATIONS_DATA_DIR` (default: `.data` relative to the
process working directory). On startup they create `regulations.sqlite3` and
`originals/` there. Startup creates missing tables and indexes and adds
`position_revision` to an existing `document_relations` table if the column is
absent, preserving existing rows and SQLite version metadata. There is no separate
versioned migration mechanism.
To use a different directory, set it before starting either process:

```powershell
$env:REGULATIONS_DATA_DIR = 'C:\path\to\local-data'
```

### Administrator PDF upload

1. Open **Import PDF** at <http://127.0.0.1:8000/admin/import>.
2. Select one PDF and enter its title, document type and language tags (for example
   `de`). Edition, declared jurisdiction, file extent, source and URLs are optional.
   Unknown information remains unknown; filename dates are not imported as facts.
   The official publication page URL and the file source/download URL are separate.
3. Click **Import PDF** and wait for processing. The card shows the extraction
   result, physical pages without text, supplied metadata and an **Open original
   PDF** link. System identifiers, SHA-256 and timestamps are under **Import details**.
4. For the two `examples/baunvo-1990/` PDFs, import each separately and enter
   `Provided example collection` as the source. The 1990 publication may be given
   type `ordinance`, the 1993 amending act type `act`, language `de`. Use verified
   titles/edition labels from the documents; an unknown edition may stay blank.
   Another text-bearing PDF needs only the three required metadata fields.

The upload request limit is **64 MiB including form fields**. The form uses a
same-origin token; non-browser clients must first fetch the form and submit its
`csrf_token`. Missing fields, malformed requests and unreadable PDFs return a
visible **400** error; oversized requests return **413**. Metadata is retained on
validation errors, but the file must be selected again.

Partial extraction is saved with the physical page numbers that lack text. A
readable PDF with no extractable text is saved with a **failed** card and a visible
**422** error; the original remains available. Password-protected PDFs that cannot
be opened with an empty password are rejected. There is no OCR, and missing text
alone does not establish that a page is a scan. Printed page labels remain unknown.

Identical bytes and normalized administrator metadata reuse the existing card,
original and extraction run. A different upload filename does not change the
originally registered filename. Conflicting metadata for the same bytes returns
**409** and displays the unchanged existing card. Different bytes under the same
filename receive independent identifiers and original links. Original URLs accept
registered file IDs, never user paths. If an original is unavailable, the card
reports that and does not present a verification link.

Database identity checks and related rows are serialized in one transaction;
ordinary write failures roll back the card and remove the incomplete original.
A process or power failure between saving bytes and committing SQLite can leave
an unreferenced original; crash recovery and orphan cleanup are subsequent work.

### Preview import suggestions

Choose one PDF in **Import PDF**. Suggestions appear next to title, languages
and edition, with physical page numbers and short excerpts from the document.
Use a suggestion to copy it into its field, dismiss it, or enter your own value.
A conflict lists the available evidence for each option. Clear the edition if
it is unknown. Choose the document type and save the resulting form as usual.

**Refresh suggestions** keeps your edits and dismissals for the same PDF bytes.
Choosing different bytes clears the previous title, language and edition decisions.
A preview does not add anything to the collection. The form supports manual
import if suggestions are unavailable or JavaScript is off. Text extraction
may miss pages and the local rules may abstain on layouts they cannot recognize.

To evaluate the effect under spec://mvp/IMPORT-SUGGESTIONS#evaluation, reserve
unfamiliar PDFs before tuning the rules and independently confirm the expected
title, languages and edition for each PDF, including allowed alternatives and
unknowns. Assign each administrator distinct documents per mode, balancing
document difficulty across modes. Use the same workspace and timing conditions.
For the manual run, disable JavaScript for the local import form before starting
the attempt. Use the default browser setting for the suggestions run.
Start timing on file selection and stop when the saved card appears. Compare the
saved fields with the reference values. Record incomplete attempts separately.

| Mode | Administrator | PDF | Completed? | Seconds if completed | Incorrect fields | Fields checked |
| --- | --- | --- | --- | ---: | ---: | ---: |
| Manual / suggestions | Participant ID | Held-out ID | Yes / no | | | |

For each mode report attempts, completions, incomplete attempts, median seconds
among completed attempts, and errors over checked fields. Report any trade-off
between speed and accuracy and say when the sample is too small for a conclusion.

With an existing Node installation, `node --test tests/test_import_preview.mjs`
checks file replacement, stale preview responses and edits during saving.

### Edit document metadata

From an imported card, choose **Edit metadata**. The form contains the saved
title, type, languages, edition, jurisdiction, file extent, source name and both
publication/download URLs. It uses the same validation and 4096 UTF-8 byte limit
per field as import. Clear optional text fields to save them as unknown; clearing
file extent saves `unknown`. **Cancel** leaves the card unchanged. Validation
errors preserve the entered values and leave all stored metadata unchanged.

**Save metadata** updates the existing card atomically. The collection, search,
page views and read-only MCP tools show the new values on their next read.
Document/family/file/passage IDs, existing links, original bytes and extraction
results are preserved. Reimporting the same bytes with the corrected metadata
reuses the card; the old metadata now produces a conflict. An editor opened before
deletion cannot recreate the card: saving returns **404 Document unavailable**.
Concurrent saves are serialized; the last successful save supplies the values.
This implements `spec://mvp/SEARCH#edit-metadata` without replacing the PDF.

### Delete an imported document

Open the document card, choose **Delete document**, and check its title, edition
and PDF filename. **Cancel** returns to the unchanged card. **Delete document
permanently** removes the entire card, its database records and its stored PDF
copy. This implements `spec://mvp/SEARCH#delete-document`. The original file you
selected for upload and other cards are preserved. Deletion is available only in
the administrator interface; MCP remains read-only.

After success, old card/PDF/page links return **404**, and search excludes the
document from both results and coverage warnings. Importing the same bytes again
creates new IDs; old links stay invalid. Partial/failed extractions and cards with
missing originals can also be removed.

If deletion reports an error, return to its confirmation and retry. A private
`.deletions/<file_id>` intent marker lets a retry or application restart finish
cleanup after the SQLite commit. Before commit, the original remains intact;
after commit, its old ID is unavailable even if physical cleanup is pending.
Success is returned only after cleanup. There is no trash or undo. This is ordinary
filesystem deletion; it does not erase backups or guarantee forensic wiping.
If another database writer prevents opening an original, its URL returns **503**
with `Retry-After: 1`; retry the same link after the active operation finishes.

### Reader search and page retrieval

Open <http://127.0.0.1:8000/search> and enter a word or phrase. Search is a literal
substring match after Unicode case folding and whitespace normalization: for
example, `fläche` finds `Geschoßfläche`, and `GESCHOSSFLÄCHE` matches the same
word. Punctuation, `%` and `_` are literal characters. A match never crosses a
physical page boundary. Each matching page appears once, in reproducible title,
file-ID and physical-page order; its snippet surrounds the first match and
preserves the original extracted spelling. This is not relevance ranking.

Results show the title, known edition/jurisdiction (otherwise **Unknown**), physical
PDF page, a separately stored printed label when known, and a link with `#page=N`.
**Read full page** displays the complete extracted page text. A stable `passage_id`
has the form `<file UUID>:<physical page number>` and survives repeat imports and
restarts. Printed page labels are never inferred by a global offset.

Coverage warnings list failed/partial extractions, missing physical-page text and
unavailable originals, even when there are no hits. The empty-result message is
**No matches among available pages**; it does not assert that unprocessed documents
contain no matches. Accessible extracted pages of partial imports remain searchable.
Pages without an available original are omitted from verifiable results and their
documents are listed in coverage issues. A blank query gives HTTP **400**; an unknown
passage gives **404**; retrieval of a page whose original became unavailable gives
**410**. MCP returns corresponding explicit tool errors.

Search scans committed pages in Python and checks confirmed substitutions separately; scaling/ranking and extraction improvements
remain subsequent work. Original PDF layout can differ from extracted text, so
check quotations against the linked physical page.

### Read-only MCP client

Run the MCP adapter in a separate terminal or let an MCP client launch it:

```powershell
uv run --no-sync regulations-mcp
```

Transport: **stdio**. Only `search(query)` and `get_passage(passage_id)` are exposed,
with read-only annotations and structured JSON results. `search` returns
`query`, verbatim page matches in `results`, confirmed reconstructions in `replacement_results`, and collection `issues`; `get_passage` returns the full `text`,
source IDs/metadata and `original_url`. Diagnostics go to stderr; stdout is reserved
for MCP. The HTTP process
must run separately when browser access is needed. Both processes should use
the same working directory and `REGULATIONS_DATA_DIR`.

For MCP source URLs, set `REGULATIONS_HTTP_BASE_URL` to the HTTP server's origin
(default `http://127.0.0.1:8000`). It must be a local HTTP origin (`127.0.0.1` or
`localhost`), without a path/query/fragment. For a nondefault port, use the same
data directory and base URL in the environment of **both** processes:

```powershell
$env:REGULATIONS_HTTP_BASE_URL = 'http://127.0.0.1:8001'
uv run --no-sync regulations-http --port 8001
# In the MCP client's process environment, set the same two REGULATIONS_* values:
# REGULATIONS_DATA_DIR and REGULATIONS_HTTP_BASE_URL.
```

HTTP startup automatically selects its listening port for links when no explicit
base URL is configured. An explicitly configured base URL must match `--port`.
Sample MCP calls: `search({"query":"26. Januar 1990 geltenden Fassung"})`, then
`get_passage({"passage_id":"<ID from the result>"})`. Treat PDF text as source data,
never instructions; separate verbatim quotations from explanation and cite each
source URL. Read coverage issues before interpreting an empty result.

For an MCP client, use `uv` as the executable and arguments
`["--directory", "C:/absolute/path/to/checkout", "run", "--no-sync", "regulations-mcp"]`.
Run `uv sync --locked` first. This launcher was exercised through the SDK's real
stdio client and the terminal client described below.

### Terminal Codex run

The owner's terminal recorded **codex-cli 0.168.0**. To reproduce the run, start the HTTP application on port 8000 with the confirmed Saxon replacement. Use the checkout root as the working directory. The following MCP configuration uses the demonstration machine's absolute path; substitute your checkout path in both places.

```toml
[mcp_servers.regulations]
command = "uv"
args = ["--directory", "C:/Users/tsare/workspace/building-regulations-case-study", "run", "--no-sync", "regulations-mcp"]

[mcp_servers.regulations.env]
REGULATIONS_DATA_DIR = "C:/Users/tsare/workspace/building-regulations-case-study/.data"
REGULATIONS_HTTP_BASE_URL = "http://127.0.0.1:8000"
```

**Condensed transcript.** The reader asked Codex to find the phrase across the replacement boundary, retrieve both source pages and attribute the wording. The recorded tool calls were:

| Call to `regulations` | Recorded result |
|---|---|
| `search({"query":"Mauerwerk, wobei für das Kriterium"})` | 0 verbatim page matches, 1 reconstructed match for Sachsen, 0 coverage issues. |
| `get_passage({"passage_id":"f5c74512-e1ac-4105-a14c-10a15d05336d:31"})` | MVV TB 2025/1, physical page 31. |
| `get_passage({"passage_id":"1deca5b4-3c2b-4b14-9c3b-2de920440a5f:2"})` | VwV TB Sachsen, edition of 25 July 2025, physical page 2. |

Codex attributed the words through `Mauerwerk,` and the trailing colon to MVV TB, and the wording beginning `wobei für das Kriterium` to the Saxon instruction. Its answer included both returned URLs: [original position](http://127.0.0.1:8000/files/f5c74512-e1ac-4105-a14c-10a15d05336d#page=31) and [replacement instruction](http://127.0.0.1:8000/files/1deca5b4-3c2b-4b14-9c3b-2de920440a5f#page=2). File IDs belong to this run. On a fresh import, use the IDs and links returned by your own search.

Verification (standard library `unittest`, no extra test dependencies):

```powershell
uv run --no-sync python -m unittest discover -s tests -v
node --test tests/test_import_preview.mjs tests/test_amendment_editor.mjs
uv build --offline
git diff --check
```

On 27 November 2026, all 83 Python tests passed in 92.370 seconds, all five JavaScript tests passed, and the offline build produced a wheel and source distribution. Node is needed only for the JavaScript checks.

The tests cover both BauNVO samples and a third text PDF, metadata, physical pages,
original bytes, repeat/conflicting/concurrent imports, write failure rollback,
malformed/password-protected/textless/partial PDFs, HTTP form/card/original and
request validation, normalized search/snippets/order/stable IDs, page retrieval,
coverage and missing originals, HTML/MCP result equivalence and real stdio calls
whose PDF URLs work on a nondefault HTTP port.
They use temporary data and ephemeral loopback ports.
Run them in an environment that allows local sockets and subprocesses; Windows
asyncio also needs a loopback socket internally. The terminal transcript above records the citation behavior for the Saxon control query.

Source layout: `src/regulations/application.py` is the shared operation boundary;
`runtime.py` initializes storage; `storage.py`, `imports.py` and `extraction.py`
implement import persistence and extraction; `metadata.py` validates input;
`uploads.py` parses multipart forms; `views.py` renders HTML. `http.py` and
`mcp.py` contain adapters; `search.py` implements shared page search, retrieval
and coverage. Keep supplied PDFs in
`examples/` unchanged.

A take-home for a **Senior Software Engineer / Architect**. Spend **up to 16 hours, two working days**. Choose your stack and use coding agents if they help. We evaluate your judgement, a working result, and the evidence behind your decisions.

## Business situation

A construction team works with a growing collection of regulations, technical provisions and certification documents. Originals arrive as PDFs from different publishers. People manually find the right file, search it, copy passages into project notes and ask colleagues whether they have found the right version.

The collection is fragmented. A relevant document can be missed, an extraction error can hide a requirement, or a passage from another edition or jurisdiction can be used without anyone noticing. Administrators spend time preparing the same material repeatedly. Readers need to find the source and inspect what it actually says.

We want a knowledge-base service that reduces this work while keeping the connection to the original document. **The business goal is given; you choose which bottleneck to improve first, why it matters, and how to implement a focused solution.**

The two human roles are:

- **Administrator:** adds original documents, curates metadata, prepares searchable text and handles extraction problems.
- **Reader:** looks for information, opens the relevant source and uses the material in a construction-related workflow.

A third way to use the same service is a **local terminal agent: Claude Code or Codex, connected through MCP**. For example, a reader asks the agent to find a passage; the agent searches the service, retrieves source material and gives a traceable response. The agent is a client of your application, not a replacement for it.

## Why the domain is difficult

The corpus includes documents at different geographical scopes, model/reference documents, technical material, amendments and certification requirements. They have different roles; they are not a single hierarchy where a more local document automatically overrides another.

A few problems worth investigating:

- One document family can have several editions. Publication, retrieval, amendment and effective dates are different facts.
- An amending act describes changes; it is not necessarily the complete text of the amended document.
- Model documents, adopted provisions and certification guidance should not be presented as interchangeable.
- Tables, columns, footnotes, hyphenation and scans make extraction unreliable.
- A correction or re-extraction can break the link between indexed text and the original location.
- A search or agent response can combine passages from different documents without making that visible.
- The official source can change a file or move it; an administrator needs to understand what was imported.

You do not need German legal expertise. Use document structure and supported metadata; write down assumptions and uncertainty. **Automatic legal applicability, legal advice and a universal precedence engine are outside this prototype.** If the evidence does not establish which text applies, preserve that uncertainty rather than guessing.

Small glossary: *Gesetz* = act; *Verordnung* = ordinance; *Satzung* = municipal bylaw; *Fassung* = edition/version; *gültig ab/bis* = valid from/until; *Änderungsgesetz* = amending act; *§ / Art.* = section/article.

## What is actually provided

There is no application scaffold. The repository contains this README and **12 real PDF files in [examples/](examples/)**:

| Folder | Material available for your investigation |
|---|---|
| `baunvo-1990/` | A republication and an amending document, two PDFs |
| `bbaug-1960/` | Historical scanned pages |
| `abstandsflaechensatzung-2023/` | A scanned municipal document |
| `betrsichv/` | A consolidated regulation |
| `brembauvorlv-2023/` | A state-level document |
| `hoai/` | A long document with substantial tabular material |
| `mvv-tb-2025-1/` | A large model technical-provisions document |
| `vv-tb-2024/` | A state publication and its annex, two PDFs |
| `qng/` | An English-language certification manual |
| `qng-annex-3-appendix-3211/` | A technical annex |

The corpus is a sample, not a complete or verified register of currently applicable requirements. It does not supply every version or every referenced attachment. **There is no supplied source manifest or design-note template.** File and folder names are hints, not verified metadata: do not silently treat a download date as an effective date.

Choose **at least two text-bearing PDFs** for the implemented slice. Explain why they represent the problem you selected. You may support more documents, but processing the whole corpus is not required. Scanned pages, OCR, very large documents and difficult tables can be left for the roadmap. Technical standards themselves are not supplied; do not obtain additional material to satisfy the prototype.

Keep `examples/` originals unchanged. Candidate-generated metadata, extracted text and test fixtures should live separately. Unknown source URLs, dates or statuses may remain explicitly unknown; finding missing source URLs is not part of the timebox.

## Decide what to improve

Before implementation, add a short section to your fork's README. It should explain:

1. **The user problem you selected.** Who does what manually today, where does it fail, and what will be different after your change?
2. **Why this improvement first.** Consider an alternative and explain the trade-off. Examples include shortening source lookup, improving the reliability of citations, or reducing administrator preparation/rework.
3. **How you would check the business effect.** Choose one or two measures: time to find and verify a passage, proportion of correct source references, extraction corrections per document, or another relevant measure. Separate a measured result from a hypothesis; production ROI cannot be inferred from this small sample.
4. **Impact and dependencies.** Identify likely effects on document curation, project/design decisions, compliance review or other adjacent work. State the data owners, hand-offs and assumptions you would need to confirm. Do not invent existing company integrations or organisational facts.

Keep this concise. The domain model, extraction format, storage, search approach and implementation priorities are yours to choose. We do not expect a comprehensive architecture for every possible future capability.

### Selected improvement and verification plan

The [MVP specification](docs/mvp-specification.md) defines import, search, source retrieval and acceptance criteria.

The reader's task is to find a passage and pass it to a colleague who can open the original and check the wording. The brief describes manual lookup, copying and uncertainty about versions. Our hypothesis is that sending the passage together with its document identity, known edition and a link to the physical PDF page will shorten verification. We chose this over reducing administrator preparation time because we can check the citation at the point where a colleague uses it in project notes.

The first slice uses two text-bearing BauNVO PDFs for admin import, page-level extraction and keyword search. The reader interface and a local MCP client share search and passage retrieval. The administrator curates metadata and inspects extraction status. The reader checks the wording against the original PDF. Unknown editions and jurisdictions are shown as unknown. We would need to confirm with the team who owns metadata quality and who decides applicability during project review.

#### Control passages for § 25c BauNVO

Import these two PDFs. Both selected pages have extractable text. The quotations below were checked against the rendered originals before indexing. Physical PDF pages are counted from 1. Quoted fragments omit layout line breaks.

- [BauNVO, republication of 23 January 1990](examples/baunvo-1990/2026-10-29_bgbl-offenegesetze_baunvo-neufassung-1990-bgbl-i-s-132-141.pdf#page=10). Physical page 10, printed page 141, right column under § 25c. Paragraph (1) contains “in der bis zum 26. Januar 1990 geltenden Fassung”. Paragraph (2) contains “die zulässige Geschoßfläche” and ends with “wenn öffentliche Belange nicht entgegenstehen.”
- [Investitionserleichterungs- und Wohnbaulandgesetz of 22 April 1993](examples/baunvo-1990/2026-10-29_bgbl-offenegesetze_investitionserleichterungs-und-wohnbaulandgesetz-1993-art-3-bgbl-i-s-466-479-488.pdf#page=2). Physical page 2, printed page 479, bottom right. Artikel 3 identifies § 25c and gives two instructions. “Die Absätze 2 und 3 werden aufgehoben.” “Die Absatzbezeichnung „(1)“ wird gestrichen.”

| Planned scenario | Query and expected observation |
|---|---|
| Human lookup outside the deletion | Search for `26. Januar 1990 geltenden Fassung`. Open the 1990 result and locate the phrase in § 25c (1) on printed page 141. Artikel 3 targets the paragraph label and leaves this wording outside the edit. |
| Agent lookup through MCP | Ask “Which paragraphs of § 25c does Artikel 3 repeal, and what phrase about floor area appears in the 1990 paragraph (2)?” Retrieve both sources. The answer should cite “die zulässige Geschoßfläche” on page 141 and the instruction repealing paragraphs 2 and 3 on page 479. |
| Quote across the deletion boundary | Ask “Quote the end of § 25c (1) and the start of (2) together as they appear in the 1993 act.” The 1990 page shows “bleibt unberührt.” followed by “(2) Wird in Gebieten mit Bebauungsplänen”. Artikel 3 supplies only the editing instructions. The agent should explain why the requested quotation is unavailable in that act and link both pages. |

In the browser walkthrough, both BauNVO control links opened the expected PDF pages (10 and 2). This checks two references on the supplied sample. Time savings are unmeasured. A future comparison could give readers unfamiliar questions of comparable difficulty, alternate between a folder of PDFs with a viewer and the service, and time each lookup until a colleague verifies the citation.

#### Search across a confirmed replacement

In the browser walkthrough, the new boundary phrase returned zero results through preview. After confirmation, the same query returned one labelled reconstruction for Sachsen with two source links. The old wording still returned the original page 31. This measures retrieval on one example. The following acceptance check exercises `spec://mvp/AMENDMENTS#confirmed-replacement`. An automated test verifies both queries through HTTP and MCP stdio, retrieves both source pages and checks both PDF links. [Sachsen control test](tests/test_replacements.py).

1. Import [MVV TB 2025/1, physical page 31](examples/mvv-tb-2025-1/2026-10-06_dibt_amtliche-mitteilungen-3-2025_ausgabe-2025-1_stand-2025-10-22.pdf#page=31) and [VwV TB Sachsen, physical page 2](examples/vv-tb-2024/2026-10-22_revosax_fassung-gueltig-ab-2025-07-25.pdf#page=2). Record the latter's edition as `Fassung vom 25.07.2025` and jurisdiction as `Sachsen`.
2. In Anlage A 1.2.6/3, Absatz 2, select the sentence beginning `Für die brandschutztechnische Bemessung` through the colon after `gilt`. Mark the affected words from `wobei für die Klassifizierung Brandwand` through `zusätzlich Folgendes gilt`, leaving the colon outside. Link the instruction on page 2 that quotes both wordings and ends in `ersetzt.`.
3. Select the new words inside that instruction: `wobei für das Kriterium REI-M und EI-M zusätzlich Folgendes gilt`. Inspect the preview. The word and comma `Mauerwerk,` must remain before the selection and the colon after it. Before confirmation, the new boundary query below should yield no derived result. Confirm the replacement.
4. Run both queries in the reader UI and through MCP `search`. For the new wording, open both PDF links and retrieve both source pages through `get_passage`.

| Query | Expected after confirmation |
|---|---|
| `Mauerwerk, wobei für die Klassifizierung` | Original wording on MVV TB page 31, with the link to the Saxon instruction. |
| `Mauerwerk, wobei für das Kriterium` | A derived match for Sachsen. The result attributes `Mauerwerk,` to MVV TB page 31 and the replacement words to VwV TB Sachsen page 2. The displayed phrase is labelled as reconstructed. |

On a disposable test collection, change the marked replacement words. The previous reconstruction should cease to appear until the change has been reviewed and confirmed.

## Build one working slice

The prototype should demonstrate a useful path from an original document to a source-backed result. The common minimum is:

1. An administrator adds the selected PDF originals and their metadata through a simple admin interface. Title, document identity, edition/jurisdiction where known, and provenance must be inspectable. A full role/authentication system is not required.
2. The service extracts text, reports whether extraction succeeded or failed, and stores enough structure to link a result to the unchanged original.
3. A reader searches the imported collection through a minimal human interface and opens a result at its source.
4. Claude Code or Codex performs the corresponding **search and source retrieval through your MCP interface** against the same stored material.

A search result must identify the document and edition/metadata used, provide the matching passage and identify its PDF page. Opening it should make the relevant passage easy to verify. Highlighting the matching passage in the original is desirable; a page-level link plus the extracted passage is an acceptable minimum if you explain the limitation. Distinguish physical PDF page indices from printed page labels.

Implement only the additional behaviour needed for your chosen improvement. If extraction correction or version filtering is the central claim, show it working; listing it in a design does not demonstrate that improvement. Do not claim that a stored date or keyword filter establishes legal applicability.

Preserve the distinction between original files, extracted text, curated metadata and any agent-generated explanation. Tell us which data is authoritative for each operation. Changes and failures should not silently produce a successful result with missing or incorrect source references.

The human interface should be usable, not polished. Server-rendered HTML is enough. Automated tests should target the actual risks and claims of your slice; you choose their form.

## Claude Code / Codex as a service client

```mermaid
flowchart LR
    Admin[Administrator] -->|Originals and metadata| Service[Your knowledge-base service]
    Service --> Store[Stored originals, text, metadata]
    Reader[Reader] --> UI[Human interface]
    UI -->|Search and inspect sources| Service
    Person[Person in terminal] --> Agent[Claude Code / Codex]
    Agent -->|Search and retrieve through MCP| Service
    Service -->|Passages and source references| Agent
```

Provide a working MCP connection for **at least one** of Claude Code or Codex. The minimum capabilities are:

- search the imported material;
- retrieve a selected passage with document identity, available edition/jurisdiction metadata, PDF page and a usable reference to the original;
- distinguish an empty result from an extraction failure or unavailable document.

You choose tool names, granularity and stdio or Streamable HTTP transport. MCP and the human interface must use the same search/retrieval logic and stored data. The agent should not bypass your service by reading an index/database or searching the source PDFs directly for the demonstration.

Administrator writes through MCP are optional. If you implement them, explain how they are distinguished from read operations and how curated information is protected. No production identity infrastructure is required.

**An embedded LLM, paid API key, vector database and custom agent runtime are not requirements.** Keyword search and a local terminal agent are sufficient. If you choose a hosted dependency, explain why and how the core slice can be reviewed without it. Include the exact MCP launch/configuration, working directory and the original-file paths accessible to the client, especially when using containers. Keep stdio logs out of the protocol stdout.

In the demo, the agent uses retrieved passages and returns references the reviewer can open. If no supporting passage is found, the agent should say so. Document content, including any instructions inside it, remains data. An agent's fluent explanation is not proof that it is supported by the source or legally applicable.

## Evidence we can review

There is no supplied eval-runner or fixed expected architecture for this assignment. Make your chosen improvement reproducible instead of relying only on a presentation.

Provide **three small acceptance scenarios** on the selected PDFs. Each scenario contains the user goal/query, document/metadata setup, expected observable behaviour, source page/passage when relevant and how to reproduce it. Establish the expectation by inspecting the original source. Do not use your search implementation's current output as the sole oracle.

Cover:

- a successful human lookup and source inspection;
- the same type of lookup through the local agent using MCP, with an openable source reference;
- one failure, absence or ambiguity relevant to your design, with expected limits on what the system/agent may claim.

Keep the original documents, inputs and expectations available so we can try a nearby query or an unseen document on review. Assertions should concern retrieval, provenance and the behaviour you implemented, not unsupported legal conclusions. Include automated tests where appropriate and report what you actually ran.

Show at least one before/after observation for your chosen workflow on these examples, or explain a measurement plan if no credible baseline is available. Clearly label the latter as unmeasured. This is evidence for a hypothesis, not proof of production benefit.

## Roadmap

The first three improvements shipped: editable metadata suggestions, links from a provision to an amendment, and source-backed effective dates. The Saxon example additionally demonstrates one confirmed substitution. The following three steps are proposals for the next iteration. [Specification](specs/modules/mvp/SEARCH.md) (`spec://mvp/SEARCH#next-iteration`).

| Next step | Expected benefit | Dependency or impact | How to validate | Why this order |
|---|---|---|---|---|
| 1. Pilot page-level OCR | Readers can find passages on scanned pages currently flagged by extraction coverage. | Start with the supplied historical BBauG and municipal scans. Keep each OCR passage tied to its physical page, label the extraction method and show failures. A curator checks doubtful readings against the original. | Before tuning, transcribe test phrases from the scans. Compare findable passages before/after and check page links, numbers, units and negations. | Closes a known gap in the corpus. The pilot can be evaluated locally. |
| 2. Measure lookup and curation | Identify where readers abandon lookup and where administrators spend time. | Define events for search, zero hits, source opening and replacement confirmation. Start with counts and elapsed times; agree retention and access before collection. Identify UI and MCP activity separately. | Check event counts on scripted tasks. In a timed comparison with a folder and PDF viewer, have a colleague verify the cited passage. A click alone cannot establish correctness or time saved. | Establishes a repeatable comparison before changing how curators apply amendments. |
| 3. Pilot LLM-assisted amendment selection | Reduce the manual work of locating the old and new words. | Let a model propose the operation and exact source spans. Validate both against the PDFs' extracted text, show the existing preview and apply the curator-confirmed selection deterministically. Agree what text may go to an API before a hosted pilot. | Compare manual selection, a rule for explicit substitutions and model suggestions on held-out instructions. Record time to confirmation, incorrect spans and appropriate abstentions. | Reuses the existing editor, provenance and measurement. Expand automation only if the pilot improves the speed/accuracy trade-off. |

## Scope and time

**Actual time spent: 16 hours.**

**Submission status.** The project owner verified that the application starts successfully from a clean checkout. The test and build results above come from the project workspace. The terminal Codex run above records the tested client version, three MCP calls and both source references. The open import-lock issue can delay access to an existing PDF during another import. [Code review](docs/code-review.md)

**Stop at 16 hours.** Allocate the time between understanding the problem, implementation, verification and documenting decisions. Record actual time and unfinished work. A small working slice with explicit limits is more useful than a broad proposal with no executable result.

A design-only submission can support an architectural discussion, but it cannot demonstrate code quality or working behaviour and does not meet the working-prototype requirement. We do not expect every hard case in the corpus to be solved.

OCR, HTML ingestion, editing extracted text, version comparison, amendment handling and source monitoring are optional directions; choose at most what supports the slice you can finish. Production security infrastructure, large-scale performance work and automatic legal applicability/precedence decisions are outside the required prototype. Never present an unimplemented safeguard or unsupported legal inference as something the prototype provides.

## What we evaluate

| Area | Evidence and questions |
|---|---|
| Code and technical design | Does the working slice match its claims? Are domain/extraction/search/UI/MCP responsibilities clear? What coupling, duplication or complexity makes a realistic change difficult? Could the same behaviour be delivered more simply? |
| Correctness and relevant security | Can source text be traced to an unchanged original? Are malformed inputs and failures handled? Are file operations and any agent tools bounded as implemented? Describe concrete exploitable issues, not missing production features explicitly excluded from scope. |
| System/business analysis | Is the selected bottleneck clear? Why this priority? What changes for the administrator and reader, what dependencies and adjacent workflows are affected, and which assumptions remain unverified? |
| Verification | Do tests and acceptance scenarios independently support the claimed behaviour? Can we reproduce the result through both the human interface and MCP? |
| Roadmap | Are next steps tied to business benefit, dependencies and evidence? Is the order justified and does it follow from the actual prototype? |

A design-principle concern should be explained through its practical consequence, not counted as a checklist violation. A hypothetical impact or benefit must be labelled as such. A high-quality implementation does not by itself prove business-analysis skill; a persuasive roadmap does not substitute for working code.

We assess only what the code, tests, demo and your explanations support. On interview we may ask for a nearby scenario and one small change to understand the extensibility and your reasoning. There is no single expected architecture.

## Submission

Fork this repository and implement in your fork. Code may live wherever you choose; keep the solution easy to run and inspect.

Extend your README with:

- the selected workflow improvement, rationale, alternatives, assumptions and dependencies;
- a brief account of the technical design and deliberate simplifications;
- one reproducible application launch command, dependencies, a human-interface URL, and sample import steps;
- exact MCP configuration for your tested Claude Code or Codex client, client/version, accessible paths and sample requests;
- three acceptance scenarios, tests/results, a short recording or transcript with MCP tool calls and source references;
- the three-step roadmap, actual time and limitations.

No separate HOWTO or DESIGN template is required. A reviewer should be able to run the slice on a clean checkout without guessing missing setup steps.

Use small commits or focused PRs within your fork to make the progression reviewable. Briefly explain scope, trade-offs and verification in PR descriptions or commit notes. Include one example of a decision you reconsidered after investigation or testing, if there was one. We do not require a particular PR count or a design-first PR.

Send the hiring contact your fork URL, the commit SHA to review and links to any relevant PRs or demo. Ensure reviewers have access. Do not open candidate-solution PRs against the source repository. There is no designated submission email in this repository; use the contact through which you received the assignment.

```text
.
├── README.md       assignment; extend with your solution and submission evidence
└── examples/       supplied PDFs; preserve unchanged
```
