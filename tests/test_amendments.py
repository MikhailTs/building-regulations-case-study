"""Amendment curation, matching and transport checks for spec://mvp/AMENDMENTS."""

import json
import re
import shutil
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client

from regulations.amendments import AmendmentConflict, AmendmentValidationError
from regulations.passages import OriginalUnavailable
from regulations.runtime import create_application
from test_imports import ImportFixture, pdf_bytes
from test_runtime import http_client


def spans(position, affected, instruction):
    return {
        "target_start": str(position[0]), "target_end": str(position[1]),
        "affected_start": str(affected[0]), "affected_end": str(affected[1]),
        "instruction_start": str(instruction[0]), "instruction_end": str(instruction[1]),
    }


def bounds(text, phrase, start=0):
    index = text.index(phrase, start)
    return index, index + len(phrase)


class AmendmentFixture(ImportFixture):
    def add(self, title, *texts):
        return self.app.import_pdf(title + ".pdf", pdf_bytes(texts), self.fields | {"title": title}).record["file_id"]

    def form(self, target, source, target_page=1, instruction_page=1, **fields):
        target_id, instruction_id = f"{target}:{target_page}", f"{source}:{instruction_page}"
        whole = (0, len(self.app.get_passage(target_id)["text"]))
        instruction = (0, len(self.app.get_passage(instruction_id)["text"]))
        return {
            "target_passage_id": target_id,
            "instruction_file_id": source,
            "instruction_passage_id": instruction_id,
            "target_locator": "Section A", "instruction_locator": "Article B",
            "description": "Changes the selected text.",
            **spans(whole, whole, instruction), **fields,
        }


