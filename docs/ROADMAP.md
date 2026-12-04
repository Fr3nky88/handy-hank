# Roadmap

Handy Hank 1.0 is the first public version. What it does is in the [README](../README.md), and how it was measured is
in [EVIDENCE](EVIDENCE.md). This is what comes next, roughly in order.

## Next

1. **`hank doctor`.**
   - It checks the setup, on the machine and inside the sandbox: the model server, bubblewrap, Node and
     playwright-core for the browser tool, ffmpeg, OpenSCAD, the web search backend. For whatever is missing, it says
     how to install or configure it.
   - It probes the model live, the same way on any server: does it call tools, where does its reasoning come back,
     which request field makes it think less, and how large is its context. An unknown size is reported as unknown.
2. **Safety.**
   - A hidden home and a clean environment in the sandbox. Today the model can read your home and your environment
     variables.
   - A network allowlist.
   - Private tasks, with `private: true` and `secrets: [ENV_NAMES]` in the spec:
     - only a local model;
     - no network except the model server;
     - the secrets' values masked in everything the foreman reads.
3. **Portability.** macOS has its sandbox (`sandbox-exec`) and runs in CI; next:
   - real runs on a Mac;
   - Windows through WSL2, tested;
   - then native Windows with PowerShell.
4. **Integrations.** The plugin (Claude Code, Codex, Copilot), the Gemini CLI extension and `hank mcp` exist; next:
   - real runs with each agent, beyond Claude Code;
   - `hank cost` for Codex's session logs.
5. **Code quality of small models.** Lesson lines, linter rules in the checks and a self-review of the diff. Each is
   measured on tasks it was not written for.
6. **Speed.**
   - Streaming with an idle timeout.
   - Old tool outputs collapsed to one line, measured against the prompt cache.
7. **The report card.**
   - Strengths and weaknesses per task kind.
   - Which topics need a guided spec for a model.
   - Then autonomy that adapts to the foreman's verdicts.
8. **More models.**
   - The benchmark with more local models.
   - Hosted open-model providers with API keys.
   - The advice to put independent calls in one reply, tried again with a model that makes parallel calls.
9. **Larger measurements.** The saving on larger real tasks, foreman and Hank, from the session logs.

## How Hank is built

- Each feature was built by the previous version of Hank, run from a stable install of the last good commit. The paid
  foreman designed the work, reviewed it and fixed what it found.
- A change to the prompt, the lessons or the harness is measured on `bench/` before and after. An idea from another
  harness is adopted only when it pays for its lines.
- Runs do not fail: they end done, or as a pause that the foreman can resume.
- Fixes are generic, or per model in the profiles and lessons. Code stays short and plain.
