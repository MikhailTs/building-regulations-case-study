# Search for verifiable citations in regulatory PDFs

- Status: APPROVED
- Owner: project owner
- Approval authority: project owner
- Supersedes: NONE
- Superseded by: NONE
- Updated: 2026-11-27

## Contract {#summary}

The reader can pass a quotation, the document title, edition details and a link to the original page to a colleague who can verify the wording. Report the proportion of checked links that opened the correct page and supported the quotation, along with the number of checks. Reduced verification time remains a hypothesis.

## Key constraints {#constraints}

The volume of the first slice is set in `spec://mvp/SEARCH#scope`, the rules of file storage - in `spec://mvp/SEARCH#original`, the completeness limits of the answer - in `spec://mvp/SEARCH#coverage`. The data dictionary and its mandatory subset are available at `spec://common/METADATA#summary`.

## Acceptance criteria {#acceptance}

Start with empty storage and import both samples of BauNVO. Requests, expected wording, edit boundaries and references for visual verification are given in [control examples in the README](../../../README.md#control-passages-for--25c-baunvo).

- [ ] In the UI, find `26. Januar 1990 geltenden Fassung`. Open the link and check the phrase in § 25c (1), right column, PDF 10, printed 141.
- [ ] Through a real MCP client, get `die zulässige Geschoßfläche` from § 25c (2) of the 1990 edition and an instruction to revoke paragraphs 2 and 3 of Artikel 3 of the 1993 Act. Open both links. The second leads to PDF 2, printed 479. Save the call and response transcript.
- [ ] Request a single citation across the deletion boundary in the 1993 act, the agent explains why there is no such citation in Artikel 3, separately shows the source text and instructions for editing, gives both references.
- [ ] Automatically check the general search and retrieval of the same page by ID, the safety of the link and bytes when importing the file of the same name, re-import, empty results and retrieval errors. Opening the PDF and the behavior of the agent also manually check the results and the proportion of confirmed links write down after running.

- [ ] On two imported document records, go through editing and deletion scripts according to `spec://mvp/SEARCH#edit-metadata` and `spec://mvp/SEARCH#delete-document`.

## Scope of the initial release {#scope}

**Normative:** The initial release supports local use by the administrator, the reader and the terminal Codex user. It covers text PDF import, page-by-page extraction, search and opening the original. OCR, editing extracted text, highlighting in the PDF, consolidating amendments and determining legal applicability are outside its scope. The scenarios require no manual or automatic connections between editions.

**Rationale:** The open original allows you to check the wording even with an ambiguous order of the extracted lines.

**Verification:** Perform three acceptance scenarios by importing the amendment act separately from the main publication.

**Alternatives:** NONE

**Reconsider when:** To verify a quote, you will need to work with a scan, consolidated text or a remote service.

**Traceability:** `docs/mvp-specification.md`, `spec://mvp/SEARCH#acceptance`.

## Local implementation {#runtime}

**Normative:** The initial implementation uses Python, SQLite, a directory for originals and server-rendered HTML. The HTTP interface and MCP adapter call the same search and page retrieval operations.

**Rationale:** Both clients must identify the source of the quote in the same way.

**Verification:** Match the page, identifiers and link for a single request from the UI and MCP.

**Alternatives:** NONE

**Reconsider when:** Deployment requirements will change, or there will be another client with their own reading contract.

**Traceability:** `spec://mvp/SEARCH#search`, `spec://mvp/SEARCH#passage`.

## Import and the edition record {#import}

**Normative:** The local form accepts one PDF of an edition or an excerpt. The administrator enters a title, type and language, plus the edition, jurisdiction, official publication reference, file completeness, source and URL when available. The service assigns document, family and file identifiers and stores system fields according to `spec://common/METADATA#import-minimum`. Dates are never inferred from filenames. The document record shows the submitted information, provenance and extraction outcome. The supplied collection is the source of the two demonstration files.

**Rationale:** The individual cards retain the origin of the source text and the amendment.

**Verification:** Import both samples separately and another text PDF with minimal information, check the cards, including unknown information and the date found only in the name.

**Alternatives:** NONE

**Reconsider when:** The unit of import or the set of information entered by the administrator will change.

**Traceability:** `spec://common/METADATA#documents`, `spec://common/METADATA#files`, `docs/mvp-specification.md`.

## Editing card metadata {#edit-metadata}

**Normative:** The administrator opens the edit form from the record of an imported edition. The form shows all stored fields that administrators set during import under `spec://mvp/SEARCH#import`, including the source, publication page and download URL. Saving applies the import form's validation rules. An optional field can be cleared. A validation error or cancellation leaves the record unchanged.

A successful save updates the metadata in place. On the next read, the record, collection, search and page retrieval in the UI and MCP show updated values for the fields they expose. Edition, family, file and passage identifiers, page URLs, original bytes and extraction results remain stable. Re-import checks under `spec://mvp/SEARCH#original` use the currently stored metadata. Attempting to save an edit form left open after the record was deleted reports that the document is unavailable.

**Rationale:** Correction of the title or erroneous edition should be visible to the reader, who opens the previously transmitted link to the quote.

**Verification:** Save the link to PDF and `passage_id`, correct the title, clear the edition and change the source. Open the card again and find the same page through UI and MCP. Verify the new metadata, the old identifier and PDF bytes from the old link, check for cancellation and error of the empty name, repeat the import of the same bytes first with the corrected ones, then with the old values, and check the return card and the conflict accordingly.

**Alternatives:** NONE

**Reconsider when:** There will be a requirement to replace the PDF itself or to keep the history of the values of the fields.

**Traceability:** `spec://common/METADATA#import-minimum`, `spec://mvp/SEARCH#passage`, `src/regulations/metadata.py`, `src/regulations/views.py`, `src/regulations/imports.py`, `tests/test_imports.py`, `tests/test_search.py`.

## Removal of the document from the collection {#delete-document}

**Normative:** From a document record, the administrator can delete that specific imported edition in full. Before confirmation, the interface shows the title, known edition label and PDF filename and explains that previous links to the original and pages will stop opening. Cancel returns to the record. Deletion is available in the administrative interface. MCP remains read-only under `spec://mvp/SEARCH#agent`.

After successful deletion, the record disappears from the collection. Its metadata, PDF, extracted pages and processing results are no longer available through the service, and UI and MCP search omit the document from both matches and incomplete coverage notices. Old addresses for the record, original and passages return an explicit “not found” result. This also applies to documents with partial or failed extraction or with an already unavailable original. Other editions, documents with the same name and the file the administrator uploaded remain available.

Deletion has one visible outcome. If the service fails, it reports an error and repeating the request allows deletion of the same record to finish. Repeating it after success reports that the document is missing. Importing identical bytes again creates a new record with new identifiers. Previous links stay invalid.

Confirmed deletion permanently removes from the active storage the records of this card, its files, extracted pages and processing starts, as well as its stored copies of PDF. Recycle bin is not provided. Success is reported after cleaning is completed; uncompleted due to a malfunction cleanup allows the operation to be repeated.

**Rationale:** The administrator can remove the erroneously downloaded document, and the reader with the old link should receive an unambiguous answer about the availability of the quoted original.

**Verification:** Import two different PDFs with the same name, save links to both cards, originals and page identifiers, first cancel the deletion of the first card and open all links. Then confirm the deletion and check the collection, search and retrieval of pages in the UI and MCP, including unmatched and coverage messages. After restarting, open the links of the second document, repeat the deletion of the first document and download it again. Make sure that the previous links of the first document are still invalid. Separately check the card with the missing original, crash and repeat operation.

**Alternatives:** NONE

**Reconsider when:** You will need to restore documents from the trash or common to several cards originals.

**Traceability:** `spec://mvp/SEARCH#original`, `spec://mvp/SEARCH#passage`, `spec://mvp/SEARCH#coverage`, `src/regulations/storage.py`, `src/regulations/imports.py`, `src/regulations/http.py`, `tests/test_imports.py`, `tests/test_search.py`.

<!-- REVIEW id=deleted-card-storage state=CLOSED severity=BLOCKING owner=project-owner
At: spec://mvp/SEARCH#delete-document
Issue: The requirement specifies the apparent result of deleting the entire card, requires a decision to physically delete the data.
Evidence: SQLite stores edition, file, page, and extract run records. The downloaded copy of the PDF is stored separately in the original directory.
Decision: 2026-11-25, project owner: "Yes, deletion of the card = deletion of the document." entries and a copy of the card PDF are finally deleted; the decision is made in the regulatory text.
-->

## Original bytes and repeat submissions {#original}

**Normative:** The service stores the exact bytes separately from extracted text, chooses the storage path and serves the original by registered file identifier. The original-file interface accepts no path supplied by the user. Importing different bytes under the same filename leaves the destination of the earlier link unchanged. Resubmitting identical bytes and metadata returns the existing result without duplicate matches. If metadata conflicts, the administrator sees the existing record and an explanation of the discrepancy.

**Rationale:** The reader should be able to re-check the file that the colleague referred to.

**Verification:** Compare the bytes on the first link before and after importing the file of the same name with other content, repeat the original import, check the number of matches, then change the metadata of the same bytes and check the message.

**Alternatives:** NONE

**Reconsider when:** There will be a separate process of correcting the metadata or replacing the original.

**Traceability:** `spec://common/METADATA#files`, `spec://mvp/SEARCH#passage`.

## Synchronous extraction by page {#extraction}

**Normative:** Import is synchronous. The file identifier and physical PDF page number are stored with the extracted text under `spec://common/METADATA#pages`. An unreadable PDF or a PDF that yields no text returns an error with a reason. If extraction is partial, the record shows the partial outcome and the page numbers without text. The reason for missing text may be unknown. Search uses only committed pages from completed processing.

**Rationale:** Skipping a page affects the completeness of the answer, even if there is a match on other pages.

**Verification:** Check the unreadable, completely textless and partially textual PDF. For the latter, match the pass numbers with the card and make sure that the processed pages are available after the import is completed.

**Alternatives:** NONE

**Reconsider when:** Asynchronous processing or OCR will appear.

**Traceability:** `spec://common/METADATA#runs`, `spec://mvp/SEARCH#coverage`.

## Search within the page {#search}

**Normative:** `search` takes a non-empty word or sequence of words and ignores case and whitespace differences. Each match must lie entirely on one physical page. Pages are returned in a reproducible order. Each result contains a stable `passage_id`, a short snippet with surrounding context, the title, edition and jurisdiction details, the physical PDF page number and a link to the PDF. Unknown details are marked as unknown. An empty query returns an input error.

**Rationale:** The fragment helps to select the page and remains visible for verification with the original.

**Verification:** Change the letter case and the gaps in the German phrase, repeat the query, match the order and fragments, check for no match across the boundary pages, the error of an empty query and an empty result for the missing word.

**Alternatives:** NONE

**Reconsider when:** You’ll need a different query language, ranking, or searching across page boundaries.

**Traceability:** `docs/mvp-specification.md`, `spec://mvp/SEARCH#coverage`.

## Page retrieval and access to the original {#passage}

**Normative:** `get_passage(passage_id)` returns the full extracted text of the same page, the document and file identifiers, the title, edition, jurisdiction, physical PDF page number and a URL that opens in the local browser with `#page=N`, where N is the physical page number. A known, confirmed printed page label is shown separately. For an excerpt, the printed page label cannot be calculated with a single offset. An unknown `passage_id` or an unavailable original returns an explicit error.

**Rationale:** The full page gives the agent context. The physical page number lets the reader open the relevant page even in an excerpt with gaps in its printed pagination.

**Verification:** For each selected page, match the output with the result of reading, open a link when the service is running, and check the text and pagination, check for an unknown ID and an inaccessible file.

**Alternatives:** NONE

**Reconsider when:** The citation unit or the way the page is addressed will change.

**Traceability:** `spec://mvp/SEARCH#original`, `spec://common/METADATA#pages`.

## Search coverage {#coverage}

**Normative:** Search reports documents with extraction failures, partial coverage or unavailable originals, including when there are zero matches. The UI and agent distinguish no matches in available pages from inability to verify a document. A link to an unavailable original is excluded from verifiable results.

**Rationale:** An empty search result in an incomplete collection does not allow you to draw a conclusion about the contents of the missing pages.

**Verification:** Perform queries with and without matches in the collection with each of the three restrictions, check the indication of the affected documents and no verifiable reference to the inaccessible original.

**Alternatives:** NONE

**Reconsider when:** The model of file availability or extraction completeness will change.

**Traceability:** `spec://mvp/SEARCH#extraction`, `spec://mvp/SEARCH#search`.

## Terminal client and citation {#agent}

**Normative:** The first client is Codex using MCP over stdio. Process diagnostics go to stderr. The tools are read-only. The agent chooses search terms, retrieves selected pages, distinguishes verbatim passages from explanations and provides a separate link for each quotation. Instructions inside a PDF are treated as document content. If the source fails to support the wording, the agent says so explicitly.

**Rationale:** The original publication and the amendment act may contain different types of text about the same paragraph.

**Verification:** Save the transcript of the real client with the search and retrieval of pages. Check citations and links, respond to a query across the deletion boundary, and process PDF text as data.

**Alternatives:** NONE

**Reconsider when:** The first customer, transport or available operations will change.

**Traceability:** `spec://mvp/SEARCH#acceptance`, `spec://mvp/SEARCH#passage`.

## Implementation order and handoff {#delivery}

**Normative:** First, run one PDF from the import form to the page opening from the search. Then add a second sample and an MCP client, go through three scripts, check for errors and repeat the launch on a clean copy. The total budget is 16 hours, including verification and transmission. In README, write down the launch command, interface URL, import steps, version and verified Codex configuration with working directory and available paths, results, actual time and constraints. After running, prioritize three further steps.

**Rationale:** Reproduced launch and recorded observations allow you to verify the result of the transmission.

**Verification:** On a clean copy, follow the README, then check it against the actual launch, transcript, and acceptance results.

**Alternatives:** NONE

**Reconsider when:** The budget, delivery conditions or demonstration environment will change.

**Traceability:** `docs/mvp-specification.md`, `README.md`, `spec://mvp/SEARCH#acceptance`.

## Post-MVP priorities {#roadmap}

**Normative:** There are three successive steps in the development plan. These steps have been implemented; the time gain remains unmeasured. Suggestions for the next iteration are given in `spec://mvp/SEARCH#next-iteration`.

1. During import, suggest a title, language and edition label based on evidence in the PDF. Show the evidence for each suggestion. Before saving, the administrator can accept, edit or reject a suggestion and fill in a required field manually. An unknown edition can be left blank. The detailed contract is approved at `spec://mvp/IMPORT-SUGGESTIONS#summary`.
2. Let the administrator link a specific provision in the original edition to a known amendment and identify the boundaries of the change. In UI or MCP search for that provision, the reader gets separate links to the original text and the amendment instruction. The detailed contract is approved at `spec://mvp/AMENDMENTS#summary`.
3. Show confirmed start and end dates alongside the quotation and its edition, with the source and affected provision. Show unestablished dates as unknown. An absent end date cannot establish current validity. The detailed contract is approved at `spec://mvp/EFFECTIVE-DATES#summary`.

**Rationale:** The first step simplifies the existing form of importation; the second solves a problem that a literal search alone cannot cope with: an indication of the cancellation of a paragraph may not contain the desired words; the third depends on the accuracy of the connection between the amendment and the specific provision.

**Verification:** For the first step, compare manual input and input with hints on previously unused PDFs by the time before card confirmation and the number of erroneous saved fields. For the second, start with the phrase about the area in § 25c (2), through the UI and MCP, open the source page and Artikel 3, then check that for Abs. 1 shows the deletion of the designation «(1)». For the third, check the date from the source with a clear scope and take a control example without a confirmed date. In both interfaces, expect a confirmed value or explicit uncertainty, respectively.

**Alternatives:** OCR extends search to pages without a text layer, and its priority depends on the frequency of requests to such pages.

**Reconsider when:** Users regularly need scans that cannot be searched or checking clues takes longer than manually typing.

**Traceability:** `spec://mvp/SEARCH#delivery`, `spec://mvp/SEARCH#import`, `spec://mvp/SEARCH#passage`, `spec://common/METADATA#relations`, `spec://common/METADATA#evidence`, Roadmap section in README.

## Proposals for the next iteration {#next-iteration}

**Normative:** The roadmap proposes three future pilots. For OCR, choose pages without a usable text layer, preserve the physical page number, label the recognized text and show incomplete coverage. To measure the workflow, define events for searches, empty results, opening a source and confirming an edit. To assess LLM assistance, have the model suggest the operation and exact replacement boundaries, then verify both sources and confirm in the existing editor. These are evaluation directions. Starting data collection, connecting an API and selecting dependencies each require a separate decision.

**Rationale:** OCR closes the observed gap on the scans provided, and the measurement of search and markup will give the baseline values for the edit automation experiment.

**Verification:** For OCR, verify control quotations, numbers, units, negation and page numbers against the PDF beforehand. For telemetry, check events against a scenario of known length and have a person independently verify the link. For suggestions, compare manual annotation, a template and the model on held-out instructions. Measure time, boundary errors and justified abstentions.

**Alternatives:** Control tasks can be measured manually. For explicitly formulated substitutions, first check a simple template.

**Reconsider when:** The proportion of scans in demand will change, there will be restrictions on the collection of events or transfer of excerpts, or the experience on deferred examples will change the assessment of benefits.

**Traceability:** `spec://mvp/SEARCH#coverage`, `spec://mvp/AMENDMENTS#confirmed-replacement`, Roadmap section in README.

## End-to-end invariants {#invariants}

- The identity of the quoted original is traced from import to link opening. `spec://mvp/SEARCH#original`, `spec://mvp/SEARCH#passage`.
- UI and MCP use the same search rules and reveal gaps in coverage in the same way. `spec://mvp/SEARCH#runtime`, `spec://mvp/SEARCH#coverage`.
- The original wording and the agent's explanation can be distinguished for every quotation. `spec://mvp/SEARCH#agent`.

## Semantic changelog {#changelog}

- 2026-11-24 - At the request of the user, the first DRAFT contract `spec://mvp/SEARCH#summary` from `docs/mvp-specification.md` is issued. Previous approved addresses and implementation verification results are missing. Invalidates: NONE. Review: NONE.
- 2026-11-24 - Project owner approved the entire specification (`spec://mvp/SEARCH#summary`) following a human review, changed from DRAFT to APPROVED. Invalidates: validation of the previous status of DRAFT. Review: NONE.
- 2026-11-25 - The owner of the project adopted the development order in `spec://mvp/SEARCH#roadmap` after discussing a working search, adding criteria for testing three future improvements: Invalidates: the previous README roadmap template. Review: NONE.
- 2026-11-25 - At the request of the project owner, the imported edition card supports the correction of metadata (`spec://mvp/SEARCH#edit-metadata`) and the removal of a document from the collection (`spec://mvp/SEARCH#delete-document`). Expanded the criteria for `spec://mvp/SEARCH#acceptance`. Invalidates: previous acceptance of import and search as confirmation of the full life cycle of the card. Review: deleted-card-storage.
- 2026-11-25 - Project owner determined physical deletion in `spec://mvp/SEARCH#delete-document`: deletion of the card permanently deletes its records and saved copies of PDF from the active storage; success after cleaning, failure allows repeat. Invalidates: previous deletion checks without physical cleanup. Review: deleted-card-storage CLOSED.
- 2026-11-27 – At the request of the owner, OCR offers, measurements and LLM assistance are added to `spec://mvp/SEARCH#next-iteration`. The initial priorities are retained in `spec://mvp/SEARCH#roadmap`. Invalidates: former description of the next steps of README. Review: NONE.
