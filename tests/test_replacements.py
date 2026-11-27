"""Checks for spec://mvp/AMENDMENTS#confirmed-replacement."""

import re
import shutil
import tempfile
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client

from regulations.amendments import AmendmentValidationError
from regulations.replacements import ReplacementConflict
from regulations.runtime import create_application
from regulations.storage import connect
from test_amendments import AmendmentFixture, bounds, read, spans, token
from test_runtime import http_client


def selection(span, revision=0):
    return {"position_revision": str(revision), "replacement_start": str(span[0]), "replacement_end": str(span[1])}


class ReplacementTests(AmendmentFixture, unittest.TestCase):
    def linked_position(self):
        original = "left new " + "context " * 35 + "left old right."
        instruction = "Article: replace old with new or other."
        target = self.add("Original", original)
        source = self.add("Amending act", instruction)
        source_text = self.app.get_passage(source + ":1")["text"]
        fields = self.form(target, source) | spans(
            (0, len(original)), bounds(original, "old"), (source_text.index("replace"), len(source_text)),
        )
        relation_id = self.app.save_amendment(target, fields)
        return target, source, relation_id, fields, original, instruction

    def results(self, query):
        return self.app.search(query)["replacement_results"]

    def test_preview_repeated_match_and_stale_confirmation_after_selection_roundtrip(self):
        target, source, relation, fields, original, instruction = self.linked_position()
        ref = target, relation
        new = selection(bounds(instruction, "new"))
        other = selection(bounds(instruction, "other"))
        original_hits = self.app.search("left new")["results"]
        self.assertEqual(self.results("left new"), [])
        with self.assertRaises(AmendmentValidationError):
            self.app.save_replacement(*ref, selection(bounds(instruction, "Article")))
        self.app.save_replacement(*ref, new)
        preview = self.app.replacement_editor(*ref)
        first_id = preview["selection"]["selection_id"]
        self.assertEqual(preview["position_text"], original)
        self.assertEqual("".join(preview["preview"]), original.replace("old", "new"))
        self.assertEqual(self.results("left new"), [])
        self.app.confirm_replacement(*ref, first_id)
        (hit,) = self.results("LEFT\t NEW")
        self.assertIn("left new right.", hit["snippet"])
        self.assertEqual(hit["original"]["passage_id"], target + ":1")
        self.assertEqual(hit["instruction"]["passage_id"], source + ":1")
        self.assertEqual([segment["source"] for segment in hit["segments"]], ["original", "instruction", "original"])
        self.assertEqual(self.results("context"), [])
        self.assertEqual(len(self.results("new right")), 1)
        self.assertEqual(len(self.results("new")), 1)
        self.assertEqual(self.app.search("left new")["results"], original_hits)
        self.assertEqual(self.app.get_passage(target + ":1")["text"], original)
        self.app.save_replacement(*ref, new)
        self.assertEqual(self.app.replacement_editor(*ref)["selection"]["selection_id"], first_id)
        self.assertEqual(len(self.results("new right")), 1)

        self.app.save_replacement(*ref, other)
        self.assertEqual(self.results("new right"), [])
        self.assertEqual(self.results("other right"), [])
        self.app.save_replacement(*ref, new)
        current_id = self.app.replacement_editor(*ref)["selection"]["selection_id"]
        self.assertNotEqual(current_id, first_id)
        with self.assertRaises(ReplacementConflict):
            self.app.confirm_replacement(*ref, first_id)
        self.assertEqual(self.results("new right"), [])
        self.app.confirm_replacement(*ref, current_id)
        self.app.save_amendment(target, fields | {"instruction_end": str(len(instruction) - 1)}, relation)
        self.app.save_amendment(target, fields, relation)
        with self.assertRaises(ReplacementConflict):
            self.app.confirm_replacement(*ref, current_id)
        with self.assertRaises(ReplacementConflict):
            self.app.save_replacement(*ref, new)
        self.assertEqual(self.results("new right"), [])

    def test_current_evidence_availability_and_cascade(self):
        target, source, relation, _, original, instruction = self.linked_position()
        ref = target, relation
        self.app.save_replacement(*ref, selection(bounds(instruction, "new")))
        selection_id = self.app.replacement_editor(*ref)["selection"]["selection_id"]
        self.app.confirm_replacement(*ref, selection_id)
        self.app = create_application(self.settings)
        self.app.update_metadata(target, self.fields | {"title": "Corrected title", "edition_label": "Corrected edition"})
        (hit,) = self.results("new right")
        self.assertEqual(hit["original"]["edition_label"], "Corrected edition")
        for file_id in (target, source):
            path = self.app.original_path(file_id)
            missing = path.with_suffix(".unavailable")
            path.rename(missing)
            try:
                self.assertEqual(self.results("new right"), [])
                self.assertIn("original_unavailable", self.app.search("new right")["issues"][0]["reasons"])
            finally:
                missing.rename(path)
            self.assertEqual(len(self.results("new right")), 1)

        for file_id, before, after in (
            (target, original, original.replace("old", "OLD")),
            (source, instruction, instruction.replace("new", "NEW")),
        ):
            with closing(connect(self.settings)) as database, database:
                database.execute("UPDATE file_pages SET text = ? WHERE file_id = ?", (after, file_id))
            self.assertEqual(self.results("new right"), [])
            with self.assertRaises(ReplacementConflict):
                self.app.confirm_replacement(*ref, selection_id)
            with closing(connect(self.settings)) as database, database:
                database.execute("UPDATE file_pages SET text = ? WHERE file_id = ?", (before, file_id))
            self.assertEqual(len(self.results("new right")), 1)

        self.app.delete_document(source)
        self.assertEqual(self.results("new right"), [])
        self.assertEqual(self.app.get_passage(target + ":1")["text"], original)
        with closing(connect(self.settings)) as database:
            self.assertEqual(database.execute("SELECT count(*) FROM replacement_selections").fetchone()[0], 0)

    def test_each_confirmation_starts_from_original_and_link_removal_cascades(self):
        target = self.add("Original", "left one two right")
        source = self.add("Amending act", "replace one with first; replace two with second")
        original = self.app.get_passage(target + ":1")["text"]
        instruction = self.app.get_passage(source + ":1")["text"]
        fields = self.form(target, source)
        relations = []
        for affected, new_words in (("one", "first"), ("two", "second")):
            relation = self.app.save_amendment(target, fields | spans(
                (0, len(original)), bounds(original, affected), (0, len(instruction)),
            ))
            self.app.save_replacement(target, relation, selection(bounds(instruction, new_words)))
            saved = self.app.replacement_editor(target, relation)["selection"]
            self.app.confirm_replacement(target, relation, saved["selection_id"])
            relations.append(relation)
        self.assertEqual(self.results("first second"), [])
        self.assertEqual([hit["relation_id"] for hit in self.results("first two")], relations[:1])
        self.assertEqual([hit["relation_id"] for hit in self.results("one second")], relations[1:])
        self.app.delete_amendment(target, relations[0])
        self.assertEqual(self.results("first two"), [])
        self.assertEqual(len(self.results("one second")), 1)


