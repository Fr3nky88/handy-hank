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
- **effort**: the reasoning levels the chat template takes, when the server reports its template (llama.cpp's
  `/props`); else which request field makes the model think less (see below).
- **send_reasoning**: whether the chat template renders the reasoning Hank sends back — two POSTs of the same short
  history, without then with the reasoning, in the field the server returned it in; growth in prompt tokens says it
  keeps it. With `auto`, the default, a run makes the same measure itself. The reasoning Hank keeps is the reply's
  `reasoning_content` or `reasoning`, and it goes back under the same key ([by server](#reasoning-fields-by-server)).
- **vision**: one request with a small inline image and max_tokens 1 — does the server accept images?
- **context**: where the context size is read from (table below).
- **quantization**: what the server reports about the loaded model's quantization.

## Context

The context size comes from `context_tokens` in the config when set, else from the server — one table row per server,
tried in order, stopping at the first that reports a context. Every request carries the model's API key (the
variable named by `api_key_env`) when it is set: routers and hosted providers answer only with it.

| Server | Where it is read |
| --- | --- |
| LM Studio | GET /api/v0/models/<id> `loaded_context_length` (a loaded model only) |
| llama.cpp | GET /props `default_generation_settings.n_ctx` |
| Ollama | POST /api/show, `num_ctx` in `parameters`, else `model_info`'s `*.context_length` (the model's own size: Ollama may load it with less) |
| vLLM and routers | GET /v1/models — the entry whose id is the model; the first number among `context_length`, `context_window`, `max_model_len`, `max_input_tokens` and `top_provider.context_length` (an entry without any of them is not an answer) |
| LiteLLM's proxy | GET /model/info — the entry whose model_name is the model; its `model_info.max_input_tokens` |

Otherwise set `context_tokens` in the config. Under 32768 tokens is a warning. A configured `context_tokens` that is
larger than what the server reports is a warning too.

## Routers and hosted providers

