import json
import tempfile
import unittest
from pathlib import Path

from shelf.books import Book, Catalog, load, tagged
from shelf.report import shelf_label, summary

BOOKS = [
    Book("Dune", "Frank Herbert", 1965, ["sf"]),
    Book("Emma", "Jane Austen", 1815, ["classic"]),
    Book("Children of Dune", "Frank Herbert", 1976, ["SF", "sequel"]),
]


class CatalogTest(unittest.TestCase):
    def test_add_ignores_a_book_already_there(self):
        catalog = Catalog()
        catalog.add(BOOKS[0])
        catalog.add(BOOKS[0])
        self.assertEqual(len(catalog.books), 1)

    def test_queries(self):
        catalog = Catalog(list(BOOKS))
        self.assertEqual([b.year for b in catalog.by_author("frank herbert")], [1965, 1976])
        self.assertTrue(catalog.has_title("emma"))
        self.assertFalse(catalog.has_title("Ulysses"))
        self.assertEqual(catalog.count_by_decade(), {1810: 1, 1960: 1, 1970: 1})
        self.assertEqual(catalog.oldest().title, "Emma")
        self.assertIsNone(Catalog().oldest())

    def test_tagged(self):
        self.assertEqual([b.year for b in tagged(BOOKS, "sf")], [1965, 1976])

    def test_load(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "books.json")
            path.write_text(json.dumps([{"title": "Emma", "author": "Jane Austen", "year": 1815}]))
            self.assertEqual(load(path).books[0].tags, [])
            self.assertEqual(load(Path(d, "missing.json")).books, [])


class ReportTest(unittest.TestCase):
    def test_summary(self):
        text = summary(Catalog(list(BOOKS)))
        self.assertEqual(text.splitlines()[:2], ["Catalog", "3 books"])
        self.assertIn("  1960s: 1", text)
        self.assertTrue(text.endswith("oldest: Emma (1815) by Jane Austen"))
        self.assertEqual(summary(Catalog()).splitlines()[-1], "oldest: no books")

    def test_shelf_label(self):
        self.assertEqual(
            shelf_label(BOOKS[2]), "HERBERT - Children of Dune [1976] - tags: SF, sequel"
        )
        self.assertEqual(
            shelf_label(Book("Emma", "Jane Austen", 1815)), "AUSTEN - Emma [1815] - tags: none"
        )
