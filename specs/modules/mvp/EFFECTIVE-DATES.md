# Confirmed effective dates of the cited provision

- Status: APPROVED
- Owner: project owner
- Approval authority: project owner
- Supersedes: NONE
- Superseded by: NONE
- Updated: 2026-11-26

## Contract {#summary}

Next to the citation and its edition label, the reader sees the confirmed start and end dates of the tagged snippet. For each date, the affected position and source are available. If the date is unknown, the cause is shown within the available information. This is a detail of the third priority of `spec://mvp/SEARCH#roadmap`.

## Scope and constraints {#constraints}

In this section, the administrator confirms the information manually on the saved PDF. The boundaries of the fragment define the existing link of the amendment according to `spec://mvp/AMENDMENTS#link`. The contract describes the dates for the historical text in a specific edition. Determination of current status and legal applicability, transitional conditions, automatic extraction of dates and construction of the consolidated edition go beyond the cut.

## Acceptance criteria {#acceptance}

For a positive scenario, use a synthetic set with three PDF. The original version of R contains adjacent § 7 (1) and § 7 (2) on the same page. R or a separate PDF S explicitly states that it is the text of § 7 (2) of the edition of R that is valid from March 15, 2020. Act A contains an instruction to repeal all § 7(2) in Article 2 and a separate provision with the exact last day of validity of that text, 30 June 2024. create a link from § 7(2) to the `spec://mvp/AMENDMENTS#curation` instruction.

| Script | Observed results in UI and MCP |
|---|---|
| Confirm both dates § 7 (2) and find the phrase from this paragraph. | Next to the R edition, `2020-03-15` and `2024-06-30` are visible as the last day inclusive. Each date opens its own base page. Links to original text and amendment instructions are also available. |
| Then add a PDF with the date of publication and the general entry into force of the act without a confirmed connection with the termination of § 7 (2). | The beginning is displayed with the base. The ending is unknown. The validity status is not inferred from this. |
| Search for a phrase in the adjacent § 7 (1) on the same page. Also search BauNVO for `26. Januar 1990 geltenden Fassung` when only the marker «(1)» in § 25c (1) is annotated. | Dates for § 7 (2) are absent from § 7 (1). If the date of the marker change was confirmed separately in test data, it does not apply to a phrase from the body of the paragraph. The full-page view shows the date only against the relevant annotated passage. |
| Leave the actual control example § 25c (2) without confirmed dates. | Both dates are unknown in the original citation. Existing references to the amendment and PDF are retained. |
| Add a second confirmed base with a different end date for the same snippet, remove the conflicting confirmation. | First you see the discrepancy and both bases. There's no single end date. Once the confirmation is taken, the remaining date appears, the beginning is saved. |
| Make a single PDF source of the end date unavailable, then return it. Delete the link to which the confirmation is attached. | The original quote remains available. While the source is unavailable, the end date is marked as unverifiable, the link is missing. The return of the PDF restores the mapping. Once the link is deleted, its confirmation disappears from the UI and MCP. |