class AmendmentTests(AmendmentFixture, unittest.TestCase):
    def test_validation_repeated_save_conflict_and_edit_keep_positions(self):
        target = self.add("Original", "placeholder", None)
        source = self.add("Amending act", "Repeal the second entry.")
        text = "First duplicate\r\n😀 Second duplicate"
        with closing(sqlite3.connect(self.settings.database_path)) as database, database:
            database.execute("UPDATE file_pages SET text = ? WHERE file_id = ? AND page_number = 1", (text, target))
        second = bounds(text, "duplicate", text.index("Second"))
        fields = self.form(target, source) | spans(
            bounds(text, "Second duplicate"), second, (0, len("Repeal the second entry.")),
        )
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(pool.map(lambda _: self.app.save_amendment(target, fields), range(4)))
        relation_id = ids[0]
        self.assertEqual(ids, [relation_id] * 4)
        result = self.app.get_passage(target + ":1")["amendments"][0]
        self.assertEqual(result["target_excerpt"], "Second duplicate")
        self.assertEqual(result["affected_excerpt"], "duplicate")
        self.assertEqual(self.app.get_amendment(target, relation_id)["affected_start"], second[0])
        (hit,) = self.app.search("duplicate")["results"]
        self.assertEqual([link["relation_id"] for link in hit["amendments"]], [relation_id])
        self.assertEqual(self.app.search("First duplicate")["results"][0]["amendments"], [])
        with self.assertRaises(AmendmentConflict) as conflict:
            self.app.save_amendment(target, fields | {"description": "Edited"})
        self.assertEqual(conflict.exception.relation_id, relation_id)
        self.assertEqual(self.app.save_amendment(target, fields | {"description": "Edited"}, relation_id), relation_id)
        for bad in (
            {"target_end": "0"}, {"target_end": "90000000"}, {"affected_start": "0"},
            {"instruction_start": fields["instruction_end"]}, {"instruction_end": "90000000"},
            {"target_passage_id": source + ":1"}, {"target_passage_id": target + ":2"},
            {"instruction_file_id": target}, {"instruction_passage_id": "bad"},
            {"instruction_file_id": target, "instruction_passage_id": target + ":1"},
        ):
            with self.subTest(bad=bad), self.assertRaises(AmendmentValidationError):
                self.app.save_amendment(target, fields | bad)
        links = self.app.get_passage(target + ":1")["amendments"]
        self.assertEqual([(row["relation_id"], row["description"]) for row in links], [(relation_id, "Edited")])

    def test_all_matches_overlap_boundaries_and_unmarked_position(self):
        target = self.add("Base", "placeholder")
        source = self.add("Changes", "First instruction.", "Second instruction.")
        text = "aaa! / Straße\t\nB und STRASSE B! | Unmarked section"
        with closing(sqlite3.connect(self.settings.database_path)) as database, database:
            database.execute("UPDATE file_pages SET text = ? WHERE file_id = ?", (text, target))
        baseline = {query: self.app.search(query) for query in ("aa", "strasse B", "UNMARKED")}
        first = self.form(target, source, target_locator="First") | spans((0, 4), (2, 3), (0, 5))
        second = self.form(target, source, instruction_page=2, target_locator="Second") | spans(
            bounds(text, "Straße\t\nB und STRASSE B!"), bounds(text, "STRASSE B"), (0, 6),
        )
        first_id = self.app.save_amendment(target, first)
        second_id = self.app.save_amendment(target, second)
        for query, expected in (
            ("aa", [(first_id, True)]), ("strasse B", [(second_id, True)]),
            ("straße\t B und", [(second_id, False)]), ("UNMARKED", []),
            ("! /", [(first_id, False)]), ("a!", [(first_id, True)]),
        ):
            with self.subTest(query=query):
                result = self.app.search(query)
                (hit,) = result["results"]
                self.assertEqual([(row["relation_id"], row["match_overlaps_change"]) for row in hit["amendments"]], expected)
                if query in baseline:
                    before = baseline[query]["results"][0]
                    annotations = {"amendments", "effective_dates"}
                    self.assertEqual({key: value for key, value in hit.items() if key not in annotations},
                                     {key: value for key, value in before.items() if key not in annotations})
        page = self.app.get_passage(target + ":1")
        self.assertEqual([row["relation_id"] for row in page["amendments"]], [first_id, second_id])
        self.assertTrue(all("match_overlaps_change" not in row for row in page["amendments"]))

    def test_restart_renames_missing_original_cascade_rollback_and_reimport(self):
        base = self.add("Base", "Original base text")
        first_act = self.add("First act", "First instruction")
        second_act = self.add("Second act", "Second instruction")
        with closing(sqlite3.connect(self.settings.database_path)) as database, database:
            database.execute("DROP TABLE document_relations")
        self.app = create_application(self.settings)
        first = self.app.save_amendment(base, self.form(base, first_act))
        independent = self.app.save_amendment(base, self.form(base, second_act))
        self.app.update_metadata(base, self.fields | {"title": "Renamed base", "edition_label": "1990"})
        self.app.update_metadata(first_act, self.fields | {"title": "Renamed act", "edition_label": "1993"})
        self.app = create_application(self.settings)
        (hit,) = self.app.search("Original base text")["results"]
        self.assertEqual(hit["title"], "Renamed base")
        related = {link["relation_id"]: link for link in hit["amendments"]}
        instruction = related[first]["instruction"]
        self.assertTrue(instruction["original_available"])
        self.assertEqual((instruction["title"], instruction["edition_label"]), ("Renamed act", "1993"))
        original = self.app.original_path(first_act)
        content = original.read_bytes()
        original.unlink()
        hit = self.app.search("Original base text")["results"][0]
        unavailable = next(link["instruction"] for link in hit["amendments"] if link["relation_id"] == first)
        self.assertFalse(unavailable["original_available"])
        self.assertIsNone(unavailable["original_url"])
        with self.assertRaises(OriginalUnavailable):
            self.app.get_passage(first_act + ":1")
        original.write_bytes(content)
        restored = {link["relation_id"]: link for link in self.app.get_passage(base + ":1")["amendments"]}
        self.assertEqual(restored[first]["instruction"], instruction)
        with closing(sqlite3.connect(self.settings.database_path)) as database, database:
            database.execute("CREATE TRIGGER abort_delete BEFORE DELETE ON documents "
                             "BEGIN SELECT RAISE(ABORT, 'test rollback'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.app.delete_document(first_act)
        self.app = create_application(self.settings)
        self.assertEqual(len(self.app.get_passage(base + ":1")["amendments"]), 2)
        self.assertTrue(original.is_file())
        with closing(sqlite3.connect(self.settings.database_path)) as database, database:
            database.execute("DROP TRIGGER abort_delete")
        self.app.delete_document(first_act)
        self.assertEqual([row["relation_id"] for row in self.app.list_amendments(base)], [independent])
        imported = self.app.import_pdf("Amending act.pdf", content, self.fields).record["file_id"]
        self.assertNotEqual(imported, first_act)
        self.assertEqual(self.app.count_amendments(imported), 0)
        self.app.delete_document(base)
        self.assertEqual(self.app.count_amendments(second_act), 0)
        self.assertEqual(self.app.get_passage(second_act + ":1")["text"], "Second instruction")


def read(url, fields=None, **headers):
    request = Request(url, data=None if fields is None else urlencode(fields).encode("ascii"), headers=headers)
    try:
        with urlopen(request, timeout=5) as response:
            return response.status, response.read().decode("utf-8")
    except HTTPError as error:
        with error:
            return error.code, error.read().decode("utf-8")


def token(html):
    return re.search(r'name="csrf_token" value="([^"]+)"', html)[1]


class AmendmentHTTPTests(AmendmentFixture, unittest.TestCase):
    def test_card_amendment_details_and_reverse_links_follow_current_relations(self):
        base = self.add("Original", "The affected <text> applies.")
        act = self.add("Amending act", "Keep date. Remove <text>.")
        earlier = self.add("Earlier document", "Prior edition text.")
        first_fields = self.form(base, act, description="Keep the original <date>.")
        second_fields = first_fields | {
            "description": "Remove the affected text.",
            **spans((0, 28), (13, 19), (11, 25)),
        }
        first = self.app.save_amendment(base, first_fields)
        second = self.app.save_amendment(base, second_fields)
        outgoing = self.app.save_amendment(earlier, self.form(earlier, base))
        base_path, act_path = f"/admin/files/{base}", f"/admin/files/{act}"
        with http_client(self.app) as origin:
            status, html = read(origin + base_path)
            self.assertEqual(status, 200)
            self.assertIn('<details class="amendment-detail"><summary>View amendment for', html)
            self.assertIn("Keep the original &lt;date&gt;.", html)
            self.assertIn('<blockquote class="snippet">&lt;text&gt;</blockquote>', html)
            self.assertIn('<blockquote class="snippet">Remove &lt;text&gt;.</blockquote>', html)
            self.assertIn(f'href="{act_path}#amendments"', html)
            self.assertIn(f'href="/files/{base}#page=1"', html)
            self.assertIn(f'href="/files/{act}#page=1"', html)
            self.assertIn(f'id="amendment-{first}"', html)
            self.assertIn(f'id="amendment-{second}"', html)
            self.assertIn(f'href="/admin/files/{earlier}#amendment-{outgoing}"', html)

            reverse_one, reverse_two = (f'href="{base_path}#amendment-{item}"' for item in (first, second))
            reverse = read(origin + act_path)[1]
            self.assertIn("Documents amended by this act", reverse)
            self.assertIn("No amendments to this document are registered.", reverse)
            self.assertIn(reverse_one, reverse)
            self.assertIn(reverse_two, reverse)
            self.assertIn("Remove the affected text.", reverse)

            self.app.update_metadata(base, self.fields | {"title": "Renamed <original>", "edition_label": "1990"})
            self.app.update_metadata(act, self.fields | {"title": "Renamed <act>", "edition_label": "1993"})
            reverse = read(origin + act_path)[1]
            self.assertIn(f'{reverse_two}>Renamed &lt;original&gt; · Section A</a>', reverse)
            self.assertIn("1990 · Article B", reverse)
            html = read(origin + base_path)[1]
            self.assertIn(f'href="{act_path}#amendments">Renamed &lt;act&gt;</a> · 1993', html)

            for file_id, label in ((base, "Original position"), (act, "Amendment instruction")):
                with self.subTest(file_id=file_id):
                    original = self.app.original_path(file_id)
                    content = original.read_bytes()
                    original.unlink()
                    html = read(origin + base_path)[1]
                    self.assertIn(f"{label} PDF unavailable for verification.", html)
                    self.assertNotIn(f'href="/files/{file_id}#page=1"', html)
                    self.assertIn(f'href="{act_path}#amendments"', html)
                    self.assertIn(reverse_two, read(origin + act_path)[1])
                    original.write_bytes(content)
                    self.assertIn(f'href="/files/{file_id}#page=1"', read(origin + base_path)[1])

            self.app.delete_amendment(base, first)
            reverse = read(origin + act_path)[1]
            self.assertNotIn(reverse_one, reverse)
            self.assertIn(reverse_two, reverse)
            self.app.delete_document(act)
            html = read(origin + base_path)[1]
            self.assertNotIn(f'id="amendment-{second}"', html)
            self.assertIn(f'href="/admin/files/{earlier}#amendment-{outgoing}"', html)

    def test_admin_http_crud_conflict_csrf_and_stale_page(self):
        base = self.add("Original A", "Only <position> here.", None)
        first = self.add("Change B", "Apply the change.")
        second = self.add("Change C", "Another instruction.")
        fields = self.form(base, first)
        with http_client(self.app) as origin:
            card = origin + "/admin/files/" + base
            new = card + "/amendments/new"
            status, page = read(new)
            self.assertEqual(status, 200)
            self.assertIn("/assets/amendment-editor.js", page)
            self.assertEqual(read(origin + "/assets/amendment-editor.js")[0], 200)
            statuses = json.loads(read(card + "/amendment-pages")[1])["pages"]
            self.assertEqual([row["page_number"] for row in statuses], [1])
            self.assertEqual(json.loads(read(card + "/amendment-pages/1")[1])["text"], "Only <position> here.")
            self.assertEqual(read(card + "/amendment-pages/2")[0], 404)
            fields["csrf_token"] = token(page)
            self.assertEqual(read(new, fields, Origin="http://127.0.0.1:1")[0], 403)
            self.assertEqual(read(new, fields | {"csrf_token": "invalid"})[0], 403)
            self.assertEqual(self.app.list_amendments(base), [])
            status, invalid = read(new, fields | {"affected_end": "1000"})
            self.assertEqual(status, 400)
            self.assertIn('name="affected_end" value="1000"', invalid)
            self.assertIn("Select the affected text", invalid)
            self.assertEqual(read(new, fields)[0], 200)
            self.assertEqual(read(new, fields)[0], 200)
            (link,) = self.app.list_amendments(base)
            edit = card + "/amendments/" + link["relation_id"] + "/edit"
            status, conflict = read(new, fields | {"description": "Different"})
            self.assertEqual(status, 409)
            self.assertIn(edit.removeprefix(origin), conflict)
            status, editor = read(edit)
            self.assertEqual(status, 200)
            self.assertIn('data-saved="' + base + ':1"', editor)
            self.assertIn('href="/admin/files/' + base + '#amendments">Cancel', editor)
            self.assertEqual(read(edit, fields | {"description": "Corrected <markup>"})[0], 200)
            self.assertEqual(self.app.get_amendment(base, link["relation_id"])["description"], "Corrected <markup>")
            doomed = self.form(base, second) | {"csrf_token": fields["csrf_token"]}
            self.app.delete_document(second)
            status, stale = read(new, doomed)
            self.assertEqual(status, 400)
            self.assertIn("amending document", stale)
            self.assertEqual(len(self.app.list_amendments(base)), 1)
            for file_id in (base, first):
                self.assertIn("1 dependent amendment link", read(origin + "/admin/files/" + file_id + "/delete")[1])
            removal = edit.removesuffix("edit") + "delete"
            self.assertIn("Remove amendment link", read(removal)[1])
            self.assertEqual(read(removal, {"csrf_token": fields["csrf_token"], "confirm": "delete"})[0], 200)
            self.assertEqual(self.app.list_amendments(base), [])
            self.assertEqual(self.app.get_passage(base + ":1")["amendments"], [])
            self.assertEqual(self.app.get_passage(first + ":1")["text"], "Apply the change.")


class AmendmentTransportTests(AmendmentFixture, unittest.IsolatedAsyncioTestCase):
    async def test_baunvo_links_and_excerpts_in_html_and_stdio(self):
        root = Path(__file__).resolve().parents[1] / "examples/baunvo-1990"
        target, source = [
            self.app.import_pdf(path.name, path.read_bytes(), self.fields | metadata).record["file_id"]
            for path, metadata in zip(sorted(root.glob("*.pdf")), (
                {"title": "BauNVO", "edition_label": "1990"},
                {"title": "Act amending BauNVO", "edition_label": "1993"},
            ), strict=True)
        ]
        target_id, instruction_id = target + ":10", source + ":2"
        text = self.app.get_passage(target_id)["text"]
        instruction = self.app.get_passage(instruction_id)["text"]
        first = text.index("(1) Ist der Entwurf")
        second = text.index("(2) Wird in Gebieten", first)
        third = text.index("(3) Die Vorschriften", second)
        marker = bounds(text, "(1)", first)
        removal = bounds(instruction, 'Die Absatzbezeichnung ,,(1 )" wird gestrichen.')
        repeal = bounds(instruction, "Die Absätze 2 und 3 werden aufgehoben.")
        queries = ("die zulässige Geschoßfläche", "26. Januar 1990 geltenden Fassung")
        original_order = {query: [hit["passage_id"] for hit in self.app.search(query)["results"]] for query in queries}
        fields = self.form(target, source, 10, 2, instruction_locator="Artikel 3")
        first_id = self.app.save_amendment(target, fields | {"target_locator": "§ 25c (1)", **spans((first, second), marker, removal)})
        second_id = self.app.save_amendment(target, fields | {"target_locator": "§ 25c (2)", **spans((second, third), (second, third), repeal)})

        with http_client(self.app) as origin, tempfile.TemporaryFile(mode="w+", encoding="utf-8") as diagnostics:
            self.app.settings = replace(self.settings, http_base_url=origin)
            parameters = StdioServerParameters(
                command=shutil.which("uv"),
                args=["--directory", str(root.parents[1]), "run", "--no-sync", "regulations-mcp"],
                env={"REGULATIONS_DATA_DIR": str(self.settings.data_dir), "REGULATIONS_HTTP_BASE_URL": origin},
            )
            async with Client(stdio_client(parameters, errlog=diagnostics), read_timeout_seconds=15) as client:
                for query, expected_id, overlaps in (
                    (queries[0], second_id, True), (queries[1], first_id, False),
                ):
                    result = await client.call_tool("search", {"query": query})
                    self.assertFalse(result.is_error)
                    self.assertEqual(result.structured_content, self.app.search(query))
                    hits = result.structured_content["results"]
                    self.assertEqual([row["passage_id"] for row in hits], original_order[query])
                    (hit,) = [row for row in hits if row["passage_id"] == target_id]
                    (link,) = hit["amendments"]
                    self.assertEqual(hit["passage_id"], target_id)
                    self.assertEqual(link["relation_id"], expected_id)
                    self.assertIs(link["match_overlaps_change"], overlaps)
                    status, page = read(origin + "/search?" + urlencode({"q": query}))
                    self.assertEqual(status, 200)
                    self.assertEqual(re.findall(r'data-relation-id="([^"]+)"', page), [expected_id])
                    self.assertIn("overlaps the affected text" if overlaps else "different part", page)
                    self.assertIn(hit["original_url"], page)
                    self.assertIn(link["instruction"]["original_url"], page)
                passage = await client.call_tool("get_passage", {"passage_id": target_id})
                self.assertEqual(passage.structured_content, self.app.get_passage(target_id))
                status, page = read(origin + "/passages/" + quote(target_id, safe=""))
                self.assertEqual(status, 200)
                self.assertEqual(re.findall(r'data-relation-id="([^"]+)"', page), [first_id, second_id])
                link1, link2 = passage.structured_content["amendments"]
                self.assertEqual(link1["affected_excerpt"], "(1)")
                self.assertEqual(link2["affected_excerpt"], text[second:third])
                instruction_page = await client.call_tool("get_passage", {"passage_id": instruction_id})
                self.assertEqual(instruction_page.structured_content["amendments"], [])
                self.assertIn(link1["instruction"]["excerpt"], instruction_page.structured_content["text"])
                self.assertEqual(link2["instruction"]["excerpt"], "Die Absätze 2 und 3 werden aufgehoben.")
                direct = await client.call_tool("search", {"query": link2["instruction"]["excerpt"]})
                self.assertEqual([row["passage_id"] for row in direct.structured_content["results"]], [instruction_id])
                for record in (passage.structured_content, instruction_page.structured_content):
                    self.assertTrue(record["original_url"].endswith("#page=" + str(record["page_number"])))
                    with urlopen(record["original_url"], timeout=5) as response:
                        self.assertEqual(response.read(), self.app.original_path(record["file_id"]).read_bytes())
                original = self.app.original_path(source)
                original.unlink()
                limited = await client.call_tool("search", {"query": "die zulässige Geschoßfläche"})
                hit = next(row for row in limited.structured_content["results"] if row["passage_id"] == target_id)
                link = hit["amendments"][0]
                self.assertIsNone(link["instruction"]["original_url"])
                self.assertFalse(link["instruction"]["original_available"])
                html = read(origin + "/passages/" + quote(target_id, safe=""))[1]
                self.assertIn("Amendment original unavailable for verification", html)
                self.assertNotIn("/files/" + source, html)
