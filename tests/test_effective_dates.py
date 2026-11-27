"""Evidence, range matching and transport checks for spec://mvp/EFFECTIVE-DATES#acceptance."""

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
from urllib.parse import quote, urlencode
from urllib.request import urlopen

from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client

from regulations.effective_dates import DateValidationError
from regulations.runtime import create_application
from test_amendments import AmendmentFixture, bounds, read, spans, token
from test_runtime import http_client


def span(file_id, page, start, end):
    return {"passage_id": f"{file_id}:{page}", "start": start, "end": end}


class EffectiveDateFixture(AmendmentFixture):
    def setUp(self):
        super().setUp()
        self.text = "§ 7 (1) Neighboring paragraph. § 7 (2) The selected provision."
        self.base = self.add("Edition R", self.text)
        self.act = self.add("Act A", "Repeal § 7 (2).", "The last day is 30 June 2024.")
        self.start = self.add("Source S", "The selected provision starts on 15 March 2020.")
        position = bounds(self.text, "§ 7 (2) The selected provision.")
        self.link_form = self.form(self.base, self.act, target_locator="§ 7 (2)", instruction_locator="Article 2")
        self.link_form |= spans(position, position, (0, len("Repeal § 7 (2).")))
        self.link = self.app.save_amendment(self.base, self.link_form)
        self.start_span = span(self.start, 1, 0, len("The selected provision starts on 15 March 2020."))
        self.end_span = span(self.act, 2, 0, len("The last day is 30 June 2024."))

    def fields_for(self, boundary, day, evidence, basis="stated", link=None):
        context = self.app.date_confirmations(self.base, link or self.link)
        return {
            "boundary": boundary, "source_date": day, "basis": basis,
            "source_spans": json.dumps(evidence), "revision": context["revision"], "verified": "yes",
        }

    def save(self, boundary, day, evidence, basis="stated", link=None):
        return self.app.save_date_confirmation(
            self.base, link or self.link, self.fields_for(boundary, day, evidence, basis, link),
        )

    def current(self):
        return self.app.get_passage(f"{self.base}:1")["effective_dates"]["scopes"][0]

    def date_url(self, origin):
        return f"{origin}/admin/files/{self.base}/amendments/{self.link}/dates"


