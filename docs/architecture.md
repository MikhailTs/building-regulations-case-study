# Building regulations knowledge base architecture

The system stores original PDFs, extracts text by physical page and helps readers find a quotation and link to its source. The local Python application uses server-rendered HTML, SQLite and a separate MCP process. Both read interfaces use the shared `Application.search` and `Application.get_passage` operations.

This implementation guide was updated on November 27, 2026 against the original revision `13ebfe2c6bd9db7c1c87e7ffc1beb40ed31883d3`, including search across a single confirmed replacement. The normative decisions are in `specs/`. The [November 26 code review](code-review.md) describes the version reviewed on that date.

## Purpose and scope

The administrator imports PDFs, edits metadata, annotates links between original provisions and amendment instructions, confirms effective dates for selected passages and deletes documents. For an existing link, the administrator can also select the replacement wording in the instruction, preview the result and explicitly confirm it for search. The reader searches for a literal phrase across original pages and confirmed reconstructions, retrieves the extracted page and opens the corresponding physical PDF page. MCP offers two read-only tools, `search(query)` and `get_passage(passage_id)`.

OCR, semantic search, automatic consolidation of correction chains, and legal applicability definitions are absent. Each validated replacement is applied separately to the original position. Confirmed dates refer to a particular historical fragment and do not, by themselves, establish the current status of the document.

Bases: `spec://mvp/SEARCH#scope`, `spec://mvp/SEARCH#runtime`, `spec://mvp/AMENDMENTS#link`, `spec://mvp/AMENDMENTS#confirmed-replacement`, `spec://mvp/EFFECTIVE-DATES#scope`.

## Components

The diagram shows HTTP and MCP as separate processes. They open the same SQLite database and use the same directory for originals. HTTP handles administrative operations and serves PDFs. MCP calls shared code directly without making HTTP requests. Links in MCP responses open through the HTTP server.

```mermaid
flowchart TB
    browser["Administrator and reader browser"]
    agent["MCP client"]

    subgraph http_process["Regulation-http process"]
        http["http.py – Routes and query checks"]
        html["views.py and date_views.py – HTML"]
        app_http["Application"]
        http --> html
        http --> app_http
    end

    subgraph mcp_process["Regulation-mcp process"]
        mcp["mcp.py - stdio, two reading tools"]
        app_mcp["Application"]
        mcp --> app_mcp
    end

    subgraph shared["Common Python modules in each process"]
        imports["imports.py and metadata.py – Imports and Cards"]
        search["search.py and passages.py Search and Pages"]
        amendments["amendments.py – Links and Ranges"]
        dates["effective_dates.py - Date Confirmation"]
        replacements["replacements.py - Confirmed replacements"]
        deletion["deletion.py – Removal and Recovery"]
        extraction["extraction.py and pypdf - text extraction"]
        suggestions["suggestions.py - Tips to Import"]
        storage["storage.py – SQLite schema and connections"]
        imports --> extraction
        imports --> storage
        imports --> deletion
        search --> amendments
        search --> dates
        search --> replacements
        search --> storage
        amendments --> storage
        dates --> storage
        replacements --> amendments
        replacements --> storage
        deletion --> storage
        suggestions --> extraction
    end

    db[("regulations.sqlite3")]
    originals["originals - PDF bytes"]
    markers[".deletions – markers of unfinished removal"]

    browser -->|"HTTP at 127.0.0.1"| http
    agent -->|"MCP through stdio"| mcp
    app_http --> imports
    app_http --> search
    app_http --> amendments
    app_http --> dates
    app_http --> replacements
    app_http --> deletion
    app_mcp --> search
    http --> suggestions
    storage --> db
    imports --> originals
    search -->|"Availability check"| originals
    deletion --> originals
    deletion --> markers
```

The diagram shows the main script dependencies. `passages.py` is also used by correction markup, date confirmations and substitutions to check pages and generate identifiers and links.

