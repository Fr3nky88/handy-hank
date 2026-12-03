"""Count the words of a text file and print the most frequent ones."""

import argparse
import re
from collections import Counter


def count_words(text: str) -> Counter:
    """Words are runs of letters and apostrophes, lower-cased."""
    return Counter(re.findall(r"[a-z']+", text.lower()))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="wordfreq", description=__doc__)
    ap.add_argument("path", help="a UTF-8 text file")
    ap.add_argument("--top", type=int, default=10, help="how many words to print (default 10)")
    args = ap.parse_args(argv)
    with open(args.path, encoding="utf-8") as f:
        counts = count_words(f.read())
    for word, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[: args.top]:
        print(f"{word} {n}")
    return 0
