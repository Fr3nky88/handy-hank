- Run the build and the tests often, and right after changing a version or a dependency: the errors tell you which files to fix.
- Test beyond the given tests: try a few inputs they do not cover. When behavior must not change (a refactor), run the
  new code and the original from git (`git show HEAD:path > /tmp/old.py`) on the same inputs and compare.
- Use official tools when they exist (ng update, mvn, npm, automated migrations, formatters) instead of editing by hand.
- Make minimal changes to code; do not change behavior or appearance beyond what is requested.
- A major version bump can change behavior even if the build passes (different defaults, renamed components). Read the release notes of ALL intermediate versions, not just the first guide.
