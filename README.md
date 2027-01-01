<div align="center">

<h1>zer0lint</h1>

zer0lint checks whether facts survive a memory system's add/search round trip. With a local mem0 config, it can compare a replacement extraction prompt and apply it after a clean improvement.

zer0lint is developed by [Hermes Labs](https://hermes-labs.ai).

Hermes Labs is an agentic infrastructure company building the reliability layer for autonomous systems.

[![CI](https://github.com/hermes-labs-ai/zer0lint/actions/workflows/ci.yml/badge.svg)](https://github.com/hermes-labs-ai/zer0lint/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/zer0lint.svg)](https://pypi.org/project/zer0lint/)
[![Python](https://img.shields.io/pypi/pyversions/zer0lint.svg)](https://pypi.org/project/zer0lint/)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

</div>

`zer0lint` injects known facts and reports which ones come back. In mem0 config mode, it can compare your configured extraction prompt with a technical-fact prompt before changing the config. HTTP add/search mode measures fact survival but cannot isolate extraction or test a changed prompt.

**Used zer0lint 0.3.0 or 0.4.0?** Do not run `memory.delete_all(user_id=...)` or delete whole `_check`, `_baseline` or `_improved` collections, as their READMEs suggested. Do not open a local qdrant store, mem0's default, before steps 1 and 2: mem0 before 1.0.8 deletes the whole folder when it opens it without `"on_disk": true`.

1. **Copy the store folder while no program is using it.** For local qdrant, it is the `path` in the `vector_store` part of your mem0 config, or `/tmp/qdrant` if you set none. For another store, make a backup its usual way. Do not start your program again until step 2 is done.
2. **Make a local qdrant store safe to open:** set `"on_disk": true` in its `vector_store.config`, or upgrade mem0 to 1.0.8 or later, in every program that uses the store. Do this before you open a restored backup too.
3. **Delete leftover test facts one by one** with `memory.delete(memory_id=...)`. See [Side Effects & Recovery](#side-effects--recovery).
4. **If you already ran `delete_all` on mem0 0.1.118 or 1.0.0 to 1.0.5,** it emptied the whole collection, including other users' memories. Restore missing memories from a separate backup, older than that call, without overwriting newer ones. zer0lint cannot restore them.

Use zer0lint when you recognize one of these:

- "mem0 says add worked, but the agent still forgets the important part."
- "Search returns something, but not the specific fact I stored."
- "We switched models and memory quality got worse for no obvious reason."
- "Our retrieval benchmark looks fine, but the batch behavior is still wrong."
- "I need to know whether facts survive before I tune extraction or retrieval."

```bash
# For mem0 config mode, on mem0 1.x or 2.x (includes the mem0 dependency, needs git)
# On Python 3.9, add "mem0ai<2" to the end of this command
pip install "zer0lint[mem0] @ git+https://github.com/roli-lpci/zer0lint@777c9a3449d8872007a455d66900cea3d2cc9ffe"
# For the example config below: chroma as the store, Ollama for both models
pip install chromadb ollama
```

This installs zer0lint 0.4.1 from GitHub because 0.4.1 is not on PyPI yet. PyPI has 0.4.0, which fails on mem0 2.x and needs mem0 1.x: `pip install "zer0lint[mem0]" "mem0ai>=1.0.8,<2"`.

```bash
zer0lint check --config ~/.mem0/config.json
```

No mem0 config yet? Start from the [example config](#config-format).

```text
Score  : 0/5 (0%) — CRITICAL
For a mem0 config, run zer0lint generate to test a prompt change.
```

**When To Use It**

Use `zer0lint` when an add call succeeds but your agent later misses concrete facts. A low HTTP score tells you to investigate extraction and search separately; a low mem0 score gives you a prompt candidate to test.

**When Not To Use It**

Do not use `zer0lint` to pinpoint an HTTP pipeline stage, troubleshoot an API outage, or prove that one prompt fix generalizes to every memory pipeline.

## The Problem

The failure can be subtle. `add()` may return results while extraction drops the specific facts your agent needs; on some model and backend combinations it raises an error instead. Either way, the useful question is whether the fact survives a real add/search round trip.

zer0lint injects known facts and checks how many survive the round trip. The illustrative output below shows missing facts; inspect the underlying backend to learn whether extraction, indexing, or search lost them:

```
Score  : 0/5 — CRITICAL
  ⚠  Model upgrade: We switched from gpt-3.5-turbo to gpt-4o-mini...
  ⚠  API endpoint: The API service runs on port 8421 with TLS 1.3...
  ⚠  CI status: CI pipeline passed at commit a3f8c12...
  ⚠  Configuration: Auth tokens expire after 3600 seconds...
  ⚠  Version update: Updated Redis cluster to v7.2.4...
```

---

## Quick Start

Install zer0lint as shown above, then:

```bash
# Step 1: diagnose
zer0lint check --config ~/.mem0/config.json

# Step 2: compare prompts without writing a config change
zer0lint generate --config ~/.mem0/config.json --dry-run

# Apply only if the comparison improves enough
zer0lint generate --config ~/.mem0/config.json
```

In mem0 config mode, your original config is backed up (timestamped) before any changes are written.

### HTTP add/search mode

Not using mem0? Use HTTP mode if your service accepts `POST` JSON with `text` and `user_id` at its add endpoint, and `text`, `limit`, and `user_id` at its search endpoint:

```bash
# Point at a server that implements the documented JSON contract
zer0lint check --add-url http://localhost:19420/add --search-url http://localhost:19420/recall_b

# A low score means facts did not survive this round trip. Inspect extraction and
# search in the backend separately; HTTP mode cannot test a changed prompt.
```

The exact request and response contract is below. Other products may need an adapter; their names alone do not establish compatibility.

---

## What It Does

### `zer0lint check`

Injects 5 synthetic technical facts into your selected backend, then measures round-trip recall. Uses your existing backend and credentials. A low score can reflect extraction, indexing, or search. Request errors produce `INCONCLUSIVE` and a nonzero exit code.

```
zer0lint v0.4.1 — fact-survival check
Config : ~/.mem0/config.json
Model  : mistral:7b
Prompt : default (mem0 built-in)

Error in new_retrieved_facts: Unterminated string starting at: line 1 column 10 (char 9)
Error in new_retrieved_facts: Expecting ',' delimiter: line 1 column 13 (char 12)

[CHECK] Using model: mistral:7b
[CHECK] Testing with 5 synthetic facts...
[CHECK] Score: 0/5 (0%) — CRITICAL
  ⚠  Model upgrade: We switched from gpt-3.5-turbo to gpt-4o-mini...
  ⚠  API endpoint: The API service runs on port 8421 with TLS 1.3...
  ⚠  CI status: CI pipeline passed on 2026-03-22 at commit a3f8c12...
  ⚠  Configuration: Auth tokens expire after 3600 seconds...
  ⚠  Version update: Updated Redis cluster to v7.2.4...

Score  : 0/5 (0%) — CRITICAL
If this is a mem0 config, run zer0lint generate to test a prompt change.
```

Statuses: **HEALTHY** (≥80%) · **ACCEPTABLE** (60–79%) · **DEGRADED** (40–59%) · **CRITICAL** (<40%)

### `zer0lint generate`

3-phase diagnostic + fix for **mem0 config mode**. Re-tests the prompt on your own config before applying it. If either phase has an add or search error, it reports `INCONCLUSIVE` and makes no config change, even if the re-test scored higher. A clean improvement must reach at least 4/5 facts (or all facts if you requested fewer than 4).

1. **Baseline** — test your current config as-is
2. **Re-test** — apply zer0lint's built-in technical-domain extraction prompt at config level
3. **Apply** — if the re-test scores higher, write the validated prompt to your config (with backup)

Example run shape (your numbers depend on your model and config):

```
[1/3] Baseline — testing current config as-is...
  Baseline score: <n>/5
    ❌ Configuration
    ❌ API endpoint
    ❌ CI status
    ❌ Model upgrade
    ❌ Version update

[2/3] Re-testing with zer0lint technical extraction prompt (config-level)...
  Improved score: <m>/5
    ✅ Configuration
    ✅ API endpoint
    ✅ CI status
    ✅ Model upgrade
    ✅ Version update

[3/3] Applying fix to config (only if the score improved)...
  ✅ Config updated.
  Backup at: ~/.mem0/config.backup.<timestamp>.json
```

---

## Where Extraction Actually Happens

Whether you can pass an extraction prompt at call time depends on your mem0 version:

```python
memory.add("...", user_id="...", prompt="extract technical facts")
```

- **mem0 1.x and 2.0.0** ignore this prompt when they extract facts, and give no error. The instructions must be in the config.
- **mem0 2.0.1 and later** use it instead of the configured instructions, for that call only (an empty prompt is ignored). A prompt that `zer0lint generate` writes to your config does not apply to calls that pass their own `prompt`.

In the config, mem0 2.x uses `custom_instructions` and mem0 1.x uses `custom_fact_extraction_prompt`. zer0lint detects the installed schema and writes the supported field.

When both test phases complete without add/search errors and the new prompt improves enough, zer0lint writes it to the Mem0 config and backs up the original.

---

## Config Format

zer0lint reads a standard mem0 config JSON. This example runs on local models only. It needs `pip install chromadb ollama`, a running [Ollama](https://ollama.com), and both models:

```bash
ollama pull mistral:7b
ollama pull nomic-embed-text
```

Save it as `~/.mem0/config.json`, and change `path` to a full path on your machine. mem0 does not expand `~` there; it would create a folder named `~` in the current directory.

```json
{
  "llm": {
    "provider": "ollama",
    "config": {
      "model": "mistral:7b",
      "ollama_base_url": "http://localhost:11434"
    }
  },
  "embedder": {
    "provider": "ollama",
    "config": {
      "model": "nomic-embed-text",
      "ollama_base_url": "http://localhost:11434"
    }
  },
  "vector_store": {
    "provider": "chroma",
    "config": {
      "collection_name": "my_agent_memory",
      "path": "/home/you/.mem0/chroma"
    }
  }
}
```

If you leave out `embedder`, mem0 uses OpenAI embeddings and needs `OPENAI_API_KEY`.

After `zer0lint generate`, it adds:

```json
{
  "custom_instructions": "You are a Technical Memory Organizer..."
}
```

On an older installed Mem0 schema, zer0lint preserves compatibility by writing the legacy `custom_fact_extraction_prompt` field instead.

For other backends, use the HTTP mode only when their endpoints meet the documented JSON contract. The Mem0 config fix does not apply to them.

---

## What zer0lint Checks

zer0lint injects synthetic technical facts into your memory instance, then measures how many survive the add/search round trip. It reports a score, a percentage, a status, and per-fact pass/fail. The result cannot identify a failing pipeline stage on its own.

Smaller models that struggle to emit well-formed structured JSON are the common failure case: the default extraction prompt can produce malformed output (`Unterminated string`, `Expecting ',' delimiter`) and silently drop facts. `zer0lint generate` proposes a stronger extraction prompt, re-runs the same check, and only writes the new prompt to config if the score improves — so any improvement is validated on your own model and config, not asserted.

---

## How It Works

zer0lint borrows the LLM you already have configured in your mem0 config. No new API keys, no new models, no cloud calls beyond what you already use.

In Mem0 config mode, it injects known facts, compares their survival under the current config and a technical-fact prompt, then writes that prompt only if the score improves enough. Your original config is backed up before the change. HTTP mode only runs the baseline check.

---

## Side Effects & Recovery

zer0lint writes to your real backend to run its check. Here's exactly what happens and how to undo it.

**What gets written**

- **mem0 mode:** synthetic test facts are added under a suffixed collection name (`<your_collection>_check`, `_baseline`, `_improved`) and a fresh per-run `user_id`, not your production namespace. If your config has no `vector_store.config` section, there is no suffix: the facts go into the collection mem0 normally uses (`mem0` by default), separated from your memories only by that `user_id`. zer0lint stops before it writes anything if that `user_id` already holds memories or if it cannot read the store. The ID is random for each run. If another program writes under exactly that ID during the run, zer0lint cannot tell it apart and deletes that too.
- **HTTP mode:** synthetic test facts are added under a per-run random `user_id` (e.g. `zer0lint_a1b2c3d4`) via your configured add endpoint. There is no collection suffixing — isolation depends entirely on your backend actually scoping by `user_id`.
- **Config writes:** `zer0lint generate` only writes to `--config` when the re-tested prompt scores higher than baseline, and always creates a timestamped backup first (`config.backup.<ISO timestamp>`). With local qdrant, follow steps 1 and 2 under Recovery before you restart your agent, and read "Config changes" there before you copy the backup back.

**Cleanup — and how you know it happened**

After each phase, zer0lint attempts to delete the test facts it just wrote and returns a machine-readable receipt:

```json
{"mode": "delete", "user_id": "zer0lint_check", "attempted": 5, "deleted": 5, "failed": 0, "errors": []}
```

- `attempted` — test memories found for that isolated `user_id`
- `deleted` — how many were actually removed
- `failed` / `errors` — anything that didn't clean up, with the reason. If zer0lint cannot read the store during cleanup, at the start or partway through, `failed` is at least 1 and the command prints `FAILED, could not read the store`

A failed cleanup does not change the exit code: `check` still exits with 0 when the score is HEALTHY. Scripts should check `failed` too.

`zer0lint check -v` and `zer0lint generate` print this receipt for every phase; `run_check()`/`run_generate()` also return it under `result["cleanup"]`, so you can assert on it in your own scripts instead of trusting a log line.

**HTTP mode does not delete.** The generic HTTP adapter only implements the documented add/search contract — it has no way to know your backend's delete endpoint. Isolation there relies entirely on the per-run random `user_id`; the receipt reports `"mode": "isolated_no_delete"` so this is explicit rather than a silent gap. If your backend doesn't scope reads by `user_id`, test facts persist — check your backend's data for the printed `user_id` if you need to remove them manually.

**Recovery**

Before you open the store to look for, delete or restore memories, do these steps in order. mem0 before 1.0.8 deletes the whole local qdrant folder when it opens it without `"on_disk": true`.

1. **Copy the store folder while no program is using it.** For local qdrant, it is the `path` in the `vector_store` part of your mem0 config, or `/tmp/qdrant` if you set none. For another store, make a backup its usual way. Do not start your program again until step 2 is done.
2. **Make a local qdrant store safe to open:** set `"on_disk": true` in its `vector_store.config`, or upgrade mem0 to 1.0.8 or later, in every program that uses the store. Do this before you open a restored backup too.

Then:

- Config changes: stop every program that uses the store. If the backup config points to another store, back that store up first. Then copy the config back (`cp <backup_path> <original_config_path>`), which can remove `"on_disk": true`. For local qdrant, set it in the restored config before anything opens the store, or upgrade every program that uses the store to mem0 1.0.8 or later.
- Leftover mem0 test data: identify the test memories in your backend and delete them individually with `memory.delete(memory_id=<id>)`. Do not delete whole collections, and do not use `memory.delete_all(user_id=...)`: on mem0 0.1.118 and 1.0.0 to 1.0.5 it empties the whole collection, including other users’ memories. If you already ran it there, restore missing memories from a separate backup, older than that call, without overwriting newer ones. When cleanup fails, the command prints the test `user_id` and the ID of each memory it tried to delete and could not. More may remain: mem0 lists at most 100 (1.x) or 20 (2.x) memories per call, and none can be named if the store cannot be read. After an interrupted run, look for `user_id`s that start with `zer0lint_`.
- Leftover HTTP-mode test data: search your backend for the `user_id` zer0lint printed and remove those entries through your backend's own tooling.

zer0lint never contacts a real memory store outside of the one you explicitly point it at with `--config`, `--add-url`, or `--search-url`.

---

## Installation

```bash
# HTTP mode (no extra dependencies)
pip install zer0lint

# mem0 config mode, until 0.4.1 is on PyPI (on Python 3.9, add "mem0ai<2")
pip install "zer0lint[mem0] @ git+https://github.com/roli-lpci/zer0lint@777c9a3449d8872007a455d66900cea3d2cc9ffe"

# From source
git clone https://github.com/hermes-labs-ai/zer0lint
cd zer0lint
pip install -e .
```

**Requirements:** Python 3.9+. For mem0 config mode: the `mem0` extra, plus the client libraries for your vector store and models if mem0 does not install them (mem0 installs those for qdrant and OpenAI, not for chroma or Ollama). The extra needs mem0 1.0.8 or later: older versions delete a local qdrant folder, with all memories in it, when it is opened without `"on_disk": true`. If such a version is still installed, zer0lint stops before it opens that store. On Python 3.9, also pin `"mem0ai<2"`: the only mem0 2.x release that installs there fails to import its qdrant store. For HTTP mode: no extra dependencies.

---

## Supported Systems

The HTTP adapter works with services that implement its JSON add/search request contract. It normalizes several response shapes (`results`, `hits`, `memories`, plain lists, and `text`/`content`/`memory` keys). It does not configure extraction or delete test facts.

| System | Mode | Notes |
|---|---|---|
| mem0 1.x and 2.x | `--config` flag | Config mode; covered by tests |
| HTTP memory API | `--add-url` + `--search-url` | Works if endpoints follow the add/search contract below |

The HTTP contract the adapter expects is documented in `zer0lint/http_adapter.py`.

---

## Limitations / What It Does Not Do

Grounded in what the code actually does:

- **It is not a semantic-correctness judge.** A fact counts as "recalled" when one of its keywords appears in the recall results (substring match, case-insensitive). It measures survival of identifiable content, not paraphrase quality or factual accuracy.
- **`generate` applies one built-in technical-domain prompt, not a per-domain generated prompt.** The fix it writes is a fixed prompt tuned for technical/agent-workspace facts. It is not adapted to your specific domain, and it is only written when the re-test scores higher than the baseline on your own model and config.
- **Synthetic test facts are technical/research-flavored.** `check` and `generate` inject facts from the `technical` and `research` sets. If your workload is medical, legal, or financial, the score reflects those technical facts, not your domain.
- **HTTP mode does not clean up after itself.** It isolates test data with a per-run random `user_id` rather than deleting it. If your backend ignores `user_id`, test facts may persist in the store. mem0 mode does delete its test facts after each phase and reports a pass/fail receipt — see [Side Effects & Recovery](#side-effects--recovery).
- **It does not pinpoint retrieval, extraction, embeddings, or vector-store failures.** It checks end-to-end fact survival. A passing score on these synthetic facts does not establish production recall quality.
- **One improving re-test does not imply generalization.** A higher score on the synthetic set is evidence the prompt helps your model on those facts — it is not a claim that it fixes every model, domain, or pipeline.

## Part of the Hermes Labs Reliability Stack

zer0lint is one of several open-source [Hermes Labs](https://github.com/hermes-labs-ai) tools for AI reliability. It can check a compatible memory backend's add/search path, or compare extraction prompts in a local mem0 config.

---

## License

Apache 2.0

---

## About Hermes Labs

Hermes Labs is an agentic infrastructure company building the reliability layer for autonomous systems.

Browse the [open-source catalog](https://hermes-labs.ai/open-source) or contact [roli@hermes-labs.ai](mailto:roli@hermes-labs.ai).