class EffectiveDateTests(EffectiveDateFixture, unittest.TestCase):
    def test_calendar_validation_and_idempotent_multi_page_confirmation(self):
        evidence = [self.end_span, span(self.act, 1, 0, 6)]
        fields = self.fields_for("effective_to", "2024-03-01", evidence, "day_before_cessation")
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(pool.map(lambda _: self.app.save_date_confirmation(self.base, self.link, fields), range(4)))
        self.assertEqual(len(set(ids)), 1)
        self.assertEqual(ids[0], self.save("effective_to", "2024-03-01", evidence[::-1], "day_before_cessation"))
        result = self.current()["effective_to"]
        self.assertEqual(result["date"], "2024-02-29")
        self.assertEqual(result["evidence"][0]["source_date"], "2024-03-01")
        self.assertEqual(result["evidence"][0]["basis"], "day_before_cessation")
        self.assertEqual({p["page_number"] for p in result["evidence"][0]["sources"]}, {1, 2})
        for change in (
            {"boundary": "effective_from"}, {"source_date": "2023-02-29"}, {"source_date": "20240301"},
            {"source_date": "0001-01-01"}, {"verified": ""}, {"source_spans": "[]"},
            {"source_spans": json.dumps([self.end_span | {"end": 999}])},
            {"source_spans": json.dumps([self.end_span | {"start": True}])},
            {"source_spans": json.dumps([self.end_span | {"passage_id": self.act + ":99"}])},
            {"source_spans": json.dumps([self.end_span | {"passage_id": 123}])},
        ):
            with self.subTest(change=change), self.assertRaises(DateValidationError):
                self.app.save_date_confirmation(self.base, self.link, fields | change)
        self.assertEqual(self.current()["effective_from"]["status"], "unknown")
        self.assertEqual(len(self.app.date_confirmations(self.base, self.link)["confirmations"]), 1)

    def test_conflicts_availability_and_removal_of_one_source(self):
        other = self.add("Source of scope", "This date applies to the selected provision.")
        other_span = span(other, 1, 0, 17)
        confirmed = self.save("effective_to", "2024-06-30", [self.end_span, other_span])
        alternate = self.save("effective_to", "2024-07-01", [self.end_span])
        self.save("effective_from", "2020-03-15", [self.start_span])
        missing = self.app.original_path(other)
        content = missing.read_bytes()
        missing.unlink()
        result = self.current()["effective_to"]
        self.assertEqual((result["status"], result["date"], result["reason"]), ("conflicting", None, "dates_disagree"))
        self.assertEqual({item["normalized_date"] for item in result["evidence"]}, {"2024-06-30", "2024-07-01"})
        missing_sources = [page for item in result["evidence"] for page in item["sources"] if not page["original_available"]]
        self.assertEqual(len(missing_sources), 1)
        self.assertIsNone(missing_sources[0]["original_url"])
        self.app.withdraw_date_confirmation(self.base, self.link, alternate)
        self.assertEqual(self.current()["effective_to"]["status"], "source_unavailable")
        self.assertIsNone(self.current()["effective_to"]["date"])
        missing.write_bytes(content)
        self.assertEqual(self.current()["effective_to"]["date"], "2024-06-30")
        self.app.delete_document(other)
        self.assertEqual(self.current()["effective_to"]["status"], "unknown")
        self.assertEqual(self.current()["effective_from"]["date"], "2020-03-15")
        self.assertEqual(len(self.app.list_amendments(self.base)), 1)
        with closing(sqlite3.connect(self.settings.database_path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM effective_date_sources WHERE confirmation_id = ?", (confirmed,)).fetchone()[0], 0)

    def test_move_and_restore_positions_require_explicit_reconfirmation(self):
        fields = self.fields_for("effective_from", "2020-03-15", [self.start_span])
        date_id = self.app.save_date_confirmation(self.base, self.link, fields)
        self.app.save_amendment(self.base, self.link_form | {"description": "New description"}, self.link)
        self.app.update_metadata(self.start, self.fields | {"title": "Renamed evidence"})
        self.assertEqual(self.current()["effective_from"]["evidence"][0]["sources"][0]["title"], "Renamed evidence")
        moved = self.link_form | {"instruction_passage_id": self.act + ":2"}
        self.app.save_amendment(self.base, moved, self.link)
        self.assertEqual(self.current()["effective_from"]["status"], "unknown")
        with self.assertRaisesRegex(DateValidationError, "selections have changed"):
            self.app.save_date_confirmation(self.base, self.link, fields, date_id)
        self.app.save_amendment(self.base, self.link_form, self.link)
        self.app = create_application(self.settings)
        self.assertEqual(self.current()["effective_from"]["status"], "unknown")
        self.assertTrue(self.app.date_confirmations(self.base, self.link)["confirmations"][0]["needs_review"])
        for confirmation_id in (None, date_id):
            with self.subTest(confirmation_id=confirmation_id), self.assertRaisesRegex(DateValidationError, "selections have changed"):
                self.app.save_date_confirmation(self.base, self.link, fields, confirmation_id)
        self.assertEqual(self.current()["effective_from"]["status"], "unknown")
        self.assertEqual(date_id, self.save("effective_from", "2020-03-15", [self.start_span]))
        self.assertEqual(self.current()["effective_from"]["date"], "2020-03-15")
        self.app.delete_amendment(self.base, self.link)
        self.assertEqual(self.app.get_passage(self.base + ":1")["effective_dates"], {"scopes": []})
        with closing(sqlite3.connect(self.settings.database_path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM effective_date_confirmations").fetchone()[0], 0)

    def test_exact_ranges_deduplicate_and_do_not_merge_nested_intervals(self):
        same_range = self.app.save_amendment(self.base, self.link_form | {"instruction_passage_id": self.act + ":2"})
        start_end = bounds(self.text, "selected provision")
        narrower = self.app.save_amendment(self.base, self.link_form | {
            "affected_start": str(start_end[0]), "affected_end": str(start_end[1]),
        })
        for link in (self.link, same_range):
            self.save("effective_from", "2020-03-15", [self.start_span], link=link)
        last = self.save("effective_to", "2020-03-14", [self.end_span], link=same_range)
        self.save("effective_to", "2024-06-30", [self.end_span], link=narrower)
        scopes = self.app.search("selected provision")["results"][0]["effective_dates"]["scopes"]
        self.assertEqual(len(scopes), 2)
        broad, slim = scopes
        self.assertEqual(set(broad["relation_ids"]), {self.link, same_range})
        for key in ("effective_from", "effective_to"):
            self.assertEqual((broad[key]["status"], broad[key]["date"], broad[key]["reason"]), ("conflicting", None, "inverted_interval"))
            self.assertEqual(len(broad[key]["evidence"]), 1)
        self.assertEqual(slim["effective_from"]["status"], "unknown")
        self.assertEqual(slim["effective_to"]["date"], "2024-06-30")
        self.app.save_date_confirmation(self.base, same_range, self.fields_for(
            "effective_to", "2020-03-15", [self.end_span], link=same_range,
        ), last)
        self.assertEqual(self.current()["effective_from"]["date"], "2020-03-15")
        self.assertEqual(self.current()["effective_to"]["date"], "2020-03-15")

    def test_other_normalized_occurrence_and_marker_only_are_distinct(self):
        text = "First repeated clause. Later repeated clause with more words."
        with closing(sqlite3.connect(self.settings.database_path)) as db, db:
            db.execute("UPDATE file_pages SET text = ? WHERE file_id = ?", (text, self.base))
        first = text.index("Later")
        position = (first, len(text))
        affected = bounds(text, "repeated clause", first)
        self.app.save_amendment(self.base, self.link_form | spans(position, affected, (0, 15)), self.link)
        self.save("effective_from", "2020-03-15", [self.start_span])
        hit = self.app.search("REPEATED \t clause")["results"][0]
        self.assertIn("First repeated clause", hit["snippet"])
        (scope,) = hit["effective_dates"]["scopes"]
        self.assertFalse(scope["applies_to_displayed_match"])
        self.assertEqual(scope["effective_from"]["date"], "2020-03-15")
        self.assertEqual(self.app.search("more words")["results"][0]["effective_dates"], {"scopes": []})
        self.assertNotIn("applies_to_displayed_match", self.current())

    def test_existing_collection_initializes_empty_date_tables(self):
        original = self.app.original_path(self.base).read_bytes()
        with closing(sqlite3.connect(self.settings.database_path)) as db, db:
            db.execute("DROP TABLE effective_date_sources")
            db.execute("DROP TABLE effective_date_confirmations")
            db.execute("ALTER TABLE document_relations DROP COLUMN position_revision")
        self.app = create_application(self.settings)
        self.assertEqual(self.app.original_path(self.base).read_bytes(), original)
        self.assertEqual(self.current()["relation_ids"], [self.link])
        self.assertEqual([self.current()[key]["status"] for key in ("effective_from", "effective_to")], ["unknown", "unknown"])

    def test_real_baunvo_marker_and_no_dates(self):
        root = Path(__file__).resolve().parents[1] / "examples/baunvo-1990"
        self.base, self.act = [
            self.app.import_pdf(path.name, path.read_bytes(), self.fields | {"title": path.stem}).record["file_id"]
            for path in sorted(root.glob("*.pdf"))
        ]
        source = self.app.get_passage(self.base + ":10")["text"]
        act = self.app.get_passage(self.act + ":2")["text"]
        first, second, third = [source.index(prefix) for prefix in ("(1) Ist der Entwurf", "(2) Wird in Gebieten", "(3) Die Vorschriften")]
        form = self.form(self.base, self.act, 10, 2, target_locator="§ 25c (1)")
        self.link = self.app.save_amendment(self.base, form | spans((first, second), (first, first + 3),
                                         bounds(act, 'Die Absatzbezeichnung ,,(1 )" wird gestrichen.')))
        self.app.save_amendment(self.base, form | {"target_locator": "§ 25c (2)"} | spans((second, third), (second, third),
                                bounds(act, "Die Absätze 2 und 3 werden aufgehoben.")))
        self.save("effective_from", "2020-03-15", [self.start_span])
        for query, scopes in (("26. Januar 1990 geltenden Fassung", []), ("die zulässige Geschoßfläche", [("unknown", "unknown")])):
            hit = next(item for item in self.app.search(query)["results"] if item["passage_id"] == self.base + ":10")
            self.assertTrue(hit["amendments"])
            self.assertEqual([(s["effective_from"]["status"], s["effective_to"]["status"])
                              for s in hit["effective_dates"]["scopes"]], scopes)


class EffectiveDateAdapterTests(EffectiveDateFixture, unittest.IsolatedAsyncioTestCase):
    async def test_curation_and_search_share_confirmed_dates_in_html_and_stdio(self):
        with http_client(self.app) as origin, tempfile.TemporaryFile(mode="w+", encoding="utf-8") as diagnostics:
            self.app.settings = replace(self.settings, http_base_url=origin)
            url = self.date_url(origin)
            self.assertIn("Date confirmations", read(f"{origin}/admin/files/{self.base}")[1])
            status, editor = read(url)
            self.assertEqual(status, 200)
            self.assertIn("Affected text in the original", editor)
            self.assertIn("Repeal § 7 (2).", editor)
            session_token = token(editor)
            start = self.fields_for("effective_from", "2020-03-15", [self.start_span]) | {"csrf_token": session_token}
            self.assertEqual(start["revision"], re.search(r'name="revision" value="([^"]+)"', editor)[1])
            end = self.fields_for("effective_to", "2024-06-30", [self.end_span]) | {"csrf_token": session_token}
            self.assertEqual(read(url, start | {"csrf_token": "invalid"})[0], 403)
            self.assertEqual(read(url, start, Origin="http://127.0.0.1:1")[0], 403)
            self.assertEqual(read(url, start | {"source_date": "2020-02-30"})[0], 400)
            self.assertEqual(read(url, start)[0], 200)
            self.app.save_amendment(self.base, self.link_form | {"instruction_passage_id": self.act + ":2"}, self.link)
            self.app.save_amendment(self.base, self.link_form, self.link)
            code, stale = read(url, start)
            self.assertEqual(code, 400)
            self.assertIn("selections have changed", stale)
            self.assertEqual(self.current()["effective_from"]["status"], "unknown")
            new_editor = read(url)[1]
            start["revision"] = re.search(r'name="revision" value="([^"]+)"', new_editor)[1]
            end["revision"] = start["revision"]
            self.assertEqual(read(url, start)[0], 200)
            self.add("Publication record", "Published 1 February 2020. This act enters into force on 5 March 2020.")
            self.assertEqual(self.current()["effective_to"]["status"], "unknown")
            file = self.app.original_path(self.act)
            content = file.read_bytes()
            file.unlink()
            status, error = read(url, end)
            self.assertEqual(status, 400)
            self.assertIn("available original", error)
            file.write_bytes(content)
            self.assertEqual(read(url, end)[0], 200)
            self.assertEqual(read(url, end)[0], 200)
            end_id = next(item["confirmation_id"] for item in self.app.date_confirmations(self.base, self.link)["confirmations"]
                          if item["boundary"] == "effective_to")
            self.assertIn('value="2024-06-30"', read(f"{url}/{end_id}/edit")[1])
            self.assertEqual(read(f"{url}/{end_id}/edit", end)[0], 200)
            query = "The selected provision."
            html = read(origin + "/search?" + urlencode({"q": query}))[1]
            for label in ("2020-03-15", "2024-06-30", "Open amendment instruction PDF"):
                self.assertIn(label, html)
            self.assertIn("Last day (inclusive)", html)
            self.assertNotIn("2024-06-30", read(origin + "/search?q=Neighboring")[1])
            parameters = StdioServerParameters(
                command=shutil.which("uv"),
                args=["--directory", str(Path(__file__).resolve().parents[1]), "run", "--no-sync", "regulations-mcp"],
                env={"REGULATIONS_DATA_DIR": str(self.settings.data_dir), "REGULATIONS_HTTP_BASE_URL": origin},
            )
            async with Client(stdio_client(parameters, errlog=diagnostics), read_timeout_seconds=15) as client:
                response = await client.call_tool("search", {"query": query})
                self.assertFalse(response.is_error)
                self.assertEqual(response.structured_content, self.app.search(query))
                (hit,) = response.structured_content["results"]
                passage = await client.call_tool("get_passage", {"passage_id": hit["passage_id"]})
                self.assertEqual(passage.structured_content, self.app.get_passage(hit["passage_id"]))
                self.assertIn("2024-06-30", read(origin + "/passages/" + quote(hit["passage_id"], safe=""))[1])
                scope = hit["effective_dates"]["scopes"][0]
                for key, original_id, page_number in (("effective_from", self.start, 1), ("effective_to", self.act, 2)):
                    evidence_page = scope[key]["evidence"][0]["sources"][0]
                    self.assertTrue(evidence_page["original_url"].endswith(f"#page={page_number}"))
                    self.assertIn(evidence_page["original_url"], html)
                    with urlopen(evidence_page["original_url"], timeout=5) as opened:
                        self.assertEqual(opened.read(), self.app.original_path(original_id).read_bytes())
            confirm_url = f"{url}/{end_id}/remove"
            self.assertIn("Remove date confirmation?", read(confirm_url)[1])
            self.assertEqual(read(confirm_url, {"csrf_token": session_token, "confirm": "remove"})[0], 200)
            self.assertEqual(self.current()["effective_to"]["status"], "unknown")
            self.assertEqual(len(self.app.list_amendments(self.base)), 1)