| Component | Liability |
| --- | --- |
| `config.py`, `runtime.py` | Settings, explicit initialization of storage, restoration of unfinished cleaning and creation of `Application`. Import of modules does not create storage by itself. |
| `application.py` | The general facade of operations: The validation of the subject data and the transactions are in the callable modules. |
| `http.py`, `uploads.py` | HTTP routes, request body limitations, multipart and form parsing, Host/Origin/CSRF- verification, error translation into HTTP responses. |
| `views.py`, `date_views.py`, `templates/` | HTML with data shielding, CSS and JavaScript for hints and text highlighting. |
| `imports.py`, `metadata.py`, `extraction.py` | Metadata verification, SHA-256 deduplication, saving bytes and extraction results. |
| `suggestions.py` | Local heuristics for title, language and editorial with excerpts; preview saves nothing. |
| `search.py`, `passages.py` | Literally search the pages and confirmed reconstructions, the identity of the page, checking the availability of the original and enriching the original results with corrections and dates. |
| `amendments.py`, `effective_dates.py` | Range marking, communication with instructions, confirmation of dates, state of discrepancies and reconciliation. |
| `replacements.py` | Selection of new words, preliminary result, explicit confirmation, verification of the version and images of the text, issuance of searchable replacements. |
| `storage.py`, `deletion.py` | SQLite schema, foreign keys, permanent deletion and repeated file cleansing. |
| `mcp.py` | Two reading tools, structured answers, and instructions to the client to reconcile sources. |

## Physical data model

SQLite implements eight tables. `document_family_id` is a field in `documents`, with no separate family table. An import currently creates one document record, one PDF and one extraction run. `languages` is stored as a JSON string. This implementation covers a subset of the dictionary at `spec://common/METADATA#summary`.

```mermaid
erDiagram
    documents ||--o{ document_files : contains
    document_files ||--o{ file_pages : contains
    document_files ||--|| extraction_runs : records
    documents ||--o{ document_relations : source_document
    documents ||--o{ document_relations : target_document
    file_pages ||--o{ document_relations : source_page
    file_pages ||--o{ document_relations : target_page
    document_relations ||--o{ effective_date_confirmations : has
    document_relations ||--o| replacement_selections : selects
    effective_date_confirmations ||--|{ effective_date_sources : supported_by
    file_pages ||--o{ effective_date_sources : supplies

    documents {
        TEXT document_id PK
        TEXT document_family_id
        TEXT title
        TEXT languages
        TEXT edition_label
    }
    document_files {
        TEXT file_id PK
        TEXT document_id FK
        TEXT storage_key UK
        TEXT sha256 UK
        INTEGER page_count
    }
    file_pages {
        TEXT file_id PK,FK
        INTEGER page_number PK
        TEXT text
        TEXT extraction_error
    }
    extraction_runs {
        TEXT extraction_run_id PK
        TEXT file_id FK,UK
        TEXT extraction_status
        TEXT extractor_version
    }
    document_relations {
        TEXT relation_id PK
        TEXT source_document_id FK
        TEXT target_document_id FK
        TEXT source_file_id FK
        INTEGER source_page_number FK
        TEXT target_file_id FK
        INTEGER target_page_number FK
        INTEGER target_start
        INTEGER target_end
        INTEGER affected_start
        INTEGER affected_end
        INTEGER instruction_start
        INTEGER instruction_end
        INTEGER position_revision
    }
    replacement_selections {
        TEXT relation_id PK,FK
        TEXT selection_id
        INTEGER position_revision
        INTEGER replacement_start
        INTEGER replacement_end
        TEXT original_position
        TEXT original_instruction
        INTEGER confirmed
    }
    effective_date_confirmations {
        TEXT confirmation_id PK
        TEXT relation_id FK
        TEXT boundary
        TEXT source_date
        TEXT normalized_date
        TEXT basis
        INTEGER needs_review
    }
    effective_date_sources {
        TEXT confirmation_id PK,FK
        TEXT file_id PK,FK
        INTEGER page_number PK,FK
        INTEGER start_offset PK
        INTEGER end_offset PK
    }
```

