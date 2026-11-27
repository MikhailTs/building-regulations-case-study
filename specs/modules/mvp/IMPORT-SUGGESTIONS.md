# Metadata suggestions during PDF import

- Status: APPROVED
- Owner: project owner
- Approval authority: project owner
- Supersedes: NONE
- Superseded by: NONE
- Updated: 2026-11-25

## Contract {#summary}

The administrator selects the PDF, sees the proposed values next to the snippets from which they can be checked, and saves the card with the values chosen by him. This is a detail of the first priority of `spec://mvp/SEARCH#roadmap`. The hints are available for `title`, `languages` and `edition_label`. The document type and the remaining fields are filled in as valid form.

The step boundary is the local form, the text layer of the selected PDF and the final fields of the existing card. Manual import remains available. History of rejected options, new card fields, OCR, external services and MCP tools are not included in the delivery of this step.

## Acceptance scenarios in the administrator form {#acceptance}

Below are the data for the PDF test and the expected results, which allow you to test the function regardless of the recognition quality in the real collection.

| Script | What should be observed |
|---|---|
| On the cover of sample A printed header «Musterordnung für Bauvorhaben», string «Sprache: Deutsch» and «Ausgabe 2025/1». The file name contains a different date. | A header, `de`, and a string of `2025/1` are proposed. Each prompt shows the physical page 1 and the corresponding source text, and the sample is not in the collection and search until it is saved. |
| For A, adopt the name, manually add languages to `de, en`, reject the edition, select the type, and save. | The card has the original name, both languages and an unknown edition, and the values are the same once the card is reopened. |
| On the cover of sample B, the document is clearly marked as bilingual («Sprachen: Deutsch / Englisch»), with two blocks naming different current editions with no way of distinguishing them. | The languages are proposed as one set of `de, en`. The wording shows the discrepancy and both bases. You can manually type the editing or leave it blank. The remaining fields are available. |
| The excerpt contains the page number, the link to the previous issue and the date of publication, and the title and designation of the own edition are missing. | The title and the edition require manual input or remain empty within the bounds of the mandatory rules, the date and issue from reference to the edition are not substituted. |
| First, look at A, then select B with the same name but different bytes, and then you get a late response for A. | The form refers to B. Values and bases from A do not appear, including those previously accepted. Cancellation before preservation leaves the collection intact. |
| Re-save A with the same final fields through the manual form, then send A with the changed name. | The first one opens an existing card. The second one shows the conflict and the existing card. The collection has one copy of A. |

Further check the errors described in `spec://mvp/IMPORT-SUGGESTIONS#preview` and `spec://mvp/IMPORT-SUGGESTIONS#confirmation`. The effect for the administrator is measured separately by `spec://mvp/IMPORT-SUGGESTIONS#evaluation`.

## Preview of the selected file {#preview}

**Normative:** In the import form, the administrator can request suggestions immediately after selecting one PDF and before entering required fields. Preview uses the selected file's bytes without registering the document, the original or searchable pages. Selecting a different file starts a new preview with empty suggestion fields and no decisions carried over from the previous PDF. Requesting another preview for identical bytes preserves manual edits and rejected suggestions.

If the text is partially available, the prompts are built from the pages you read, and the form indicates the missing physical pages. If there is no text or a matching failure, the form tells the reason within the known and allows you to continue the usual import. Unreadable, password-protected or too large file gets the usual download or read error. The administrator can select another file. Preview and manual path use the current download restrictions.

**Rationale:** Verification of metadata precedes the appearance of a document in the collection. The same name of two files does not indicate the same content.

**Verification:** Through the local form, check the first view, cancellation, replacement of the file during processing and repeated request after manual editing. For a PDF with a scan on page 1 and a text title on page 2, expect a base from page 2 and an indication of the omission of page 1. Separately check the file without text and the corrupted PDF. After each preview, check the list of cards and search results.

**Alternatives:** Creating a permanent card the first time a file is selected would require removing incomplete imports from the collection and search.

**Reconsider when:** There will be a requirement to continue incomplete imports after the form is closed.

**Traceability:** `spec://mvp/SEARCH#import`, `spec://mvp/SEARCH#extraction`, `src/regulations/http.py`, `src/regulations/extraction.py`, `src/regulations/uploads.py`, `tests/test_imports.py`, `tests/test_uploads.py`.

## Evidence for each field {#evidence}

**Normative:** The first release bases suggestions on readable page text. For each suggested value, the form shows the field, value, physical PDF page number starting at 1 and a short verbatim excerpt sufficient to verify it. With multiple languages, show evidence for each tag. A filename, PDF properties without supporting page text, and values in adjacent fields cannot serve as evidence by themselves.

| Field. | When to propose | When to abstain |
|---|---|---|
| Name of name | On the title, or in the title of the act itself, the full title is read in the original language, and you can combine line transfers, keeping words and order. | Only the header, publisher name, section title, file name or title of the cited act are available. |
| Languages | The language is clearly marked or confirmed by a coherent main text: show tags in `spec://common/METADATA#documents`. For the first slice, German and English are required, including jointly, for other languages, manual input is available. | Individual names, a foreign bibliographic reference or a short quote do not establish the language of the document; if there is a lack of text, leave the field for the administrator. |
| Editorial | On the page there is a designation of the version, release or state of this particular document, for example, «Version 1.3» or «Ausgabe 2025/1». Offer a line designation, keeping the original numbering. | The date of publication, signing, downloading or entry into force, as well as the reference to the edition of another document do not in themselves determine the edition. |