The positive scenarios use the dates specified in the test fixture. For BauNVO, use the [links and search phrases in the README](../../../README.md#control-passages-for--25c-baunvo).

## Date scope and calendar boundaries {#scope}

**Normative:** A confirmation applies to one boundary, `effective_from` or `effective_to`, and is stored for a specific `relation_id`. Its scope is the affected range in the original text under `spec://mvp/AMENDMENTS#link`. The original page's `passage_id` and both selection offsets identify the range. The output identifies the original edition and provision and includes an excerpt of the affected text. For a provision spanning multiple pages, confirm each relevant annotated passage.

Both boundaries are calendar dates in `YYYY-MM-DD` format under `spec://common/METADATA#conventions`. The start date and last day are inclusive under `spec://common/METADATA#documents`. In the first release, the administrator enters a date that can be established directly from explicit wording in the source for this scope. If the source explicitly says that the specified text ceases to be effective from a calendar date, the preceding day is the last day. Store the source date and the method used to derive the last day. Relative dates and dates subject to unresolved conditions remain unknown.

The date of publication, adoption, issue and date of initiation of the act of amendment are separate information. In particular, `relation_effective_from` on `spec://common/METADATA#relations` does not by itself establish the end of the source text. The general rule in the source can be used only when the confirmed coverage of the specified provision, including the exceptions related to it.

**Rationale:** The same paragraph number is found in different editions, and the instruction can change only part of the position.

**Verification:** Check the same designations in two editions, delete only the designation, calendar boundary with explicit termination from March 1, 2024 and negative example with the date of publication. Expect the last day of `2024-02-29` only in the example with an explicit border.

**Alternatives:** A single validity period for an entire document would extend a partial amendment to neighbouring provisions.

**Reconsider when:** You will need confirmations for provisions without a registered connection or the calculation of conditional and relative terms.

**Traceability:** `spec://mvp/SEARCH#roadmap`, `spec://mvp/AMENDMENTS#link`, `spec://common/METADATA#documents`, `spec://common/METADATA#relations`.

## Administrator confirmation of dates {#evidence}

**Normative:** The administrator opens a selected amendment link from the original edition's record and adds, edits or removes each date confirmation separately. The form shows the original passage and the amendment instruction. To confirm a date, the administrator selects the boundary, enters the source date and marks passages on available, registered PDF pages that together establish the date and its scope. One item of evidence can span multiple pages, such as a separate article on timing and wording that expressly links it to the provision. Links open the originals at their physical pages, and excerpts come from stored text under `spec://mvp/AMENDMENTS#link`. Before saving, the administrator explicitly confirms that they checked both the date and its scope against the originals.

The service checks the validity of the calendar date, the admissibility of calculating the last day, the existence of links and pages, empty allocations and the availability of originals. For the date within the first version, the selected border, the date from the source, the normalized date, the type of border, the set of pages and highlights, the confirmation time are stored. The source reconciliation model follows `spec://common/METADATA#evidence`. Repeating the same record with the same bases does not create a duplicate. Cancellation and error preserve the previous state. Withdrawal of confirmation leaves the correction link available. Confirmations with different dates are allowed to preserve verifiable evidence of discrepancy.

**Rationale:** Even the exact date on the page requires a check with the wording of which text it refers to.

**Verification:** Add a two-page confirmation, open both links, and check excerpts. Check for repeat, cancellation, incorrect calendar date, missed certificate, and source disappearance between viewing the form and sending. Take confirmation and check that the link of the amendment is preserved.

**Alternatives:** A date entered without an excerpt and original is not available for independent verification by the reader.

**Reconsider when:** You will need confirmation from external sources or multiple roles in verification.

**Traceability:** `spec://common/METADATA#evidence`, `spec://mvp/SEARCH#passage`, `spec://mvp/AMENDMENTS#curation`, `src/regulations/amendments.py`, `src/regulations/passages.py`, `src/regulations/views.py`.

## Determining which dates to display {#resolution}

**Normative:** The service considers each boundary of the same source range separately. Equivalent confirmations across several links are combined when their ranges match exactly. Ranges of different lengths stay separate. If multiple scopes cover one quotation, each is shown with its own excerpt. The service does not combine those scopes into a single interval for the quotation.

| Status of the border | Rule. |
|---|---|
| `unknown` | For the range, there are no stored confirmations of this boundary. |
| `confirmed` | All stored confirmations of this boundary agree on one date, and at least one has its full set of evidence pages available. Show the date and the available evidence. |
| `source_unavailable` | Confirmations converge, but no set of bases can be fully discovered. Show the cause without a confirmed date. |
| `conflicting` | Different dates are stored for the same boundary, including when a source for one date is temporarily unavailable. Show the discrepancy and the candidate dates with the availability of their evidence. |

If separately obtained confirmed beginning and last day of one range give an inverted interval, both boundaries of this range are marked as `conflicting` with the explanation of the contradiction. Equal dates are permissible. A separate date or interval does not change `validity_status` by itself and does not infer the action for the current day.

**Rationale:** Changing PDF availability does not allow discrepancies between two recorded evidence; the agreed expiration date of a single fragment cannot be compiled from information about different fragments.

**Verification:** Check only the beginning, two identical dates with different sources, different dates with a temporarily unavailable source, inverted and one-day intervals, when crossing different ranges, make sure that their areas are listed separately.

**Alternatives:** The last date entered could have obscured the remaining conflict of sources.

**Reconsider when:** Rules for priority of sources and resolution of discrepancies will be approved.

**Traceability:** `spec://common/METADATA#documents`, `spec://common/METADATA#evidence`, `spec://mvp/AMENDMENTS#matching`.

## Presentation in the UI and MCP {#presentation}

**Normative:** `search` preserves the pages, snippets and order under `spec://mvp/SEARCH#search`. Alongside the quotation and edition, show dates only for ranges overlapping the occurrence under the matching rules in `spec://mvp/AMENDMENTS#matching`. If a range applies only to another occurrence on the same page, label it separately in the UI and structured response. For partial overlap, label the date with the scope of the change. The full-page view from `get_passage` shows all annotated ranges on that page with their own dates.

Both operations add an `effective_dates` object containing a `scopes` list. An empty list means both dates are unknown for the result. Each scope returns `target_locator`, `affected_excerpt`, `relation_ids` and the `effective_from` and `effective_to` objects. Sort scopes by the start and end of the affected range. In `search`, the Boolean field `applies_to_displayed_match` distinguishes ranges associated with the displayed quotation from ranges associated with other occurrences.

| Field of boundary object | Meaning. |
|---|---|
| `status` | A condition from `spec://mvp/EFFECTIVE-DATES#resolution`. |
| `date` | Normalized date for `confirmed`. In the remaining `null` states. |
| `reason` | For `conflicting`, the value is `dates_disagree` or `inverted_interval`. For all other states, it is `null`. |
| `evidence` | A list of bases. Each has `source_date`, `normalized_date`, `basis` (`stated` or `day_before_cessation`) and `sources` with pages. The page contains `passage_id`, `title`, `page_number`, `excerpt`, `original_available` and `original_url` with `#page=N`. For an unavailable page, the URL is `null`. For `unknown`, the list is empty. |

The UI outputs the beginning and the end in separate lines. When the area for the quoted quote is missing, both dates are shown as unknown, and the areas of other occurrences found are signed separately. When there is a discrepancy or unavailability, the cause and available references for verification are displayed. The names of MCP operations and their arguments are saved. When quoting, the agent opens source pages and reports the boundaries exactly within the confirmation volume of `spec://mvp/SEARCH#agent`.

**Rationale:** The reader should see if the confirmed date refers to the words found, and open the page where it is set.

**Verification:** Match the HTML, `search` and `get_passage` of a real MCP client on positive and negative examples. Add a page with two identical occurrences, of which only the second crosses the dated range. Check the mark of a separate entry, independent URLs and no link for the unavailable original.

**Alternatives:** Showing a date without a provision would give the impression that it applies to the entire page.

**Reconsider when:** The citation unit will change or you will need a separate review of all the dates of the document.

**Traceability:** `spec://mvp/SEARCH#search`, `spec://mvp/SEARCH#passage`, `spec://mvp/SEARCH#agent`, `spec://mvp/AMENDMENTS#presentation`, `src/regulations/search.py`, `src/regulations/mcp.py`, `tests/test_search.py`, `tests/test_amendments.py`.

## Changes and availability of confirmations {#lifecycle}

**Normative:** A confirmation is identified by its link and the actual selected ranges. Editing document metadata updates the labels in results. Changing the boundaries or identity of the original page, affected range or instruction requires the associated dates to be confirmed again. Until then, previous confirmations are excluded from results. Editing a link description or label alone leaves its confirmations in effect.

When a PDF is temporarily unavailable, the confirmation information is stored, and the URL of the missing original is hidden, reopening the same original restores the ability to verify under `spec://mvp/EFFECTIVE-DATES#resolution`. When a confirmed deletion of the link or any card that destroys the link, the dependent confirmations on `spec://mvp/AMENDMENTS#lifecycle` are deleted. If only the individual base card is deleted, its confirmations with lost pages are excluded, the remaining confirmations and the link itself are stored. The new import has new identifiers. In previously created collections, the dates are unknown until the first confirmation.

**Rationale:** The date confirmed for the previous range or lost source shall not be changed to another revision or amendment.

**Verification:** Repeat the positive scenario after the restart. Check to rename the card, move the markup to a neighboring fragment, temporarily unavailable, and restore and delete a separate PDF base if there is a second one. Verify that the source card and independent confirmations are preserved.

**Alternatives:** Binding to a file name or name could shift the dates to a newly downloaded document.

**Reconsider when:** You will need to transfer markup between copies of the edition or store the history of the removed confirmations.

**Traceability:** `spec://mvp/SEARCH#edit-metadata`, `spec://mvp/SEARCH#delete-document`, `spec://mvp/AMENDMENTS#lifecycle`, `src/regulations/amendments.py`, `src/regulations/deletion.py`, `tests/test_deletion.py`.

## End-to-end invariants {#invariants}

- Each output date is traced back to the tagged fragment and available original by `spec://mvp/EFFECTIVE-DATES#evidence` and `spec://mvp/EFFECTIVE-DATES#resolution`.
- The UI and MCP show the same area and degree of confirmation for `spec://mvp/EFFECTIVE-DATES#presentation`.

## Semantic changelog {#changelog}

- 2026-11-26 - at the request of the project owner, the third item `spec://mvp/SEARCH#roadmap` is detailed in DRAFT `spec://mvp/EFFECTIVE-DATES#summary`. Invalidates: NONE. Review: NONE.
- 2026-11-26 - the owner of the project instructed to implement `spec://mvp/EFFECTIVE-DATES#summary` in the reviewed edition of dcd3e52b8998ed1e415676a738e4fdea5ae61ef7. DRAFT → APPROVED. Invalidates: check the former status of DRAFT. Review: NONE.