The ER diagram lists the key fields. References to pages use the composite key `(file_id, page_number)`. Application operations enforce at least one item of evidence per date confirmation and one PDF per document record. SQL constraints alone do not enforce both requirements.

`replacement_selections` stores no more than one current choice per link: the boundaries of new words on the instruction page, the markup version, source position shots and instructions, selection ID and confirmation feature. The collected search text is computed when read; PDF and `file_pages.text` are not rewritten.

`passage_id` is derived as `<file_id>:<page_number>`. Selections are stored as ranges `[start, end)` in the original Python string, with an inclusive start and exclusive end. JavaScript converts UTF-16 indices and normalized textarea line breaks into these offsets. Repeated phrases can therefore be distinguished by position without searching for the selected wording.

## Import and storage of the original

The form accepts one PDF and requires a title, type and languages. HTTP limits the entire multipart request to 64 MiB and each metadata field to 4096 UTF-8 bytes. `pypdf` extracts text synchronously. The service does not perform OCR.

`imports.import_pdf` normalizes the metadata, computes SHA-256, and opens `BEGIN IMMEDIATE`. Matching the bytes and current metadata returns the existing card; mismatching the metadata gives a conflict. For the new file, text is extracted, the original is written with `fsync`, then the document, file, pages and processing run are saved.

An ordinary failure rolls back SQL changes and removes the newly written original. A crash between file creation and the SQLite commit can leave an orphaned PDF because the filesystem and database share no transaction. Extracting under a write lock also delays opening other PDFs, as the code review describes.

Extraction reports `succeeded`, `partial` or `failed`. Blank pages are stored with their physical page numbers. An empty page alone does not establish whether OCR was used. For a readable PDF with no extractable text, the service retains the original and a record reporting the error.

## Search and page retrieval

```mermaid
sequenceDiagram
    actor Client as Browser or MCP client
    participant Adapter as HTTP or MCP
    participant App as Application
    participant Search as search.py
    participant Replacements as replacements.py
    participant DB as SQLite
    participant Files as originals
    participant HTTP as HTTP PDF server

    Client->>Adapter: search(query)
    Adapter->>App: search(query)
    App->>Search: search(settings, query)
    Search->>DB: BEGIN and card reading
    Search->>Files: Checking the availability of PDF
    Search->>DB: Reading the extracted pages
    Note over Search: casefold, space normalization and substring search
    Search->>DB: Relationship of amendments and bases of dates
    Search->>Replacements: Confirmed versions with available originals
    Replacements->>DB: Elections, communications, versions and pictures of text
    Replacements-->>Search: Reference position and one replacement
    Note over Search: Search in Reconstruction with the Crossing of New Words
    Search-->>Adapter: results, replacement_results and issues
    Adapter-->>Client: HTML or a structured MCP response
    Client->>HTTP: Open the original_url source
    HTTP->>Files: Open a registered PDF
    Files-->>HTTP: Source bytes
    HTTP-->>Client: PDF with a physical page in the URL
```

Search scans pages and eligible confirmed reconstructions in Python. It uses neither full-text search, a vector index nor pagination. It folds case with `casefold`, normalizes runs of whitespace and maps normalized characters back to their original offsets. Original search returns one result per page and builds the excerpt around the first occurrence. It considers every occurrence, including overlapping ones, when selecting amendment links.

Document records, pages and annotations are read from one SQLite snapshot. The service checks whether original files are accessible separately. Documents with missing originals are omitted from matches and reported in `issues`. Partial or failed extraction also appears as a coverage issue, including when there are no matches.