The field has three outcomes. In a single base, the form offers a value. In the absence of a base, it shows that there is no clue. In incompatible evidence, it shows variants with exposures and does not choose the preferred one. Repeating the same value on different pages does not create conflict. The result in one field does not prevent you from using hints on other ones.

**Rationale:** The administrator should be able to distinguish the title of the document from the reference in the text and check what the issue number refers to.

**Verification:** In addition to the acceptance table, take two PDFs without an explicit language tag, one with German, one with English main text, check the tag and excerpt from the corresponding text, add a foreign bibliographic link and make sure that the second language does not appear, repeat one version number in the footer and check that there is no false conflict.

**Alternatives:** Guessing by file name or choosing the version with the highest number does not provide a verifiable basis for the value.

**Reconsider when:** Documents from the control sample often lack text bases or require automatic support for additional languages.

**Traceability:** `spec://common/METADATA#documents`, `spec://common/METADATA#pages`, `spec://common/METADATA#evidence`, `src/regulations/extraction.py`, `src/regulations/metadata.py`.

## Administrator decisions and saving {#confirmation}

**Normative:** The suggestion appears next to an editable field. Accepting a suggestion copies the selected value into the field. Editing sets a manual value. Rejecting a suggestion dismisses it while retaining any manually entered value. The administrator can clear or replace a previously accepted value. When evidence conflicts, the administrator can select one option, enter a different value or skip the field. Viewing or refreshing suggestions or pressing the main Save button leaves unselected suggestions unaccepted.

Saving uses the final field values and the existing import validation rules. A title, valid type and at least one valid language tag are required. A blank edition is stored as unknown. On error, the form shows the reason and preserves the input for correction. If the file must be selected again, suggestion decisions carry over only to identical bytes. Repeat and conflict rules under `spec://mvp/SEARCH#original` apply regardless of whether a field was filled by a suggestion or by hand.

**Rationale:** It's up to the administrator to decide which values will become metadata for the document, and its corrections must survive the form recheck.

**Verification:** Leave the mandatory name hint shown unaccepted and send the blank name form, expect field error and no new card, correct the name, send the invalid tag, then correct the tag and save, check the safety of manual values, the ability to skip the edition with the unaccepted prompt and match the card with the final form.

**Alternatives:** Automatic acceptance of all offers while saving hides a missed check of the mandatory field.

**Reconsider when:** There will be an approved requirement to store the history of the administrator’s decisions or show it in the card.

**Traceability:** `spec://mvp/SEARCH#import`, `spec://mvp/SEARCH#original`, `spec://common/METADATA#import-minimum`, `src/regulations/views.py`, `src/regulations/metadata.py`, `src/regulations/imports.py`, `tests/test_imports.py`.

## Comparison with manual input {#evaluation}

**Normative:** To measure the effect, use PDFs that the administrators have not seen and that were held out while tuning the rules. Prepare expected values for the three fields and verify them against the PDFs, including acceptable variants of how a value can be entered and cases with an unknown edition. Compare manual import and import with suggestions under the same conditions. Assign files so that administrators never fill out the same record twice from memory. For each mode, record attempts and completions, elapsed time from file selection to display of the saved record, and how many checked final fields were incorrect. Report incomplete attempts separately. Publish the median time for completed attempts and the number of errors with its denominator for each mode.

**Rationale:** A quick tip can require a long check or increase the number of errors, and time and accuracy are needed together to assess the first priority.

**Verification:** From the records of individual attempts to independently reproduce both indicators for each mode, separately note if the prompts accelerated the input at the cost of errors or the sample is not sufficient for the output.

**Alternatives:** The percentage of prompts received does not show how long it took to check and what errors remained in the saved cards.

**Reconsider when:** The project owner will set a target time, allowable error rate, or other document profile.

**Traceability:** `spec://mvp/SEARCH#roadmap`, Roadmap section in `README.md`.

## End-to-end invariants {#invariants}

When changing a file, the preview state follows the rules of `spec://mvp/IMPORT-SUGGESTIONS#preview`. Each proposed value is checked by `spec://mvp/IMPORT-SUGGESTIONS#evidence`, each saved by `spec://mvp/IMPORT-SUGGESTIONS#confirmation`.

## Semantic changelog {#changelog}

- 2026-11-25 - On behalf of the owner of the project, the first priority `spec://mvp/SEARCH#roadmap` is issued with a separate offer `spec://mvp/IMPORT-SUGGESTIONS#summary` for transfer to development. Original status DRAFT. Invalidates: NONE. Review: NONE.
- 2026-11-25 - the owner of the project approved `spec://mvp/IMPORT-SUGGESTIONS#summary` entirely for transfer to development. Status changed from DRAFT to APPROVED. Invalidates: validation of the former status of DRAFT. Review: NONE.
