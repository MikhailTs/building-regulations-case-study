# Building regulations knowledge base code review

Verification date: November 26, 2026, database `master`, HEAD `4ff71ad3d95373b6ba3011948af323abf3c5c82b` and existing uncomplicated changes to the working tree, including `effective_dates.py`, `date_views.py`, date editor and related tests. System device description and Mermaid diagrams are available in [architecture.md](architecture.md).

The `src/regulations/` modules, three JavaScript modules, tests, configuration, README and implementation-related approved specifications are reviewed. Priority of comments: P2 is a functional problem of ordinary priority, P3 is inaccuracies of documentation. Source code and previous changes are saved. P3 is corrected in the documentation on behalf of the owner; P2 remains open.

## P2 finding on delays opening original PDFs

**Location:** [imports.py, lines 63–71](../src/regulations/imports.py), operation `import_pdf`; associated operation `open_original` - strings 123-128 of the same file.

Importing a new file gets the lock of the record through `BEGIN IMMEDIATE` **do** synchronous call `extract_pdf(content)` and holds it until the entire result is saved. Opening any already imported PDF also requires `BEGIN IMMEDIATE`. So long-term processing of one new PDF delays references to all previous originals, even when they are available on the disk and are not deleted. Metadata Change and other records are also waiting for this transaction.

In an isolated playback, the processing of the new PDF was suspended by an event inside `extract_pdf`. The parallel `open_original` for another, previously imported file did not end in a control 250 ms; after permission to extract the same request was successfully read by PDF. Both files were synthetic, the active collection was not used.

If the wait exceeds the connection timeout set as 30 seconds in `storage.connect`, `open_original` will receive `sqlite3.OperationalError`; the HTTP adapter will return 503 with `Retry-After: 1` (`http.py`, lines 112–115). The excess of 30 seconds in additional playback was not expected; the processing of the occupied base is already checked by the existing `test_busy_database_returns_retryable_pdf_response_then_original`.

**Proposed editing:** Perform an expensive extraction prior to capture of the record lock, and before saving, repeat the check of SHA-256 and metadata in a short transaction. A brief serialization of the opening of the original with deletion save: a simple removal of the lock from `open_original` would violate the protection against the race with deletion. Correction requires regression with stopped extraction and parallel opening of another PDF; existing tests of competitive import and deletion must continue.

Related solutions: `spec://mvp/SEARCH#runtime`, `spec://mvp/SEARCH#original`, `spec://mvp/SEARCH#passage`. Normative semantics of import and source identity have not changed.

<!-- REVIEW id=import-extraction-write-lock state=OPEN severity=ADVISORY owner=project-owner
At: spec://mvp/SEARCH#runtime
Issue: Expensive retrieval of a new PDF keeps a general record lock and delays the opening of previous originals.
Evidence: src/regulations/imports.py:63-71,123-128; isolated probe on two PDFs confirmed blocking prior to extraction resolution.
Decision needed: Determine the priority of individual adjustment of transaction boundaries with preservation of deduplication and serialization of opening with deletion.
-->

## Resolved P3 finding on inaccurate startup documentation

**Location:** [README.md, line 38](../README.md); actual behavior is [storage.py, lines 125–130](../src/regulations/storage.py).

README claimed that the launch does not perform migrations. Now `storage.initialize` checks the `document_relations` columns and performs `ALTER TABLE ... ADD COLUMN position_revision` if the column is not. Consequently, running on the old collection changes its schema; the old README text hid this from the user who plans to run and back up the data.

**Corrected November 26, 2026:** README is updated on behalf of the owner: the start creates missing tables and indices and, if necessary, adds `position_revision`, saving the existing rows and metadata of the SQLite version; there is no separate mechanism for versioned migrations. The wording is verified with `storage.initialize`. Implementation has not changed.

## Verifying the locking behavior

From the root of the repository, execute `uv run --no-sync python -` and transfer the following code to stdin. It uses existing test assistants and a temporary directory with automatic cleaning.

```python
import json
import sys
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

sys.path.insert(0, "tests")
from test_imports import ImportFixture, pdf_bytes
import regulations.imports as imports


class Fixture(ImportFixture, unittest.TestCase):
    pass


fixture = Fixture()
fixture.setUp()
try:
    file_id = fixture.app.import_pdf(
        "old.pdf", pdf_bytes(("Old document",)), fixture.fields
    ).record["file_id"]
    entered, release = threading.Event(), threading.Event()
    real_extract = imports.extract_pdf

    def delayed(content):
        entered.set()
        if not release.wait(10):
            raise TimeoutError("probe timeout")
        return real_extract(content)

    with ThreadPoolExecutor(max_workers=2) as pool, patch.object(
        imports, "extract_pdf", delayed
    ):
        importing = pool.submit(
            fixture.app.import_pdf, "new.pdf", pdf_bytes(("New document",)),
            fixture.fields | {"title": "New"},
        )
        assert entered.wait(5)
        reading = pool.submit(fixture.app.open_original, file_id)
        try:
            time.sleep(0.25)
            blocked = not reading.done()
        finally:
            release.set()
        importing.result(timeout=10)
        with reading.result(timeout=10) as original:
            readable = bool(original.read(4))
        print(json.dumps({
            "original_read_blocked_during_extraction": blocked,
            "readable_after_extraction": readable,
        }))
finally:
    fixture.doCleanups()
```

On the verified version, both result fields are equal to `true`. This is a check of the relationship between the transaction and the lock, rather than measuring the retrieval time of a real large document. The check interval does not by itself exclude scheduler delay; the reason for the wait is additionally set by two `BEGIN IMMEDIATE` in the source code.

## Python verification

`uv run --no-sync python -m unittest discover -s tests -v` — **79 tests were completed in 61,616 seconds**, exit 0. Performed with permitted local connections and child processes. Included HTTP, MCP through stdio, real PDF samples, IDs, deletions, corrections, dates and storage failures. Reports of artificially entered diagnostic errors are expected by tests.

The initial `uv run --no-sync python -m unittest discover -s tests -q` was interrupted after no result; the replay with `-v` detected HTTP errors and was interrupted. The narrow launch of `uv run --no-sync python -m unittest discover -s tests -p test_amendments.py -k test_admin_http_crud_conflict_csrf_and_stale_page -v` established the reason: the sandbox restriction on connection, `WinError 10013`, exit 1. The above full run with the necessary access passed. The environment error is not included in the application defects.

## JavaScript verification

`node --test tests/test_import_preview.mjs tests/test_amendment_editor.mjs` - **5 tests passed**, exit 0. Check late answers and change PDF, save user decisions and translate browser selection into source text biases.

`node --check src/regulations/templates/effective-date-editor.js` - syntax check passed, exit 0. It does not check the interaction of elements of the date editor in the browser.

## Documentation and file integrity checks

The `uv run --no-sync python -` validator checked 25 `spec://` links, 5 local links, the structure of three Mermaid blocks and SHA-256 of all 66 previous files outside the WAL - exit 0. Playback from the Python block above is performed by the same validator: both fields are equal to `true`. `git diff --check` and `git diff --cached --check` - exit 0, only LF/CRLF. warnings Mermaid automatic render in this environment was not executed.

## Remaining limitations and follow-up

The full set of tests confirms the scenarios measured. Separate browsing and manual verification of all PDF citations were not included in this review. Search time on a large collection, memory limit during PDF processing, and emergency termination between recording the original and fixing the database were not evaluated by load tests.

The next meaningful action is to review the P2 remark and, when agreeing on a correction, to verify access to the previous originals at the time of the new import. remark P3 corrected in README. Commits, publication and changes to the approved specifications were not performed.
