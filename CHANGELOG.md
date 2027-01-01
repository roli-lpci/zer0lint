# Changelog

## Unreleased

## [0.4.1] - not released yet

**If you used 0.3.0 or 0.4.0:** do not run `memory.delete_all(user_id=...)` or
delete whole `_check`, `_baseline` or `_improved` collections, as their READMEs
suggested. Before you open or restore a local qdrant store, copy its folder while
no program is using it, then set `"on_disk": true` or upgrade mem0 to 1.0.8 or
later in every program that uses it: older versions delete the whole folder when
they open it without that setting. Copying a config backup back can remove the
setting: stop those programs first, and set it again before they start. After
that, delete leftover test facts one by one with `memory.delete(memory_id=...)`.

On mem0 0.1.118 and 1.0.0 to 1.0.5, `delete_all` empties the whole collection,
including other users' memories. If you ran it there, restore missing memories
from a separate backup without overwriting newer ones.

- `check` and `generate` work with mem0 2.x. mem0 2.0 stopped accepting
  `user_id` as a direct argument to `search()` and `get_all()`, so with
  zer0lint 0.4.0 a mem0 2.x run could report `INCONCLUSIVE` and leave test facts
  behind. mem0 1.x still works.
- `check` and `generate` stop before they open a local qdrant store that the
  installed mem0 would delete. mem0 before 1.0.8 removes the whole folder, with
  all memories in it, when it is opened without `"on_disk": true`; zer0lint then
  reported `HEALTHY`. The `mem0` extra now needs mem0 1.0.8 or later.
- `generate` no longer crashes with `Storage folder ... is already accessed by
  another instance of Qdrant client` when mem0 uses on-disk qdrant, its default
  store. It now closes the baseline store before opening the one for the re-test.
  This also affected mem0 1.x.
- Cleanup now reports a failure when it cannot read the store. Before, it
  printed `Cleanup: 0/0 test memories deleted`, which looked like success. The
  receipt's `failed` count includes this case.
- `check` and `generate` no longer delete anything before a mem0 phase. They use a
  test user ID with a full random UUID and stop, without writing, if that ID
  already holds memories or the store cannot be read. Test facts are deleted one
  by one, also when a phase fails or is interrupted with Ctrl-C.
- The README no longer recommends `memory.delete_all(user_id=...)` or deleting
  whole collections for leftover test facts, and says how to open an old local
  qdrant store and how to copy a config backup back safely.
- When cleanup fails, the command prints the test user ID and the ID of each
  memory it tried to delete and could not, also after Ctrl-C.
- Cleanup lists the store again until nothing new comes back, so it is not
  limited to the first page of results (100 memories in mem0 1.x, 20 in 2.x).
  If a whole page cannot be deleted, it does not see the ones after it.
- The README's example mem0 config now runs without an OpenAI key: it names a
  local embedder. The README lists the packages and models the example needs,
  and says to give chroma a full path, because mem0 does not expand `~`.
- The README says that Python 3.9 needs `mem0ai<2` for the qdrant store.
- The README and the skill file said that `memory.add(..., prompt=...)` has no
  effect on extraction. That is true for mem0 1.x and 2.0.0. From mem0 2.0.1 on,
  it replaces the configured instructions for that call.

If you ran 0.4.0 or earlier against mem0 2.x, test facts may remain in your
store, under user IDs that start with `zer0lint_`:

- If your mem0 config has a `vector_store.config` section, they are in the
  collections named `<your_collection>_check`, `_baseline`, and `_improved`.
- If it does not, they are in the collection mem0 normally uses (`mem0` by
  default), next to your own memories.

First follow the steps at the top of this entry. Then delete the facts one by one
with `memory.delete(memory_id=<id>)`, not with `memory.delete_all(user_id=...)`.

## 0.4.0

- HTTP `generate` now rejects add/search endpoints before writing any test
  facts. Those endpoints cannot accept the changed extraction prompt, so the
  previous before/after comparison was invalid.
- `check` now reports add/search errors as `INCONCLUSIVE` with a nonzero exit
  code; low fact-survival scores also give nonzero exit codes for scripts.
- Mem0 `generate` runs a comparison after a baseline add/search error, but
  reports `INCONCLUSIVE` and never writes the config when either phase errors.
- Mem0 checks use a fresh user ID per run so concurrent diagnostics cannot
  delete each other's test facts.
- The synthetic technical checks now match distinctive fact values instead of
  passing on generic words such as “API” or “model.”
- Documentation and metadata distinguish Mem0 prompt comparison from HTTP
  round-trip checks.
- `.zenodo.json` now matches the release version, as do `CITATION.cff` and
  `pyproject.toml`. The 0.3.0 Zenodo record (10.5281/zenodo.22315878) was
  archived as version 0.2.1 because this file was stale then.

## 0.3.0

Problem: `check` and `generate` wrote synthetic test facts into a real mem0
store to measure extraction survival, but never removed them and gave no
signal about what was left behind — every run silently accumulated test data
with no receipt to audit or clean up against.

- `check` and `generate` now delete the test facts they write in mem0 mode
  after each phase and return a machine-readable cleanup receipt
  (`attempted`/`deleted`/`failed`/`errors`) instead of leaving test data
  behind with no record of what happened. Printed on `check -v` and
  `generate`, and returned under `result["cleanup"]` for scripting.
- HTTP mode still cannot delete (the generic add/search contract has no
  delete endpoint) — the receipt now reports this explicitly as
  `"mode": "isolated_no_delete"` rather than silently doing nothing, and
  isolation still depends entirely on the backend scoping reads by the
  per-run random `user_id`.
- Added a regression test against the actually-installed Mem0 `MemoryConfig`
  (not just fakes) to catch upstream schema drift immediately.
- Added a generic, disposable local HTTP fixture (`tests/http_fixture.py`)
  and adapter tests (`tests/test_http_adapter.py`) that exercise HTTP mode
  end-to-end without contacting a real memory store.
- Documented exact write/cleanup side effects and recovery steps in the
  README under "Side Effects & Recovery."

## 0.2.4

- Use Mem0's current `custom_instructions` field while retaining compatibility
  with older schemas that require `custom_fact_extraction_prompt`.
- Preserve the configured extraction prompt during baseline diagnostics and
  replace it only when an explicit override is tested or applied.
- Add regression coverage for current and legacy Mem0 configuration behavior.

## 0.2.3

- Add HTTP response-shape compatibility for common add/search memory APIs.
- Isolate HTTP diagnostic runs by user ID, including separate baseline and improved phases for `generate`.
- Add tests for HTTP isolation and a CI workflow across Python 3.9–3.13.
- Clarify first use, HTTP-mode limits, and the distinction between extraction diagnostics and retrieval health.
- Add release guards that require a matching `v<version>` tag, matching package metadata, expected artifacts, and a clean wheel install before PyPI publishing.

## 0.2.1

- Release universal HTTP mode.
