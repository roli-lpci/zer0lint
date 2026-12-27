"""mem0 1.x and 2.x take different search()/get_all() arguments; both must work."""

import os

import pytest
from typer.testing import CliRunner

os.environ.setdefault("MEM0_TELEMETRY", "False")  # read once, when mem0 is first imported

from zer0lint import cli, orchestrator  # noqa: E402
from zer0lint.tester import cleanup_test_memories  # noqa: E402


class _Store:
    """Keeps every added fact. The subclasses copy the read signatures of each mem0 major."""

    page = 100

    def __init__(self, facts_per_add=1):
        self.rows = {}
        self.facts_per_add = facts_per_add

    def add(self, text, *, user_id=None):
        for _ in range(self.facts_per_add):
            mem_id = str(len(self.rows))
            self.rows[mem_id] = {"id": mem_id, "memory": text, "user_id": user_id}

    def delete(self, memory_id):
        self.rows[memory_id]["user_id"] = None

    def left(self):
        return [r for r in self.rows.values() if r["user_id"]]

    def _read(self, user_id, limit):
        assert user_id
        return {"results": [r for r in self.rows.values() if r["user_id"] == user_id][:limit]}


class Mem0V1(_Store):
    def search(self, query, *, user_id=None, limit=100, filters=None):
        return self._read(user_id, limit)

    def get_all(self, *, user_id=None, filters=None, limit=100):
        return self._read(user_id, limit)


class Mem0V2(_Store):
    def search(self, query, *, top_k=20, filters=None, **kwargs):
        if "user_id" in kwargs:
            raise ValueError("Top-level entity parameters are not supported in search()")
        return self._read(filters["user_id"], top_k)

    def get_all(self, *, filters=None, top_k=20, **kwargs):
        if "user_id" in kwargs:
            raise ValueError("Top-level entity parameters are not supported in get_all()")
        return self._read(filters["user_id"], top_k)


@pytest.mark.parametrize("store_class", [Mem0V1, Mem0V2])
def test_check_scores_and_cleans_up_on_each_mem0_major(monkeypatch, store_class):
    store = store_class()
    monkeypatch.setattr(orchestrator, "_make_memory", lambda *a, **k: store)

    result = orchestrator.run_check(base_config={"llm": {}}, wait_seconds=0)

    assert (result["status"], result["score"], result["failures"]) == ("HEALTHY", 5, [])
    assert (result["cleanup"]["deleted"], result["cleanup"]["failed"]) == (5, 0)
    assert store.left() == []


def test_cleanup_deletes_more_than_one_page():
    store = Mem0V2(facts_per_add=45)
    store.add("one fact that extraction split into many", user_id="u")

    receipt = cleanup_test_memories(store, user_id="u")

    assert (receipt["attempted"], receipt["deleted"], receipt["failed"]) == (45, 45, 0)
    assert store.left() == []


def test_unreadable_store_is_reported_as_failed_cleanup(monkeypatch, tmp_path):
    store = Mem0V2()

    def unreadable(**kwargs):
        raise RuntimeError("store offline")

    store.get_all = unreadable
    monkeypatch.setattr(orchestrator, "_make_memory", lambda *a, **k: store)
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    config = tmp_path / "config.json"
    config.write_text('{"llm": {}}')

    receipt = cleanup_test_memories(store, user_id="u")
    output = CliRunner().invoke(cli.app, ["check", "--config", str(config)]).output

    assert (receipt["attempted"], receipt["deleted"], receipt["failed"]) == (0, 0, 1)
    assert "Cleanup: FAILED" in output
    assert "store offline" in output
    assert "0/0" not in output


def test_check_against_installed_mem0(monkeypatch, tmp_path):
    """Use the real mem0 package, if installed, so a changed signature shows up here."""
    pytest.importorskip("mem0")
    pytest.importorskip("qdrant_client")
    monkeypatch.setenv("OPENAI_API_KEY", "unused")
    config = {
        "vector_store": {
            "provider": "qdrant",
            "config": {"collection_name": "m", "path": str(tmp_path / "qdrant")},
        },
        "history_db_path": str(tmp_path / "history.db"),
    }
    make_memory = orchestrator._make_memory
    made = []

    def make_offline_memory(*args, **kwargs):
        memory = make_memory(*args, **kwargs)
        add = memory.add
        # Skip the LLM and use one constant embedding: only the store calls matter here.
        memory.add = lambda text, user_id: add(text, user_id=user_id, infer=False)
        monkeypatch.setattr(memory.embedding_model, "embed", lambda *a, **k: [1.0] * 1536)
        made.append(memory)
        return memory

    monkeypatch.setattr(orchestrator, "_make_memory", make_offline_memory)

    result = orchestrator.run_check(base_config=config, wait_seconds=0)

    assert (result["status"], result["failures"]) == ("HEALTHY", [])
    assert (result["cleanup"]["deleted"], result["cleanup"]["failed"]) == (5, 0)
    assert made[0].vector_store.list()[0] == []
