# Metadata of regulatory documents and files

- Status: APPROVED
- Owner: project owner
- Approval authority: project owner
- Supersedes: NONE
- Superseded by: NONE
- Updated: 2026-11-24

## Contract {#summary}

The data dictionary describes an edition of a regulatory document, its associated PDFs, their provenance and processing results. It records fields, types and starter enumerations for a working model that can later be represented in SQL or JSON. Import uses the subset at `spec://common/METADATA#import-minimum`. The scope of the first implementation is defined at `spec://mvp/SEARCH#scope`.

## Key constraints {#constraints}

Unknown information is provided by `spec://common/METADATA#conventions`. The validity status requires its own base according to `spec://common/METADATA#documents`. The claimed territorial coverage is interpreted by the role of communication in `spec://common/METADATA#territories`. The choice of a physical confirmation model for composite keys remains open until the design of SQL by `spec://common/METADATA#evidence`.

## Acceptance criteria {#acceptance}

- [ ] Describe the edition and PDF with minimal information on `spec://common/METADATA#import-minimum`.
- [ ] For initial excerpt with gaps in pagination, distinguish file completeness, physical number, and printed page label. Check `spec://common/METADATA#files` and `spec://common/METADATA#pages`.
- [ ] Using examples of records, check the roles of territories and organizations, a reference to a not yet imported act, a partial launch and confirmation of a separate field according to the criteria of the relevant sections.

## Conventions {#conventions}

**Normative:** Use the following conventions when describing records.

- Field names: `snake_case`.
- Unknown values: `null`.
- Date: `YYYY-MM-DD`.
- Time: ISO 8601 with time zone.
- One document entry describes a specific edition. Related PDFs are stored separately (see `spec://common/METADATA#files`).
- In SQL, lists and relationships are recommended in separate tables; in JSON, arrays are used.
- The enum values below are an initial vocabulary that can be extended.

**Rationale:** Uniform formats allow you to read data before choosing a physical schema.

**Verification:** Verify names and examples of values with a dictionary, check for unknown value and time zone.

**Alternatives:** NONE

**Reconsider when:** You will need to expand the vocabulary or agree on the format of the exchange.

**Traceability:** `docs/document-metadata-schema.md`, General Agreements section.

## Document editions {#documents}

**Normative:** Describe a specific edition with `documents` fields from the table below.

| Technical name | Type | Description |
|---|---|---|
| `document_id` | UUID | Unique identifier of a particular edition. |
| `document_family_id` | UUID | Combines the editions of one document, for example, BauNVO. |
| `title` | string | Full name in the original language. |
| `short_title` | string, nullable | Short name or official abbreviation: HOAI, BauNVO. |
| `document_type` | enum | Type: `act`, `ordinance`, `municipal_bylaw`, `administrative_provision`, `model_provision`, `certification_manual`, `technical_guidance`, `other`. |
| `official_identifier` | string, nullable | The official number or designation of the act, if any. |
| `publication_reference` | string, nullable | A link to an official publication in text form, such as `BGBl. I S. 132`. |
| `edition_label` | string, nullable | Version or release designation: `2025/1`, `1.3`. Stored as a string. |
| `text_as_of_date` | date, nullable | Date as of which the text of the edition is presented. |
| `adopted_on` | date, nullable | Date of acceptance or signing of the document. |
| `published_on` | date, nullable | Date of official publication. |
| `effective_from` | date, nullable | Date of entry into force of this edition, if established. |
| `effective_to` | date, nullable | The last day of validity is inclusive, if set. |
| `validity_status` | enum | `unknown`, `not_yet_effective`, `in_force`, `partially_in_force`, `no_longer_in_force`, `not_applicable`. |
| `validity_checked_at` | datetime, nullable | When the validity status was checked. |
| `validity_notes` | string, nullable | Partial Entry into Force, Transitional Provisions and Other Restrictions |
| `languages` | string[] | BCP 47 language codes, such as `["de"]` or `["en"]`. |
| `summary` | string, nullable | Brief description of the contents. |
| `audience_tags` | string[] | Audience: `architect`, `engineer`, `developer`, `employer`, `certification_body`, etc. |
| `subject_tags` | string[] | Topics: `fire_safety`, `structural_safety`, `planning`, `fees`, `lca`, etc. |
| `scope_notes` | string, nullable | Descriptive scope: types of buildings, works, exceptions. |
| `created_at` | datetime | Time to make the record. |
| `updated_at` | datetime | Time of last recording change. |

