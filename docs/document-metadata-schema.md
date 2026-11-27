# Metadata of normative documents

A working diagram for subsequent implementation in SQL or JSON.

## Conventions

- Field names: `snake_case`.
- Unknown values: `null`.
- Date: `YYYY-MM-DD`.
- Time: ISO 8601 with time zone.
- One document entry describes a specific edition. Related PDFs are stored separately.
- In SQL, lists and relationships are recommended in separate tables; in JSON, arrays are used.
- The enum values below are an initial vocabulary that can be extended.

## Document and edition - `documents`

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

## Territories: `territories` and `document_territories`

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

## Organizations: `organizations` and `document_organizations`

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

## Links of documents - `document_relations`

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

## PDFs and file provenance - `document_files`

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

## Pages - `file_pages`

| Technical name | Type | Description |
|---|---|---|
| `file_id` | UUID | The file that owns the page. |
| `page_number` | integer | PDF page number starting with 1. |
| `page_label` | string, nullable | The printed page number if different from the PDF number. |
| `text_representation` | enum | `native_text`, `scan_with_text`, `scan_only`, `mixed`, `blank`, `unknown`. |
| `ocr_required` | boolean, nullable | Whether OCR is necessary for the main content of the page; `null` is not defined. |

The combined PDF format and the number of pages requiring OCR can be calculated using `file_pages`. This will correctly handle the Landsberg case: one page scanned and two text pages.

## Extraction runs - `extraction_runs`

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

## Metadata evidence – `metadata_evidence`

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

## Required import fields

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

The remaining information is filled in as it is established; an unknown source or date should not interfere with the import. The `created_at` and `updated_at` system fields are filled in automatically. The file is a working description of the fields, not a ready-made SQL migration or a formal JSON Schema.
