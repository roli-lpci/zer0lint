# Changelog

## Unreleased

## [0.4.1] - 2026-12-27

- `check` and `generate` work with mem0 2.x. mem0 2.0 stopped accepting
  `user_id` as a direct argument to `search()` and `get_all()`, so with
  zer0lint 0.4.0 every mem0 2.x run reported 0/5 `INCONCLUSIVE` and left its
  synthetic facts in the store. mem0 1.x still works.
- `generate` no longer crashes with `Storage folder ... is already accessed by
  another instance of Qdrant client` when mem0 uses on-disk qdrant, its default
  store. It now closes the baseline store before opening the one for the re-test.
  This also affected mem0 1.x.
- Cleanup now reports a failure when it cannot read the store. Before, it
  printed `Cleanup: 0/0 test memories deleted`, which looked like success. The
  receipt's `failed` count includes this case.
- Cleanup lists the store again until nothing new comes back, so it is not
  limited to the first page of results (20 memories by default in mem0 2.x).
- The README says that a mem0 config using chroma needs `pip install chromadb`,
  and that Python 3.9 needs `mem0ai<2` for the qdrant store.

If you ran 0.4.0 or earlier against mem0 2.x, test facts may remain in your
store, under user IDs that start with `zer0lint_`:

- If your mem0 config has a `vector_store.config` section, they are in the
  collections named `<your_collection>_check`, `_baseline`, and `_improved`.
  Delete those collections.
- If it does not, they are in the collection mem0 normally uses (`mem0` by
  default), next to your own memories. Keep the collection and delete only the
  memories with those user IDs.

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