`validity_status` should not be automatically calculated from dates only: the absence of `effective_to` does not confirm that the document is valid.

**Rationale:** The title, date of publication and validity status answer different questions about the document.

**Verification:** Compare two editions of the same family, check for separate edition identifiers, a common family identifier, and no inference of action at an open end date.

**Alternatives:** NONE

**Reconsider when:** There will be another way to identify the edition or confirm the status.

**Traceability:** `docs/document-metadata-schema.md`, Document and edition, `spec://common/METADATA#import-minimum`.

## Territory and its role {#territories}

**Normative:** Use the directory of territories and typed links with the edition.

### Directory of `territories`

| Technical name | Type | Description |
|---|---|---|
| `territory_id` | UUID | Internal territory identifier. |
| `name` | string | Name of the territory. |
| `level` | enum | `country`, `state`, `district`, `municipality`, `other`. |
| `parent_territory_id` | UUID, nullable | Parental territory to build a hierarchy. |
| `code_system` | string, nullable | A coding system such as `ISO_3166_2` or `DE_AGS`. |
| `code` | string, nullable | The area code in that system. |

### `document_territories` communications

| Technical name | Type | Description |
|---|---|---|
| `document_id` | UUID | A document related to the territory. |
| `territory_id` | UUID | Territory from the directory. |
| `territory_role` | enum | The role of communication: `jurisdiction`, `intended_coverage`, `referenced`. |
| `coverage_notes` | string, nullable | Exclusions and clarifications of territorial coverage. |

`jurisdiction` denotes the claimed territory, `intended_coverage` denotes the territory for which, for example, a model document is prepared.

**Rationale:** Jurisdiction is important to distinguish from the territory for which the model document has been prepared.

**Verification:** Present the hierarchy of territories and the scope of the model document, retaining the role and scope clauses.

**Alternatives:** NONE

**Reconsider when:** New levels of territory or role will be required to describe coverage.

**Traceability:** `docs/document-metadata-schema.md`, “Territories — territories and document_territories”

## Organizations and their roles {#organizations}

**Normative:** Describe the organization and its role in the two tables below.

### Directory of `organizations`

| Technical name | Type | Description |
|---|---|---|
| `organization_id` | UUID | Organization ID. |
| `name` | string | The full name of the body or organization. |
| `short_name` | string, nullable | An abbreviation, such as DIBt. |
| `website_url` | string, nullable | Official website. |

### `document_organizations` communications

| Technical name | Type | Description |
|---|---|---|
| `document_id` | UUID | Related document. |
| `organization_id` | UUID | Organization from the directory. |
| `organization_role` | enum | `adopting_authority`, `author`, `publisher`. |

The organization on which the PDF is downloaded is better indicated in the source of the download: it may not coincide with the publisher or body that accepted the document.

**Rationale:** The body that adopted the act, the author, the publisher and the download site may vary.

**Verification:** Using the example of a different publisher and download site, check the role of the publisher and the separate origin of the file.

**Alternatives:** NONE

**Reconsider when:** The document will have a participant with a role outside the dictionary.

**Traceability:** `docs/document-metadata-schema.md`, “Organizations — organizations and document_organizations” `spec://common/METADATA#files`.

## Links between documents {#relations}

**Normative:** Represent communication by `document_relations` directional record.

| Technical name | Type | Description |
|---|---|---|
| `relation_id` | UUID | Communication ID. |
| `source_document_id` | UUID | The document from which the communication was sent. |
| `relation_type` | enum | `amends`, `corrects`, `supersedes`, `annex_to`, `adopts`, `references`, `translation_of`. |
| `target_document_id` | UUID, nullable | The target document, if it is already in the database. |
| `target_reference` | string, nullable | Name or official designation of the target, if it is not in the database. |
| `target_locator` | string, nullable | Part affected: article, paragraph, annex. |
| `relation_effective_from` | date, nullable | The start date of the change or replacement. |
| `notes` | string, nullable | Clarification of the nature of the communication. |

