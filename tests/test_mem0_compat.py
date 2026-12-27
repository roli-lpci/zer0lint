"""mem0 1.x and 2.x take different search()/get_all() arguments; both must work."""

import json
import os
from types import SimpleNamespace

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


def test_store_that_becomes_unreadable_is_reported_as_failed_cleanup(capsys):
    store = Mem0V2()
    store.add("a fact", user_id="u")
    get_all, calls = store.get_all, []

    def readable_once(*, filters=None, top_k=20):
        calls.append(filters)
        if len(calls) > 1:
            raise RuntimeError("store offline")
        return get_all(filters=filters, top_k=top_k)

    store.get_all = readable_once

    receipt = cleanup_test_memories(store, user_id="u")
    cli._print_cleanup("Cleanup", receipt)

    assert (receipt["attempted"], receipt["deleted"], receipt["failed"]) == (1, 1, 1)
    assert "Cleanup: FAILED" in capsys.readouterr().out


def test_failed_delete_is_not_reported_as_an_unreadable_store(capsys):
    store = Mem0V2()
    store.add("a fact", user_id="u")

    def locked(memory_id):
        raise RuntimeError("locked")

    store.delete = locked
    cli._print_cleanup("Cleanup", cleanup_test_memories(store, user_id="u"))

    assert "Cleanup: 0/1 test memories deleted (1 failed)" in capsys.readouterr().out


@pytest.fixture
def real_mem0(monkeypatch, tmp_path):
    """The real mem0 package on on-disk qdrant, with no LLM or network."""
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
        # The baseline phase of generate stores nothing, as if extraction had dropped it all.
        keep = kwargs["collection_suffix"] != "baseline"
        memory.add = lambda text, user_id: keep and add(text, user_id=user_id, infer=False)
        monkeypatch.setattr(memory.embedding_model, "embed", lambda *a, **k: [1.0] * 1536)
        made.append(memory)
        return memory

    monkeypatch.setattr(orchestrator, "_make_memory", make_offline_memory)
    return config, made


def test_check_against_installed_mem0(real_mem0):
    """Use the real mem0 package, if installed, so a changed signature shows up here."""
    config, made = real_mem0

    result = orchestrator.run_check(base_config=config, wait_seconds=0)

    assert (result["status"], result["failures"]) == ("HEALTHY", [])
    assert (result["cleanup"]["deleted"], result["cleanup"]["failed"]) == (5, 0)
    assert made[0].vector_store.list()[0] == []


@pytest.mark.parametrize("telemetry", [False, True])
def test_generate_reopens_on_disk_qdrant_of_installed_mem0(
    monkeypatch, tmp_path, real_mem0, telemetry
):
    """On-disk qdrant allows one client per folder, so generate must release the first."""
    config, made = real_mem0
    import mem0.memory.main as mem0_main

    # With telemetry on, mem0 opens a second qdrant folder. Send no events.
    monkeypatch.setattr(mem0_main, "MEM0_TELEMETRY", telemetry)
    monkeypatch.setattr(mem0_main, "mem0_dir", str(tmp_path))
    monkeypatch.setattr(mem0_main, "capture_event", lambda *a, **k: None)
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(config))

    result = orchestrator.run_generate(base_config=config, config_path=config_path, wait_seconds=0)

    assert (result["initial_score"], result["improved_score"]) == (0, 5)
    assert (result["verdict"], result["applied"]) == ("improved", True)
    cleanup = result["cleanup"]["improved"]
    assert (cleanup["deleted"], cleanup["failed"]) == (5, 0)
    assert made[1].vector_store.list()[0] == []


def test_generate_closes_the_first_store_before_opening_the_second(monkeypatch):
    """The same rule without mem0 installed, so CI covers it."""
    open_folders = set()

    def open_client(folder):
        assert folder not in open_folders, f"{folder} is already open"
        open_folders.add(folder)
        return SimpleNamespace(client=SimpleNamespace(close=lambda: open_folders.remove(folder)))

    def make_memory(config, custom_prompt=None, collection_suffix="test"):
        store = Mem0V2(facts_per_add=1 if custom_prompt else 0)
        store.vector_store = open_client("facts")
        store._telemetry_vector_store = open_client("telemetry")
        return store

    monkeypatch.setattr(orchestrator, "_make_memory", make_memory)

    result = orchestrator.run_generate(base_config={"llm": {}}, wait_seconds=0)

    assert (result["initial_score"], result["improved_score"]) == (0, 5)