A router or a hosted provider (OpenRouter, Groq, Together, LiteLLM's proxy) is configured like any other model. `url`
is its chat completions endpoint, and `api_key_env` names the environment variable that holds the key:

```yaml
models:
  qwen4:
    url: https://openrouter.ai/api/v1/chat/completions
    model: qwen/qwen4-35b-a3b
    api_key_env: OPENROUTER_API_KEY
    profile: small
```

- **Context:** Hank reads it from the provider's model list, with the key (the table above). When the provider does
  not list it, set `context_tokens`.
- **Cost and cache:** the cost and the cached tokens the provider reports with each reply add up per run. `hank stats`
  shows them as `cost` and `cached_tokens`, and the report puts them on the line of the model's requests.
- **Privacy:** a task with `private: true` refuses such a model: it is not local.
- **Measured:** Qwen4-35B through OpenRouter passed the bench's 7 tasks twice, like inkling-2-mini on this machine, in
  an eighth of the time ([EVIDENCE](EVIDENCE.md), "A hosted model through a router").

## Thinking effort

Measured (see [EVIDENCE](EVIDENCE.md)): on LM Studio the top-level reasoning_effort "none" turned the reasoning off for
spark-x2.5-4b, minicpm5-2b and qwen3.8-27b, which still called the tool (about 5x fewer tokens); "low",
chat_template_kwargs {enable_thinking: false} and think: false did nothing measurable. On inkling-2-mini no request field
changed the thinking; a line "Thinking effort level: 0.2" in the system prompt halved it on a small coding request (two
runs each, a hint), and did nothing on a 3D prompt. The doctor tries the fields in order — reasoning_effort,
chat_template_kwargs {enable_thinking: false}, think: false, reasoning {effort: none} — at half the probe's completion
tokens, and reports the first that still calls the tool without being cut off.

A chat template can take levels itself. Qwen4's checks `reasoning_effort` against xhigh, high, low and off, uses high
when none is given, and puts the line "Reasoning effort is set to <level>." at the top of the prompt: a level, not a
token budget. llama.cpp's server reports its template in `/props`, so the doctor reads the levels and the default
there, says which level the model's extra_body sets, and sends no request. Set a level in the model's extra_body:
`chat_template_kwargs: {reasoning_effort: xhigh}` (llama.cpp's server also passes a top-level `reasoning_effort` to the
template).

## send_reasoning

Measured on inkling-2-mini through LM Studio: `reasoning_content` sent back reaches the model (+470 prompt tokens for
about 420 tokens of reasoning), so Hank runs it with `send_reasoning: true`. The doctor learns this by sending the same
short history twice — without then with the reasoning — and comparing the prompt tokens; a growth of at least 100
says the chat template renders it.

`send_reasoning: auto`, the default, spares the setting: the first time a run would send the model's reasoning
back, Hank makes the same two requests (max_tokens 1) and sends it from then on only if the prompt grew by at
least 100 tokens. The run's events record the result (`send_reasoning`, with the growth). A failed measure
counts as off; `true` and `false` skip it. It matters: on 2026-12-08 Qwen4 GSQ on llama.cpp built the
sqlite-extras feature right 4 times out of 4 with its reasoning sent back, and 0 out of 6 without (its
template renders every earlier turn without it as an empty think block, and the model then thinks little).

OpenRouter returns the reasoning in `reasoning`, and Hank keeps that field too (before, it kept only
`reasoning_content`, so `auto` never had anything to send there). Measured on 2026-12-08 with qwen/qwen4-35b-a3b
(provider Makora): the reasoning of an earlier turn adds 480 prompt tokens whether it goes back as
`reasoning_content`, `reasoning` or `reasoning_details`, the same growth as on llama.cpp, so `auto` turns it on.

### Reasoning fields by server

Servers differ in the field they return the reasoning in, and in the field they read back: Ollama's OpenAI-compatible
endpoint reads only `reasoning`, and drops `reasoning_content` without an error. So Hank sends the reasoning back under
the key it came in, and its measure uses that key too. What each server's documentation or source code said on
2026-12-08 (a Hank research run on Qwen4 through OpenRouter, every quote checked on its page; the rows that say
"measured" were measured here):

| Server | Returns it in | Reads it back | Source |
| --- | --- | --- | --- |
| llama.cpp | `reasoning_content` (`--reasoning-format`) | `reasoning_content`, when the chat template keeps reasoning (since January 2026); measured: +480 prompt tokens with Qwen4 GSQ | [server README](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md), [PR #18994](https://github.com/ggml-org/llama.cpp/pull/18994) |
| vLLM | `reasoning` (`--reasoning-parser`) | `reasoning`, and `reasoning_content` renamed to it (since May 2026) | [reasoning outputs](https://docs.vllm.ai/en/latest/features/reasoning_outputs/), [PR #42664](https://github.com/vllm-project/vllm/pull/42664) |
| SGLang | `reasoning_content` (`--reasoning-parser`) | either, passed to the chat template | [separate reasoning](https://docs.sglang.io/docs/advanced_features/separate_reasoning), [protocol.py](https://github.com/sgl-project/sglang/blob/main/python/sglang/srt/entrypoints/openai/protocol.py) |
| LM Studio | `reasoning_content`; `reasoning` for gpt-oss | not documented; measured: +470 prompt tokens with inkling-2-mini | [API changelog](https://lmstudio.ai/docs/developer/api-changelog) |
| Ollama, `/v1` | `reasoning` (`message.thinking` on its native `/api/chat`) | `reasoning` only, when the template renders `.Thinking`; `reasoning_content` is dropped | [openai.go](https://github.com/ollama/ollama/blob/main/openai/openai.go), [thinking](https://docs.ollama.com/capabilities/thinking) |
| TGI | inside the content | nothing: its messages have no such field | [router/src/lib.rs](https://github.com/huggingface/text-generation-inference/blob/main/router/src/lib.rs) |
| OpenRouter | `reasoning` (and `reasoning_details`) | `reasoning`, `reasoning_details` or `reasoning_content`; measured: +480 with Qwen4 through Makora | [reasoning tokens](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens) |
| DeepSeek API | `reasoning_content` | ignored without tools; with tools required in every later request, else error 400 | [thinking mode](https://api-docs.deepseek.com/guides/thinking_mode/) |
| Fireworks AI | `reasoning_content` | required for interleaved thinking; ignored by models without it | [reasoning](https://docs.fireworks.ai/guides/reasoning) |
| Together AI | `reasoning` or `reasoning_content`, by model | "under the same key" | [reasoning](https://docs.together.ai/docs/inference/chat/reasoning) |
| Groq | `reasoning` (`reasoning_format: parsed`) | `reasoning` is the only field its request documents | [reasoning](https://console.groq.com/docs/reasoning), [OpenAI compatibility](https://console.groq.com/docs/openai) |
| LiteLLM proxy | `reasoning_content` | documented only for Anthropic's `thinking_blocks` | [reasoning content](https://docs.litellm.ai/docs/reasoning_content) |

Not tried with Hank: the DeepSeek API with tools. Its documentation refuses a request whose earlier tool-calling turn
lacks its reasoning, and the first request of the measure is such a request, so `auto` should come out off there: set
`send_reasoning: true` for it. Hank still drops the reasoning of turns before the last user message (a foreman answer,
a nudge), and whether the API accepts that is untested.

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
