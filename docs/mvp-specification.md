# MVP specification for finding verifiable quotations

Readiness criterion for the reader: they can give a colleague a fragment, a document title, edition information, and a link where a colleague will open the original page and check the wording. We measure the proportion of links that lead to the correct page and confirm the quote, indicating the number of checks. The reduction in verification time remains a hypothesis.

## Usage scenario

1. The administrator opens the local import page, selects a PDF, enters metadata, and submits a form. The document record shows the input, the origin of the file, and the outcome of the extraction of the text. To demonstrate, it separately imports the 1990 BauNVO publication and an extract from the 1993 law. The same form takes another text PDF.
2. The reader enters a German phrase or word. For each match, he sees a fragment with a context, the title of the document, the edition and jurisdiction, if known, and the physical page of PDF. The link opens the saved original on this page. Since the backlight in the PDF is outside the MVP, the fragment remains available for visual reconciliation.
3. The user of the terminal Codex asks a question, the agent picks up search words, gets matches through MCP, queries the text of the selected pages and provides a separate link for each quote, and the user can open links in the browser on the same machine when the service is running.

## Data and imports

Use the fields in the [working metadata schema](document-metadata-schema.md). The MVP imports one file for a specific edition or excerpt. An amendment has its own document record. These scenarios require no manual or automatic links between editions.

| Information | What we save and who makes the difference |
|---|---|
| Description of the document | The administrator specifies the name, type and language, if available, the edition, jurisdiction, reference to the official publication and completeness of the file. Unknown values are allowed. No dates from the file name are substituted. |
| Identity and origin | The service assigns document, family and file identifiers, stores the original name, content type, size, SHA-256, internal key and import time. The administrator can specify the source and URL. For samples, the source is the provided collection. |
| Original | The service stores an exact copy of the downloaded bytes separately from the extracted text. The storage path is formed by the service. The link identifies the specific file, so the subsequent import of the eponymous PDF does not change the purpose of the previous link. |
| Page text | The service stores the text, file identifier and physical page number starting at 1. A confirmed printed page number is shown separately. For excerpts, a single offset cannot determine the printed number. |

Import synchronous. Unreadable PDF or lack of retrievable text in the entire file gives an error with the cause. If the text is received only from part of the pages, the card shows a partial result and page numbers without text. This retrieval observation, the cause may not be known; only the fixed pages of the completed processing are available to search; resending the same bytes with the same metadata returns the existing result without duplication of matches; in a metadata conflict, the administrator sees the existing card and the discrepancy message.

## Search and source retrieval

The initial implementation uses a local Python service, SQLite, a directory for originals and server-rendered HTML. The HTTP interface and MCP adapter call the same search and retrieval operations. Both use the physical page as their unit. Search returns a short snippet around the match, and source retrieval returns the page's full extracted text. This lets the agent read § 25c in context on a two-column page and lets the reader check line order against the PDF.

| Operation. | Entrance | Observable result |
|---|---|---|
| `search` | A non-empty word or sequence of words | Searches within a single page and ignores case and whitespace differences. Returns matching pages in a reproducible order. Each result has a `passage_id`, snippet, metadata and PDF link. An empty query returns an input error. |
| `get_passage` | A stable `passage_id` from a search result | Returns the same page's text, document and file identifiers, title, edition, jurisdiction, physical page number, known printed page label and a URL with `#page=N`. An unknown identifier or unavailable original returns an explicit error. |

Search reports documents with a retrieval error, incomplete coverage or inaccessible original, including at zero matches. The reader and the agent must distinguish between “nothing found among the available pages” and “the document failed to verify.” The link to an inaccessible file is not issued as a verifiable result. The original is given by a registered identifier. The user path to the file is not transmitted to the service.

For the first client, we use Codex and MCP via stdio. The process is diagnosed in stderr. The tools are readable. Instructions inside a PDF are processed as the contents of a document. The agent separates the verbatim fragment from its explanation and reports when sources do not confirm the requested wording. Consolidation of amendments, determination of legal applicability, OCR and editing of the extracted text remain outside the first slice.

## Acceptance criteria

Exact queries, snippets, edit boundaries and links to source pages are recorded in [control examples in the README](../README.md#control-passages-for--25c-baunvo). Checks are performed after importing both samples into empty storage.

1. Through the UI, find the phrase from § 25c (1). Check the result with the right column of the PDF 10 page, printed 141.
2. Through the real MCP client, get the area phrase from § 25c (2) and the cancellation of paragraphs from Artikel 3. Open both links. The second one should lead to PDF 2 page, printed 479. Save the transcript of calls and responses.
3. Ask an agent to bring a quotation across the deletion boundary under the 1993 Act to verify that the answer explains the lack of such a quotation in Artikel 3 and shows separately the source text and correction instructions.

Automatic checks cover general search and retrieval of the same page by identifier, immutability of links and bytes when importing the file of the same name, re-import, empty results and retrieval errors. Opening a PDF on the desired page and the behavior of the terminal agent is also manually checked. Results are recorded after launch.

## Implementation and delivery

First, run one PDF from the import form to opening a page from the search, then add a second sample and an MCP client, go through three scripts, check for error handling, and run again on a clean repository copy. Within a total of 16 hours, leave time to check and transmit the result. In README, write down the start command, interface URL, import steps, version and verified configuration of Codex with working directory and available paths, check results, actual time and limitations. Three further steps to prioritize after running MVP.