For example, the new version of `supersedes` is the previous one. The next version is reversed, no separate field is required for it, at least one of the `target_document_id` and `target_reference` must be filled in.

**Rationale:** The purpose of the correction or translation can be set before the purpose itself appears in the collection.

**Verification:** Check the link to a known identifier, the link to a text-only symbol and the inadmissibility of writing without both values, to replace find the next edition with a reverse query.

**Alternatives:** NONE

**Reconsider when:** There will be new kinds of relationships or requirements for a history of substitutions.

**Traceability:** `docs/document-metadata-schema.md`, "Document Relationships - Document_relations"

## The file and its origin {#files}

**Normative:** Describe a separate PDF with a `document_files` entry.

| Technical name | Type | Description |
|---|---|---|
| `file_id` | UUID | File ID. |
| `document_id` | UUID | The version presented in the file. |
| `original_filename` | string | Original name of the file. |
| `storage_key` | string | The path or key of the file in the internal storage. |
| `mime_type` | string | For example, `application/pdf`. |
| `file_size_bytes` | integer | File size in bytes. |
| `sha256` | string | A checksum of content to verify integrity and search for duplicates. |
| `page_count` | integer | Number of pages of PDF. |
| `content_extent` | enum | `complete`, `excerpt`, `selected_pages`, `unknown`. |
| `original_page_labels` | string, nullable | Original pagination, such as `466, 479, 488`. |
| `content_extent_notes` | string, nullable | Which parts are included or missing? |
| `source_page_url` | string, nullable | URL of the publication page. |
| `download_url` | string, nullable | Direct URL from which the file was received. |
| `source_name` | string, nullable | Site name or repository. |
| `downloaded_at` | datetime, nullable | The actual time of receipt from the source. |
| `imported_at` | datetime | Time to add the file to the system. |

If a single file is obtained from multiple sources, information from `source_*`, `download_url` and `downloaded_at` can be entered in a separate `file_sources` table.

**Rationale:** Files of the same edition may differ bytes, completeness, pagination and source of receipt.

**Verification:** Describe the pagination rupture exposure, check the checksum against the bytes, make sure that the import time and the actual receipt time are distinguishable.

**Alternatives:** NONE

**Reconsider when:** You will need to consider several independent sources of one byte.

**Traceability:** `docs/document-metadata-schema.md`, section "PDF and file origin - document_files" `spec://mvp/SEARCH#original`.

## Physical pages {#pages}

**Normative:** To describe an individual page, use `file_pages`.

| Technical name | Type | Description |
|---|---|---|
| `file_id` | UUID | The file that owns the page. |
| `page_number` | integer | PDF page number starting with 1. |
| `page_label` | string, nullable | The printed page number if different from the PDF number. |
| `text_representation` | enum | `native_text`, `scan_with_text`, `scan_only`, `mixed`, `blank`, `unknown`. |
| `ocr_required` | boolean, nullable | Whether OCR is necessary for the main content of the page; `null` is not defined. |

The combined PDF format and the number of pages requiring OCR can be calculated using `file_pages`. This will correctly handle the Landsberg case: one page scanned and two text pages.

**Rationale:** One PDF can combine scans, text and pages without content.

**Verification:** For a mixed Landsberg sample, indicate the representation of each page and check the summary against page-by-page observations.

**Alternatives:** NONE

**Reconsider when:** You will need to describe parts of a page or other type of presentation.

**Traceability:** `docs/document-metadata-schema.md`, "Pages - file_pages" `spec://mvp/SEARCH#passage`.

## Extraction runs {#runs}

**Normative:** Describe each `extraction_runs` record processing run.

