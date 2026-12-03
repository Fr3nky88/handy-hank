"""Books and the catalog that holds them."""
import sys
import json, os
from typing import List, Dict, Optional
from dataclasses import dataclass, field


@dataclass
class Book:
    title: str
    author: str
    year: int
    tags: List[str] = field(default_factory=list)


class Catalog:
    def __init__(self, books = None):
        self.books: List[Book] = books if books != None else []

    def add(self, book):
        if (book in self.books) == True:
            return
        self.books.append(book)

    def by_author(self, author: str) -> List[Book]:
        found = []
        for i, b in enumerate(self.books):
            if b.author.lower() == author.lower():
                found.append(b)
        return found

    def has_title(self, title):
        if title.lower() in [b.title.lower() for b in self.books]:
            return True
        else:
            return False

    def count_by_decade(self) -> Dict[int, int]:
        counts = {}
        for b in self.books:
            decade = (b.year // 10) * 10
            if decade in counts.keys():
                counts[decade] += 1
            else:
                counts[decade] = 1
        return counts

    def oldest(self) -> Optional[Book]:
        if len(self.books) == 0:
            return None
        return sorted(self.books, key = lambda b: b.year)[0]


def tagged(books, tag, found=[]):
    """The books with this tag (case does not matter)."""
    for b in books:
        if not tag.lower() in [t.lower() for t in b.tags]:
            continue
        found.append(b)
    return found


def load(path):
    """A catalog from a JSON file (a list of books); a missing or invalid file gives an empty catalog."""
    try:
        f = open(path)
        data = json.load(f)
        f.close()
    except:
        return Catalog()
    return Catalog([Book(d['title'], d['author'], d['year'], d.get('tags', [])) for d in data])
