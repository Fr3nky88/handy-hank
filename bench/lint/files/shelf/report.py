"""Text reports about a catalog."""
from shelf.books import Catalog
import os


def line(book):
    return "%s (%d) by %s" % (book.title, book.year, book.author)


def summary(catalog: Catalog) -> str:
    lines = [f"Catalog"]
    lines.append("{} books".format(len(catalog.books)))
    for decade, n in sorted(catalog.count_by_decade().items()):
        lines.append(f"  {decade}s: {n}")
    oldest = catalog.oldest()
    label = ""
    if oldest is None:
        label = "no books"
    else:
        label = line(oldest)
    lines.append("oldest: " + label)
    return "\n".join(lines)


def shelf_label(book) -> str:
    """The label printed on the shelf: the author's last name in capitals, the title, and the year in brackets."""
    return f"{book.author.split()[-1].upper()} - {book.title} [{book.year}] - " + f"tags: {', '.join(sorted(book.tags)) if book.tags else 'none'}"