The `search` response includes `query`, the original `results`, the derived `replacement_results` and coverage `issues`. Original results keep their membership and order. A reconstruction appears separately only when a match overlaps replacement wording. A match confined to unchanged context produces no separate result. Each link contributes at most one reconstruction result, centered on the first eligible occurrence. A query can return empty `results` and populated `replacement_results`.

`get_passage` returns the full text of the source page, metadata, corrections and date areas. The derivative does not receive its own `passage_id`: both source pages are requested to be reconciled. The missing page and the inaccessible original give different errors. `original_url` is `http://127.0.0.1:<port>/files/<file_id>#page=N`: HTTP gives the PDF as a whole, and the PDF viewer makes the transition to the page.

## Amendments and effective dates

An amendment link stores the original provision, the affected part within it and the instruction on a page from another document. Search preserves the original text and adds the instruction with a separate link. An empty `amendments` array means there are no registered links for the result.

A date confirmation belongs to a `relation_id` and records whether the boundary is the start or last effective day, the source date, normalized date, derivation method and one or more selections as evidence. The last day is inclusive. If the source explicitly states a cessation date, use the preceding calendar day.

Dates are combined only for exactly the same variable range. Each boundary receives the state of `unknown`, `confirmed`, `source_unavailable` or `conflicting`. When the confirmed interval is inverted, both boundaries become conflicting. `applies_to_displayed_match` is used for other query occurrences on the same page.

Changing a page or annotation boundaries increments `position_revision` and marks previous confirmations as `needs_review`. The form token depends on the link identifier and this version, so an A → B → A change does not make an old form valid again. Editing a description or record title leaves the position revision unchanged.

## Confirmed replacement and text provenance

In the communication card, the `/admin/files/<file_id>/amendments/<relation_id>/replacement` route shows the initial position and the marked instructions. The administrator highlights the exact new words inside the instruction. POST on the same route saves a new or modified selection from `confirmed = 0` and shows the preliminary result: source text to the variable range, new words from the instruction, and source text after the range. A separate POST on `/replacement/confirm` with `selection_id` includes this selection in the search. Both entries pass general HTTP checks of administrative forms and `BEGIN IMMEDIATE` transactions.

`save_selection` checks the link version, boundary and non-empty text, the availability of both PDFs and the presence of extracted text from both pages. Repeating the same current choice saves its identifier and confirmation state. The changed choice receives the new `selection_id` and requires new confirmation; the old confirmation token does not fit even after returning to the old words.

Confirmation and retrieval check `position_revision`, the selection boundaries and the stored text snapshots, `original_position` and `original_instruction`. An annotation change or text mismatch removes the prior reconstruction from search. A new revision requires saving and confirming the selection again. If either PDF is temporarily unavailable, the derived result is excluded. It returns once the files are available again if the revision and snapshots still match. The service reads current metadata for both sources.

Each `replacement_results` element has `kind = confirmed_replacement`, `relation_id`, `target_locator`, `original` and `instruction` page identification, `snippet` and `segments`. The segment has `source` (`original` or `instruction`), the text and offsets of `start_offset`/`end_offset` on the corresponding source page. This allows you to separately check the saved context and the substituted words. The jurisdiction of the amendment is taken from `instruction.jurisdiction`; the original edition is from `original.edition_label`.

HTML tags the result as `Reconstructed match`, highlights the words of the instruction, and shows both pages and PDF. MCP uses the same search answer; its instructions require both pages to be retrieved through `get_passage`, to quote them separately, and to call the composite formulation reconstructed.

The control example in the README links the original MVV TB provision on physical page 31 to the VwV TB Sachsen instruction on page 2. After confirmation, searching for `Mauerwerk, wobei für das Kriterium` finds a reconstruction with two sources because the phrase spans the unchanged context and the new words. Each replacement is built independently from the original provision. Replacements are never chained in this release. See `spec://mvp/AMENDMENTS#confirmed-replacement`.

## Deletion and cleanup recovery

