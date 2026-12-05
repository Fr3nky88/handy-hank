# Model server setup

`hank doctor` checks the model live through its OpenAI-compatible API — by behaviour, never by the server's or the
model's name. It suggests fixes and never edits the config; what it cannot learn it reports as unknown. Without
arguments it checks one model (the default, or `--model NAME`); with `--all` it checks every configured model first,
then the machine. With `--json` each check names its model in "model" (none for the machine's checks).

## The checks on the model

- **model**: one small chat request with a ping tool — does the server answer, and with the configured model?
- **tool_calls**: did that reply call the tool?
- **reasoning**: where the reasoning comes back (apart from the content in `reasoning_content` or `reasoning`, or inside
  the content as `<think>...</think>`).
- **speed**: one streamed request (the probe's, with `stream: true`): the time to the first token and the tokens per
  second after it, from the usage of the last chunk when the server reports it, else the chunks counted; unknown when
  the server does not stream. The old measure, completion tokens over the probe's seconds, read 17.7 tokens/s for
  inkling-2-mini (79 tokens in 4.5 s), while it generates 31-43 tokens/s on long replies (task 21's log). Measured here
  on 2026-12-05: 40.7 tokens/s, first token in 0.16 s (66 tokens streamed).
- **effort**: which request field makes the model think less (see below).
- **send_reasoning**: whether the chat template renders the reasoning Hank sends back — two POSTs of the same short
  history, without then with `reasoning_content`; growth in prompt tokens says it keeps it.
- **vision**: one request with a small inline image and max_tokens 1 — does the server accept images?
- **context**: where the context size is read from (table below).
- **quantization**: what the server reports about the loaded model's quantization.

## Context

The context size comes from `context_tokens` in the config when set, else from the server — one table row per server,
tried in order, stopping at the first that reports a context:

| Server | Where it is read |
| --- | --- |
| LM Studio | GET /api/v0/models/<id> `loaded_context_length` (a loaded model only) |
| llama.cpp | GET /props `default_generation_settings.n_ctx` |
| Ollama | POST /api/show, `num_ctx` in `parameters`, else `model_info`'s `*.context_length` (the model's own size: Ollama may load it with less) |
| vLLM | GET /v1/models `max_model_len` for the entry whose id is the model |

Otherwise set `context_tokens` in the config. Under 32768 tokens is a warning. A configured `context_tokens` that is
larger than what the server reports is a warning too.

## Thinking effort

Measured (see [EVIDENCE](EVIDENCE.md)): on LM Studio the top-level reasoning_effort "none" turned the reasoning off for
spark-x2.5-4b, minicpm5-2b and qwen3.8-27b, which still called the tool (about 5x fewer tokens); "low",
chat_template_kwargs {enable_thinking: false} and think: false did nothing measurable. On inkling-2-mini no request field
changed the thinking; a line "Thinking effort level: 0.2" in the system prompt halved it on a small coding request (two
runs each, a hint), and did nothing on a 3D prompt. The doctor tries the fields in order — reasoning_effort,
chat_template_kwargs {enable_thinking: false}, think: false, reasoning {effort: none} — at half the probe's completion
tokens, and reports the first that still calls the tool without being cut off.

## send_reasoning

Measured on inkling-2-mini through LM Studio: `reasoning_content` sent back reaches the model (+470 prompt tokens for
about 420 tokens of reasoning), so Hank runs it with `send_reasoning: true`. The doctor learns this by sending the same
short history twice — without then with `reasoning_content` — and comparing the prompt tokens; a growth of at least 100
says the chat template renders it.

## Quantization

Read from LM Studio and Ollama only, never guessed from the model's name. Under 4 bits is a warning — a general caution,
not measured here: inkling-2-mini at IQ3_S (about 3 bits per weight) is Hank's worker and passed the six easy standard
tasks 18 times out of 18 (three runs).

## Vision

One request with a 32x32 image and max_tokens 1; accepted when the server answers with a chat completion. A model that
sees images needs its vision projector (mmproj) loaded; inkling-2-mini runs with it on.

## Speed

From the probe, so it includes prompt processing, and model loading on the first request.

## Servers

LM Studio is the one tested on this machine; llama.cpp, Ollama and vLLM are read through the endpoints above and are not
tested here.
