# Linking provisions to amendments

- Status: APPROVED
- Owner: project owner
- Approval authority: project owner
- Supersedes: NONE
- Superseded by: NONE
- Updated: 2026-11-27

## Contract {#summary}

The administrator associates the specific provision of the imported edition with the instruction to change it in another imported document. When searching for a position, the reader sees individual references to the source text and instructions, as well as the boundaries of the edits. This is a detail of the second priority of `spec://mvp/SEARCH#roadmap`.

## Scope and constraints {#constraints}

In this link section, the administrator tags the two saved PDF. The output and receipt unit is still defined in `spec://mvp/SEARCH#search` and `spec://mvp/SEARCH#passage`. The link directory describes the known edit instructions. Consolidated text, inference of the current edition, and expiration dates refer to individual tasks.

## Acceptance criteria {#acceptance}

Import the 1990 BauNVO publication and the excerpt from the 1993 Act using the [control examples in the README](../../../README.md#control-passages-for--25c-baunvo). The original provision is on physical PDF page 10, printed page 141. Both Artikel 3 instructions are on physical PDF page 2, printed page 479. The table reproduces the wording in the originals. Quotes and spacing around the marker «(1)» can vary in extracted text. In the annotation form, select the relevant extracted text and verify it against the PDF.

| Script | Observable result |
|---|---|
| From the BauNVO card, keep two links: for § 25c (2), mark the entire paragraph, for § 25c (1) - only the designation «(1)». | Each link points to its verbatim instruction Artikel 3. «Die Absätze 2 und 3 werden aufgehoben.» is used for (2), «Die Absatzbezeichnung „(1)“ wird gestrichen.» is used for (1). Mention (3) in the instruction does not create a link for (3). |
| In the BauNVO card, disclose the connection for § 25c (2), go to the 1993 act and go back to the backlink for § 25c (2). | The source card reveals the description, the text affected and the instruction. The act card shows the individual references for (1) and (2). The link for (2) opens the BauNVO card with the disclosed link for (2). |
| Find `die zulässige Geschoßfläche` in UI and through MCP. | The page appears as a coincidence in the 1990 text, the link indicates the cancellation of § 25c (2), its area intersects with the found phrase, opens both PDFs on the specified pages. |
| Find `26. Januar 1990 geltenden Fassung` in UI and through MCP. | The link is shown for § 25c (1) with only the «(1)» designation edited. The phrase found is outside the marked edit. The cancellation link (2) is not attached to this search result. |
| Open the full source page via UI and `get_passage`. | You can see both links, each signed by its own position, and when you request a quote across the boundary between (1) and (2), the client separately shows the source code and the edit instructions, comparing each source. |
| Make a test PDF with the same word in two positions of the same page, mark only one of them, and also check the request to the third, unmarked position. | The first query has one page and one link to the marked position. The third position has no connection. The lack of connection does not indicate the absence of amendments. |
| Correct the link through the card, restart the service, then make the original correction temporarily unavailable, restore the file and delete the correction card. | After restarting, you see the corrected link. When the original is not available, the original result is saved, the link is marked, there is no working reference to the amendment. Restore returns the link. Deleting the card removes the link from the UI and MCP, the original card remains available. |

## Annotating provisions and instructions {#link}

**Normative:** Each link describes one amendment instruction for one provision in the original edition. The `amends` relationship follows `spec://common/METADATA#relations`. Its source is the amending act and its target is the specific original edition. Search follows the link in reverse, from the original provision to the amendment.

For communication, the administrator specifies:

- A `passage_id` source page, a position designation (e.g., «§ 25c (1)»), a selected snippet of the entire position on that page, and a selection of the variable part within it.
- The `passage_id` correction page, its designation (e.g., «Artikel 3») and the selected wording of the instruction.
- A brief description of the edit in your own words. It is shown separately from the extracts from PDF.

Selections are addressed by offsets in the stored extracted text of the page. The start is inclusive and the end is exclusive. The service validates that the range is non-empty and takes the excerpt from the stored text. Offsets distinguish identical strings at different positions. If the whole provision changes, the affected range and provision range have the same boundaries. If one instruction affects several provisions, create a separate link for each annotated provision. If a provision or affected range continues on another page, annotate each relevant passage separately. Keep adjacent provisions outside the selection.

**Rationale:** The title or page number itself does not distinguish between several positions on the same page and does not show which part of the paragraph is affected.

**Verification:** On two repeating lines, select the second entry and check the saved boundaries, reject the empty selection, exit from the page and the changeable fragment outside the marked position.

**Alternatives:** The link only between the card documents gives a reference to the act, but does not indicate the affected provision.

**Reconsider when:** You will need to mark several non-contiguous fragments with a single entry or link positions without available extracted text.

**Traceability:** `spec://common/METADATA#relations`, `spec://common/METADATA#pages`, `spec://mvp/SEARCH#passage`, `src/regulations/storage.py`, `src/regulations/search.py`.

## Managing amendment links {#curation}

**Normative:** The original edition's record lists links and lets the administrator create, edit or delete one link at a time. When creating or editing a link, the administrator selects pages from two previously imported documents, sees their text and can open both originals. Both pages must belong to the stated documents and have available text and originals before saving. Self-links and links to deleted records are rejected. Cancellation or validation failure leaves the saved list unchanged. A successful save immediately makes the link available to readers.

In the original version card for each communication, you can disclose the description of the amendment, the extract of the affected text and the extract of the instruction, and go to the act card. In the act card for each registered communication, a backlink is available. It opens the modified version card and immediately reveals the selected link.

Re-saving the same pair of highlights with the same markings and description returns the existing link. If the marked ranges of position, edits and instructions match, and the signatures or description diverge, the form points to the existing record and suggests opening it for correction. Deleting the link removes the markup itself, so both cards and their normal search results remain available.

**Rationale:** The administrator should be able to correct the marked boundary and remove the erroneous link. Re-sending the form should not create a duplicate. Bilateral navigation helps to verify the selected position and instructions in the context of both cards.

**Verification:** Verify the creation, repetition, conflict, editing, cancellation and deletion of one link if there is a second one. Between opening the form and saving, delete the correction card from another tab. Expect form error and no new connection. Follow the route between the cards from `spec://mvp/AMENDMENTS#acceptance` and run the `test_card_amendment_details_and_reverse_links_follow_current_relations` HTTP test.

**Alternatives:** NONE

**Reconsider when:** A separate approval by a second employee or import of a set of connections will be required.

**Traceability:** `spec://mvp/AMENDMENTS#link`, `spec://mvp/SEARCH#agent`, `src/regulations/amendments.py`, `src/regulations/views.py`, `src/regulations/http.py`, `tests/test_imports.py`, `tests/test_amendments.py`.

## Association with search matches {#matching}

**Normative:** `search` returns the same pages in the same order as literal search under `spec://mvp/SEARCH#search`. A page result includes links for provisions whose selections overlap at least one occurrence of the query. Link selection considers all occurrences under the existing case and whitespace rules, including repeated and overlapping occurrences. Match boundaries map back to offsets in the original extracted text. Each link contributes its instruction once. The amendment page is a separate match when its own text matches the query.

For each added connection, indicate whether at least one of the inserts in this position intersects with its variable part. If there is no intersection, show that the instruction refers to another fragment of this position. For `get_passage`, show all links of the marked positions of the requested page, including links beyond the previously found phrase. The order of links is reproduced: at the beginning of the original position, then at the beginning of the marked edit, then on the stable communication identifier.

**Rationale:** Searching for a phrase about the area should lead to a cancellation instruction, even if it does not contain the words of the query; a search in the next paragraph should show its own connection and editing boundary.

**Verification:** Check for one and more query repeats, including after case folding and spaces; add entry ending in front of the affected area and entry with one common character; make sure that only the second crosses the edit; check to maintain the number, order and identifiers of the results.

**Alternatives:** Showing all the links of the page next to each match ascribes to it edits of neighboring positions.

**Reconsider when:** The search unit will be an independent position or there will be a search for the designation of the position without a literal coincidence.

**Traceability:** `spec://mvp/SEARCH#search`, `spec://mvp/SEARCH#passage`, `src/regulations/search.py`, `tests/test_search.py`.

## Two links in UI and MCP {#presentation}

**Normative:** Search results and the full-page view show known amendments for matching links. Each entry shows the original provision label, an excerpt of the affected text, the description, the title and known edition of the amending act, and the instruction label and verbatim excerpt. The provision link opens the original PDF. The instruction link opens the amendment PDF. Both use physical page numbers under `spec://mvp/SEARCH#passage`.

The structured MCP response adds a `amendments` array to each `search.results` element and to the result of `get_passage`. Empty array means no recorded connections for this result. Existing fields and operation arguments are stored.

| Recording field | Contents |
|---|---|
| `relation_id` | Stable link ID. |
| `target_locator`, `target_excerpt`, `affected_excerpt` | The position designation, the excerpt of the position on this page and the excerpt of the changeable part. The original `original_url` is taken from the result of the page. |
| `description` | Administrator's explanation. |
| `instruction` | Page identification by `spec://mvp/SEARCH#passage` and fields `locator`, `excerpt`, `original_available`. In the unavailable original `original_url` has the value `null`. |
| `match_overlaps_change` | Boolean value from `spec://mvp/AMENDMENTS#matching`. Present in `search`. |

UI and MCP receive the same connections, edit area and availability status. The UI edit signature follows the value of `match_overlaps_change`.

When answering a question, the agent requests pages from both available sources before quoting `spec://mvp/SEARCH#agent`. It shows the extracted fragments of the original position and instructions separately, with appropriate links for visual reconciliation. If the exact spelling in the original cannot be established from the extracted text, the agent indicates that a PDF reconciliation is required. When the source is not available, it tells you which part of the answer cannot be verified.

**Rationale:** Two signed links give the reader the opportunity to independently verify the norm and the wording of the change. Separate markup data allows the client to explain the area of editing.

**Verification:** Verify the UI and structured response of the real MCP client for both check phrases and the full page, including both link goals.

**Alternatives:** A separate tool for finding corrections would require an additional query for each match and would not show the link already in the search results.

**Reconsider when:** The number of links per page will increase so much that they will need a separate download.

**Traceability:** `spec://mvp/SEARCH#agent`, `spec://mvp/SEARCH#coverage`, `src/regulations/mcp.py`, `src/regulations/views.py`, `tests/test_search.py`.

## Availability and lifecycle of amendment links {#lifecycle}

**Normative:** Editing document metadata keeps links associated by identifier and displays current titles and editions. When an original amendment PDF is temporarily unavailable, the linked original result stays available. The reader interface and MCP mark the amendment instruction as unverifiable and omit its URL. Restoring the same amendment PDF lets the reader verify the instruction again. The general coverage rules in `spec://mvp/SEARCH#coverage` apply. If the PDF containing the original provision is unavailable, the usual search and page retrieval rules apply to it.

Confirmed deletion of either of the two cards involves deleting dependent link records in the same visible result on `spec://mvp/SEARCH#delete-document`. Deletion shows the administrator if the link is deleted along with the document. If the communication record fails or deletion, the interface reports an error and allows a repeat, and the reader does not receive a link to the deleted document. The new import receives its identifiers and requires a new markup.

**Rationale:** Renaming a document does not change the source of the markup. The link to the missing original must be distinguished from the working link and the deleted entry.

**Verification:** Check the renaming of both cards, the temporary disappearance and return of the PDF, the deletion of each side of the communication, the recovery after the failure and the re-import, verify that the surviving card and its independent links are available.

**Alternatives:** Binding by name or file name can transfer editing to another edition after editing or re-uploading.

**Reconsider when:** Recover deleted documents or support multiple files with the same content in different cards.

**Traceability:** `spec://mvp/SEARCH#edit-metadata`, `spec://mvp/SEARCH#delete-document`, `spec://mvp/SEARCH#original`, `src/regulations/deletion.py`, `tests/test_deletion.py`.

## Searching a provision with one confirmed replacement {#confirmed-replacement}

**Normative:** For an existing link, the administrator can select the exact replacement wording within the annotated instruction. The service shows the original provision and previews one replacement by joining the text before the affected range, the selected replacement wording and the text after the range. Search includes the reconstruction only after explicit confirmation. Before applying it, the service checks the edition, boundaries and that the selected source wording still matches the confirmed passage. Changing any confirmed selection requires confirmation again.

The UI and MCP search the reconstruction with the same normalization as the original page. A match across the replacement boundary returns reconstructed text with the original edition and the amendment's scope, which is Sachsen in the control example. The unchanged parts of the provision come from the original page and the replacement words come from the instruction page. Each link opens at the corresponding physical page. Original matches remain available, and requesting the original page returns its extracted text. If a verifiable source is unavailable, the reconstruction is excluded from verifiable results. Each confirmed replacement applies independently to its own original range. Chaining amendments and determining the current edition remain separate tasks.

**Rationale:** In the Saxon example, no PDF contains a combination of the original word in front of the boundary and the new wording after it, and the stored link allows you to collect the search variant and explain the origin of each part.

**Verification:** Execute the «Search across a confirmed replacement» script in README via web and MCP. Check source and derivative output, both pages, no derivative result before confirmation and after change of allocation.

**Alternatives:** Exact selection and deterministic substitution suffice for this operation. Templates or LLMs may suggest selections if manual preparation becomes a bottleneck.

**Reconsider when:** You will need to search for the result of several consecutive edits of one position or process the insert without replaceable text.

**Traceability:** `spec://mvp/AMENDMENTS#link`, `spec://mvp/AMENDMENTS#matching`, `spec://mvp/SEARCH#search`, `spec://mvp/SEARCH#passage`, `src/regulations/replacements.py`, `src/regulations/search.py`, `src/regulations/views.py`, `src/regulations/http.py`, `src/regulations/mcp.py`, `tests/test_replacements.py`.

## End-to-end invariants {#invariants}

- The starting position and the instruction are checked against different originals. The address is defined in `spec://mvp/AMENDMENTS#link`.
- Communication retains the boundary of change and refers to a specific edition, the output takes into account its area by `spec://mvp/AMENDMENTS#matching`.
- Deletion of the card and unavailability of its file give different results for `spec://mvp/AMENDMENTS#lifecycle`.

## Semantic changelog {#changelog}

- 2026-11-25 - At the request of the project owner, the second item `spec://mvp/SEARCH#roadmap` is detailed in DRAFT `spec://mvp/AMENDMENTS#summary`. The previous approved behavior continues. Invalidates: NONE. Review: NONE.
- 2026-11-25 - The owner of the project approved `spec://mvp/AMENDMENTS#summary` for transfer to development. DRAFT → APPROVED. Invalidates: validation of the former status of DRAFT. Review: NONE.
- 2026-11-26 - Project owner agreed to clarify `spec://mvp/AMENDMENTS#curation` and `spec://mvp/AMENDMENTS#acceptance`. List and operations with links are supplemented by viewing details and switching in both directions to specific communication based on the results of manual acceptance. Invalidates: previous checks of card navigation on these anchors. Review: amendments-card-navigation (CLOSED).
- 2026-11-27 - The project owner agreed on a limited solution in `spec://mvp/AMENDMENTS#confirmed-replacement`: a single derivative search option contract added. Invalidates: NONE for the original search; the previous zero SERP validation serves as the initial observation for the new scenario. Review: NONE.
