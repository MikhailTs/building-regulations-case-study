# Building Regulations Knowledge Base

This local service helps readers find a passage in a collection of regulatory PDFs and verify it on the original page. Administrators import PDFs, review metadata suggestions and see which pages yielded searchable text. The web interface and the read-only MCP server use the same search and page retrieval logic.

Administrators can link a provision to an amendment and record effective dates with supporting evidence. Once an administrator confirms a wording replacement, readers can search across the boundary between the original and replacement text. The result is labelled as a reconstruction and links to both source pages.

## Run the server

Install Python 3.14 and uv. From the repository root, run the following commands in a terminal.

```sh
uv sync --locked
uv run --no-sync regulations-http
```

Open the [local application](http://127.0.0.1:8000/). To try a lookup, choose **Import PDF** and upload the 1990 BauNVO republication (the filename contains `baunvo-neufassung-1990`) from [the sample folder](examples/baunvo-1990/). Enter its title, select `ordinance` and set the language to `de`. After import, open **Search**, enter `26. Januar 1990 geltenden Fassung` and choose **Open original PDF**. The result points to physical page 10, printed page 141.

Press Ctrl+C in the terminal to stop the server. The SQLite database and imported PDFs persist in `.data/` by default. For the terminal Codex configuration and a recorded MCP lookup, see the [README walkthrough](README.md#terminal-codex-run).
