import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from wordfreq.cli import count_words, main


def run(text, *args):
    """The output of wordfreq on a file with this text."""
    with tempfile.TemporaryDirectory() as d:
        path = Path(d, "in.txt")
        path.write_text(text, encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            main([str(path), *args])
    return out.getvalue()


class WordfreqTest(unittest.TestCase):
    def test_counts_words_whatever_their_case(self):
        self.assertEqual(count_words("The cat and the hat")["the"], 2)

    def test_prints_the_most_frequent_first_and_ties_in_alphabetical_order(self):
        self.assertEqual(run("b a b c a b", "--top", "2"), "b 3\na 2\n")