| Technical name | Type | Description |
|---|---|---|
| `extraction_run_id` | UUID | Identifier of a separate extraction start. |
| `file_id` | UUID | File to be processed. |
| `extraction_status` | enum | `pending`, `running`, `succeeded`, `partial`, `failed`. |
| `extractor_name` | string | Name of the extraction tool. |
| `extractor_version` | string | The instrument version. |
| `ocr_engine` | string, nullable | Used OCR engine and its version. |
| `started_at` | datetime | Beginning of processing. |
| `completed_at` | datetime, nullable | Completion of processing. |
| `error_details` | string, nullable | Errors and causes of partial processing. |

**Rationale:** The result depends on the specific file, tool, and startup.

**Verification:** Present complete and partial launches, match the status, tool version, time and error description with the observed result.

**Alternatives:** NONE

**Reconsider when:** Processing states or reproducibility requirements will change.

**Traceability:** `docs/document-metadata-schema.md`, section "Extraction_runs" `spec://mvp/SEARCH#extraction`.

## Evidence for metadata fields {#evidence}

**Normative:** Link the field statement to the essence, source, and state of verification in `metadata_evidence`.

| Technical name | Type | Description |
|---|---|---|
| `evidence_id` | UUID | Confirmation ID. |
| `entity_type` | enum | `document`, `document_relation`, `document_territory`, `document_organization`, `file`. |
| `entity_id` | UUID | The record to which the confirmation relates. |
| `field_name` | string | A validated field, such as `effective_from`. |
| `source_type` | enum | `pdf`, `web_page`, `filename`, `manual`. |
| `source_file_id` | UUID, nullable | PDF, from which the value is taken. |
| `source_page_number` | integer, nullable | Page number PDF. |
| `source_url` | string, nullable | External source of meaning. |
| `source_excerpt` | string, nullable | A short snippet confirming the meaning. |
| `verification_status` | enum | `unverified`, `verified`, `conflicting`. |
| `verified_at` | datetime, nullable | Check time. |
| `notes` | string, nullable | Uncertainty, discrepancies and explanations. |

For SQL-links with compound keys, `entity_id` will require a separate communication record identifier or an adaptation of the confirmation model.

**Rationale:** The verifier needs the origin of the value and a way to mark the discrepancy.

**Verification:** Describe the confirmation from the PDF page and the conflicting value from another source, and trace the field, record, and source of each statement.

**Alternatives:** NONE

**Reconsider when:** A physical SQL schema will be selected and the link to the composite key will need to be addressed.

**Traceability:** `docs/document-metadata-schema.md`, “Metadata Confirmation – Metadata_evidence.”

## Required import fields {#import-minimum}

**Normative:** Import requires the following vocabulary subset.

For the document:

- `document_id`;
- `document_family_id`;
- `title`;
- `document_type`;
- `languages`.

For the file:

- `file_id`;
- `document_id`;
- `original_filename`;
- `storage_key`;
- `mime_type`;
- `file_size_bytes`;
- `sha256`;
- `imported_at`.

The remaining information is filled in as soon as it is established; an unknown source or date must not interfere with the import. The `created_at` and `updated_at` system fields are filled in automatically.

**Rationale:** The absence of optional information should not prevent the preservation of the original.

**Verification:** Verify the card with the two lists below, check the import with unknown source and date, the presence of automatically filled times of creation and change.

**Alternatives:** NONE

**Reconsider when:** A new mandatory field will be required for import.

**Traceability:** `docs/document-metadata-schema.md`, section "Minimum mandatory import fields" `spec://mvp/SEARCH#import`.

## End-to-end invariants {#invariants}

- The editing, its family and specific bytes of the file are traced through the identifiers in `spec://common/METADATA#documents` and `spec://common/METADATA#files`.
- The origin of the PDF and the basis for the field value are separately traced. see `spec://common/METADATA#files` and `spec://common/METADATA#evidence`.

## Semantic changelog {#changelog}

- 2026-11-24 - At the request of the user, the first DRAFT of the `spec://common/METADATA#summary` dictionary from `docs/document-metadata-schema.md` was issued. Previous approved addresses and physical schema verification results are missing. Invalidates: NONE. Review: NONE.
- 2026-11-24 - Project owner approved the entire specification (`spec://common/METADATA#summary`) following a human review, changed from DRAFT to APPROVED. Invalidates: validation of the previous status of DRAFT. Review: NONE.
