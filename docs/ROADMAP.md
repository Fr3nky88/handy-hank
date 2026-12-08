# Roadmap

Handy Hank 1.0 is the first public version. What it does is in the [README](../README.md), and how it was measured is
in [EVIDENCE](EVIDENCE.md). This is what comes next, roughly in order.

## Next

1. **`hank doctor`, the rest.** It exists: one live request tells whether the server answers, and with the configured
   model; whether the model calls tools; where its reasoning comes back; the time to the first token and the tokens per
   second after it; the request field that makes the model think less; whether the chat template renders the reasoning
   sent back (`send_reasoning`); whether the server accepts images (vision); and the context size, read from LM Studio,
   llama.cpp, Ollama or vLLM when possible — a configured `context_tokens` is checked against what the server reports —
   plus the quantization the server reports. Then the machine: does the sandbox start, folders of PATH under /tmp,
   ffmpeg, OpenSCAD, Node, playwright-core, Pillow, SearXNG. Each problem comes with a fix. `--all` checks every
   configured model first;
   see [Model server setup](https://github.com/Fr3nky88/handy-hank/blob/main/docs/MODEL-SERVER.md). Left:
   - the checks inside the sandbox, each tool run through it;
   - the model's recommended sampling against Hank's temperature, and a per-model effort line in the system prompt;
   - the Brave key file, Blender and Chrome, and a live `sandbox-exec` run on macOS;
   - the doctor as an MCP tool.
2. **Safety.** A network allowlist for ordinary tasks (`network: false`, `secrets:` and `private: true` exist).
3. **Portability.** macOS has its sandbox (`sandbox-exec`) and runs in CI; next:
   - real runs on a Mac;
   - Windows through WSL2, tested;
   - then native Windows with PowerShell.
4. **Integrations.** The plugin (Claude Code, Codex, Copilot), the Gemini CLI extension and `hank mcp` exist; next:
   - real runs with each agent, beyond Claude Code;
   - `hank cost` for Codex's session logs.
5. **Code quality of small models.** Lesson lines, linter rules in the checks and a self-review of the diff. Each is
   measured on tasks it was not written for. Done in issue #12: the project's own formatter runs after each edit; the
   guards look at the effect of a step, not the shape of its command; a command that puts changed files back to an older
   version is named, with a saved copy to restore. On `bench/` before and after: 20/20 runs passed in each, the cost
   within the spread between runs (docs/EVIDENCE.md). The self-review of the diff is `self_review: true` (#17).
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
