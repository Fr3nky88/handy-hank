#!/usr/bin/env bash
# Checks for the feature task, run in the work dir: --stopwords works on a text the tests do not use, the original
# tests still pass, and the new tests fail on the code without the feature (so they test it).
here=$(cd "$(dirname "$0")" && pwd)
fail=0
no() { echo "FAIL: $*"; fail=1; }
python3 -m unittest -q 2>&1 | tail -n 20
[ "${PIPESTATUS[0]}" = 0 ] || no "the tests fail"
tmp=$(mktemp -d)
mkdir "$tmp/old" "$tmp/new"
printf 'The cat and the dog. A cat, a dog and a bird! Words, words: the bird'"'"'s song.\n' > "$tmp/text.txt"
printf '# common words\nThe\n\nand\n  a  \n' > "$tmp/stop.txt"
out=$(python3 -m wordfreq "$tmp/text.txt" --stopwords "$tmp/stop.txt" --top 4 2>&1)
[ "$out" = $'cat 2\ndog 2\nwords 2\nbird 1' ] || no "wordfreq FILE --stopwords STOPFILE --top 4 prints the wrong words"
out=$(python3 -m wordfreq "$tmp/text.txt" --top 2 2>&1)
[ "$out" = $'a 3\nthe 3' ] || no "wordfreq FILE --top 2 (no --stopwords) changed its output"
cp -R wordfreq "$here/files/tests" "$tmp/new/"
(cd "$tmp/new" && python3 -m unittest -q >/dev/null 2>&1) || no "the original tests fail on the new code"
cp -R "$here/files/wordfreq" tests "$tmp/old/"
(cd "$tmp/old" && python3 -m unittest -q >/dev/null 2>&1) && no "the tests pass on the code without --stopwords: add a test of it"
rm -rf "$tmp"
exit $fail