Deletion creates a `.deletions/<file_id>` token on the disk, then deletes the card data in the transaction. Links to pages, date confirmations and substitution choices use cascades; date confirmations referring to the individual base card being deleted are deleted explicitly. Deletion of the link or any of its two cards also deletes its `replacement_selections`. After fixing, the PDF and the token are deleted.

If cleanup does not finish, retrying deletion or running `recover_deletions` at startup completes it. If SQL rolled back and the document record survives, recovery removes the marker and keeps the PDF. Re-importing identical bytes creates new identifiers and leaves old links invalid. Opening an original briefly reserves SQLite write access to coordinate with deletion.

## Launch and operational limitations

The project uses Python 3.14+, `uv`, `uv.lock` and `.venv`. In the verified lockfile, `mcp 2.3.0` and `pypdf 7.1.1` are fixed. HTTP is implemented through `ThreadingHTTPServer` and listens only to `127.0.0.1`. There is no user authentication and division of rights over accounts in the code; the role of the administrator indicates local data change routes.

```powershell
uv sync --locked
uv run --no-sync regulations-http --port 8000
# In a separate process, usually run by an MCP client
uv run --no-sync regulations-mcp
```

`REGULATIONS_DATA_DIR` specifies the general data directory; by default, it is `.data` relative to the working directory of the process. `REGULATIONS_HTTP_BASE_URL` specifies the local origin of the links. For MCP, it must correspond to the HTTP server address; for a non-standard port, it must be configured in the MCP process. HTTP CLI automatically takes into account its `--port` if the origin is not explicitly specified.

At launch, `storage.initialize` creates missing tables and indices, and adds `position_revision` to the old relationship table without a column. This is a local change of circuit at start; there is no separate mechanism for versioned migrations.

Host/Origin- checks and CSRF tokens protect administrative requests. Originals are addressed by registered UUIDs rather than by customer-transmitted routes. PDF MCP text is treated as untrusted data; instructions for separate source citations are given to the client, the execution of which depends on the behavior of the client.

SQLite allows one entry at a time; connections use a 30 second wait timeout. Complete bruising of pages, synchronous extraction, and no shared transaction for SQLite and files set limits on collection growth and disaster recovery.

## Verification and normative sources

Python tests cover import, preservation of originals, deletion and its failures, metadata, literal search, markup, dates, HTTP and real MCP via stdio. `tests/test_replacements.py` further checks selection, preliminary result, explicit confirmation, outdated tokens, source availability, substitution independence and cascading deletion. Its Sachsen control scenario compares source and derivative output through HTTP/MCP, extracted pages, segments and bytes of both PDF. Node tests check the race of clues and the transformation of text highlights; there is no separate automated set of interactions of the entire date editor. Automatic checks do not replace the visual reconciliation of a quote from a PDF and human acceptance.

| The Domain | Canonical address |
| --- | --- |
| Local implementation | `spec://mvp/SEARCH#runtime` |
| Import, original, extraction | `spec://mvp/SEARCH#import`, `spec://mvp/SEARCH#original`, `spec://mvp/SEARCH#extraction` |
| Search, pages, coverage, MCP | `spec://mvp/SEARCH#search`, `spec://mvp/SEARCH#passage`, `spec://mvp/SEARCH#coverage`, `spec://mvp/SEARCH#agent` |
| Metadata | `spec://common/METADATA#summary` |
| Linkages and scope of amendments | `spec://mvp/AMENDMENTS#link`, `spec://mvp/AMENDMENTS#matching`, `spec://mvp/AMENDMENTS#lifecycle` |
| Search for one confirmed replacement | `spec://mvp/AMENDMENTS#confirmed-replacement` |
| Confirmed dates | `spec://mvp/EFFECTIVE-DATES#scope`, `spec://mvp/EFFECTIVE-DATES#evidence`, `spec://mvp/EFFECTIVE-DATES#resolution`, `spec://mvp/EFFECTIVE-DATES#lifecycle` |