class ReplacementTransportTests(AmendmentFixture, unittest.IsolatedAsyncioTestCase):
    async def test_sachsen_control_queries_in_web_and_stdio(self):
        root = Path(__file__).resolve().parents[1]
        samples = (
            (next((root / "examples/mvv-tb-2025-1").glob("*.pdf")), {"title": "MVV TB", "edition_label": "2025/1"}),
            (next((root / "examples/vv-tb-2024").glob("*gueltig*.pdf")), {
                "title": "VwV TB Sachsen", "edition_label": "Fassung vom 25.07.2025", "jurisdiction": "Sachsen",
            }),
        )
        target, source = [
            self.app.import_pdf(path.name, path.read_bytes(), self.fields | metadata).record["file_id"]
            for path, metadata in samples
        ]
        target_id, source_id = target + ":31", source + ":2"
        original = self.app.get_passage(target_id)["text"]
        instruction = self.app.get_passage(source_id)["text"]
        position_start = original.index("Für die brandschutztechnische Bemessung")
        position_end = original.index("gilt:", position_start) + len("gilt:")
        affected_start = original.index("wobei für die Klassifizierung Brandwand", position_start)
        instruction_start = instruction.index("Im zweiten Absatz werden die Wörter")
        instruction_end = instruction.index("ersetzt.", instruction_start) + len("ersetzt.")
        new_words = bounds(instruction, "wobei für das Kriterium REI-M und EI-M zusätzlich\nFolgendes gilt", instruction_start)
        fields = self.form(target, source, 31, 2, target_locator="Anlage A 1.2.6/3, Absatz 2") | spans(
            (position_start, position_end), (affected_start, position_end - 1), (instruction_start, instruction_end),
        )
        relation_id = self.app.save_amendment(target, fields)
        original_query = "Mauerwerk, wobei für die Klassifizierung"
        derived_query = "Mauerwerk, wobei für das Kriterium"

        with http_client(self.app) as origin, tempfile.TemporaryFile(mode="w+", encoding="utf-8") as diagnostics:
            self.app.settings = replace(self.settings, http_base_url=origin)
            card = f"{origin}/admin/files/{target}"
            editor_path = f"/admin/files/{target}/amendments/{relation_id}/replacement"
            editor = origin + editor_path
            self.assertIn(f'href="{editor_path}"', read(card)[1])
            status, html = read(editor)
            self.assertEqual(status, 200)
            csrf = token(html)
            confirmation = editor + "/confirm"
            form = selection(new_words) | {"csrf_token": csrf}
            self.assertEqual(read(editor, form, Origin="http://127.0.0.1:1")[0], 403)
            status, html = read(editor, form)
            self.assertEqual(status, 200)
            self.assertIn("Reconstructed position", html)
            self.assertIn("Mauerwerk, <mark>wobei für das Kriterium", html)
            self.assertIn("Folgendes gilt</mark>:", html)
            selection_id = re.search(r'name="selection_id" value="([^"]+)"', html)[1]

            parameters = StdioServerParameters(
                command=shutil.which("uv"),
                args=["--directory", str(root), "run", "--no-sync", "regulations-mcp"],
                env={"REGULATIONS_DATA_DIR": str(self.settings.data_dir), "REGULATIONS_HTTP_BASE_URL": origin},
            )
            async with Client(stdio_client(parameters, errlog=diagnostics), read_timeout_seconds=15) as client:
                async def search(query):
                    result = await client.call_tool("search", {"query": query})
                    self.assertFalse(result.is_error)
                    self.assertEqual(result.structured_content, self.app.search(query))
                    return result.structured_content

                def search_html(query):
                    status, html = read(origin + "/search?" + urlencode({"q": query}))
                    self.assertEqual(status, 200)
                    return html

                self.assertEqual((await search(derived_query))["replacement_results"], [])
                self.assertNotIn("Reconstructed match", search_html(derived_query))
                self.assertEqual(read(confirmation, {"csrf_token": "invalid", "selection_id": selection_id})[0], 403)
                self.assertEqual(read(confirmation, {"csrf_token": csrf, "selection_id": selection_id})[0], 200)
                literal = await search(original_query)
                self.assertEqual(literal["replacement_results"], [])
                (original_hit,) = [hit for hit in literal["results"] if hit["passage_id"] == target_id]
                self.assertEqual(original_hit["amendments"][0]["relation_id"], relation_id)
                self.assertIn(original_hit["original_url"], search_html(original_query))
                derived = await search(derived_query)
                self.assertEqual(derived["results"], [])
                (hit,) = derived["replacement_results"]
                self.assertEqual(hit["kind"], "confirmed_replacement")
                self.assertEqual(hit["original"]["edition_label"], "2025/1")
                self.assertEqual(hit["instruction"]["jurisdiction"], "Sachsen")
                self.assertIn("Mauerwerk, wobei für das Kriterium", hit["snippet"])
                html = search_html(derived_query)
                self.assertIn("Reconstructed match · Sachsen", html)
                self.assertIn("Mauerwerk, <mark>wobei für das Kriterium", html)
                self.assertNotIn("No matches", html)
                for side, passage_id, page_text, sample in (
                    ("original", target_id, original, samples[0][0]), ("instruction", source_id, instruction, samples[1][0]),
                ):
                    identity = hit[side]
                    self.assertEqual(identity["passage_id"], passage_id)
                    response = await client.call_tool("get_passage", {"passage_id": passage_id})
                    self.assertFalse(response.is_error)
                    self.assertEqual(response.structured_content["text"], page_text)
                    self.assertEqual(response.structured_content["original_url"], identity["original_url"])
                    self.assertTrue(identity["original_url"].endswith("#page=" + passage_id.split(":")[1]))
                    self.assertIn(identity["original_url"], html)
                    with urlopen(identity["original_url"], timeout=5) as pdf:
                        self.assertEqual(pdf.read(), sample.read_bytes())
                    for segment in [item for item in hit["segments"] if item["source"] == side]:
                        self.assertEqual(page_text[segment["start_offset"]:segment["end_offset"]], segment["text"])
                self.assertEqual(read(editor, form | {"replacement_start": str(new_words[0] + len("wobei "))})[0], 200)
                self.assertEqual(read(confirmation, {"csrf_token": csrf, "selection_id": selection_id})[0], 409)
                self.assertEqual((await search(derived_query))["replacement_results"], [])
                self.assertNotIn("Reconstructed match", search_html(derived_query))
