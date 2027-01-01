"""mem0 1.x and 2.x take different search()/get_all() arguments; both must work."""

import json
import os
import re
import sys
from importlib.metadata import version
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

os.environ.setdefault("MEM0_TELEMETRY", "False")  # read once, when mem0 is first imported

from zer0lint import cli, orchestrator  # noqa: E402
from zer0lint.tester import (  # noqa: E402
    StoreNotReadyError,
    _get_all,
    cleanup_test_memories,
)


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
    get_all = store.get_all

    def unreadable_once_facts_exist(*, filters=None, top_k=20):
        if store.rows:
            raise RuntimeError("store offline")
        return get_all(filters=filters, top_k=top_k)

    store.get_all = unreadable_once_facts_exist
    monkeypatch.setattr(orchestrator, "_make_memory", lambda *a, **k: store)
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    config = tmp_path / "config.json"
    config.write_text('{"llm": {}}')

    output = CliRunner().invoke(cli.app, ["check", "--config", str(config)]).output
    receipt = cleanup_test_memories(store, user_id="u")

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

    output = capsys.readouterr().out
    assert "Cleanup: 0/1 test memories deleted (1 failed)" in output
    assert "still there under user_id 'u':" in output
    assert "delete(0): locked" in output  # names the memory that is still there


@pytest.fixture
def real_mem0(monkeypatch, tmp_path):
    """The real mem0 package on on-disk qdrant, with no LLM or network."""
    pytest.importorskip("mem0")
    pytest.importorskip("qdrant_client")
    monkeypatch.setenv("OPENAI_API_KEY", "unused")
    # mem0 keeps a second qdrant folder here, before 1.0.6 even with telemetry off.
    monkeypatch.setattr("mem0.memory.main.mem0_dir", str(tmp_path))
    config = {
        "vector_store": {
            "provider": "qdrant",
            "config": {
                "collection_name": "m",
                "path": str(tmp_path / "qdrant"),
                "on_disk": True,  # mem0 before 1.0.8 deletes the folder without it
            },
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
    monkeypatch.setattr(mem0_main, "MEM0_TELEMETRY", telemetry, raising=False)
    monkeypatch.setattr(mem0_main, "capture_event", lambda *a, **k: None)
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(config))

    result = orchestrator.run_generate(base_config=config, config_path=config_path, wait_seconds=0)

    assert (result["initial_score"], result["improved_score"]) == (0, 5)
    assert (result["verdict"], result["applied"]) == ("improved", True)
    cleanup = result["cleanup"]["improved"]
    assert (cleanup["deleted"], cleanup["failed"]) == (5, 0)
    assert made[1].vector_store.list()[0] == []


def test_per_call_prompt_overrides_config_only_from_mem0_2_0_1(real_mem0, monkeypatch):
    """The README and SKILL.md say so."""
    config, _ = real_mem0
    from mem0 import Memory

    memory = Memory.from_config({**config, orchestrator.resolve_extraction_prompt_field(): "FROM-CONFIG json"})
    sent = []

    def fake_llm(messages, **kwargs):
        sent.append(str(messages))
        return '{"facts": [], "memory": []}'

    monkeypatch.setattr(memory.llm, "generate_response", fake_llm)
    monkeypatch.setattr(memory.embedding_model, "embed", lambda *a, **k: [1.0] * 1536)
    memory.add("Redis runs v7.2.4", user_id="u", prompt="FROM-CALL json")

    installed = tuple(int(n) for n in re.findall(r"\d+", version("mem0ai"))[:3])
    used, ignored = "FROM-CALL", "FROM-CONFIG"
    if installed < (2, 0, 1):
        used, ignored = ignored, used
    assert used in sent[0]
    assert ignored not in sent[0]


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


RUN_ID = "0123abcd"


@pytest.fixture(params=["mem0 1.x", "mem0 2.x", "installed mem0"])
def shared_store(request, monkeypatch):
    """A store that already holds alice's memory; check gets a predictable run ID."""
    if request.param == "installed mem0":
        config, _ = request.getfixturevalue("real_mem0")
        store = orchestrator._make_memory(config, collection_suffix="check")
    else:
        store = {"mem0 1.x": Mem0V1, "mem0 2.x": Mem0V2}[request.param]()
    store.add("alice likes tea", user_id="alice")
    monkeypatch.setattr(orchestrator, "_make_memory", lambda *a, **k: store)
    monkeypatch.setattr(orchestrator, "uuid4", lambda: SimpleNamespace(hex=RUN_ID))
    return store


def _texts(store, user_id):
    return [m["memory"] for m in _get_all(store, user_id)["results"]]


def test_check_stops_if_its_user_id_already_holds_a_memory(shared_store):
    uid = f"zer0lint_{RUN_ID}_check"
    shared_store.add("not a test fact", user_id=uid)

    with pytest.raises(StoreNotReadyError, match="already holds memories"):
        orchestrator.run_check(base_config={"llm": {}}, wait_seconds=0)

    assert _texts(shared_store, uid) == ["not a test fact"]
    assert _texts(shared_store, "alice") == ["alice likes tea"]


@pytest.mark.parametrize("error", [RuntimeError, KeyboardInterrupt])
def test_failure_on_the_third_add_leaves_only_earlier_memories(shared_store, error):
    add, calls = shared_store.add, []

    def fail_third(text, *, user_id):
        calls.append(text)
        if len(calls) == 3:
            raise error("model down")
        return add(text, user_id=user_id)

    shared_store.add = fail_third

    if error is KeyboardInterrupt:
        with pytest.raises(KeyboardInterrupt):
            orchestrator.run_check(base_config={"llm": {}}, wait_seconds=0)
    else:
        result = orchestrator.run_check(base_config={"llm": {}}, wait_seconds=0)
        assert result["status"] == "INCONCLUSIVE"
        assert (result["cleanup"]["deleted"], result["cleanup"]["failed"]) == (4, 0)

    assert _texts(shared_store, f"zer0lint_{RUN_ID}_check") == []
    assert _texts(shared_store, "alice") == ["alice likes tea"]


def test_check_writes_nothing_if_the_store_is_unreadable(shared_store, monkeypatch, tmp_path):
    def unreadable(**kwargs):
        raise RuntimeError("store offline")

    added = []
    shared_store.get_all = unreadable
    shared_store.add = lambda text, user_id: added.append(text)
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    config = tmp_path / "check.json"
    config.write_text('{"llm": {}}')

    result = CliRunner().invoke(cli.app, ["check", "--config", str(config)])

    assert added == []
    assert result.exit_code == 1
    assert "could not read the store (store offline)" in " ".join(result.output.split())


@pytest.mark.parametrize("store_class", [Mem0V1, Mem0V2])
@pytest.mark.parametrize("phase", ["baseline", "improved"])
def test_generate_stops_if_a_phase_user_id_already_holds_a_memory(monkeypatch, store_class, phase):
    # The baseline store keeps nothing, so generate goes on to the second phase.
    stores = {"baseline": store_class(facts_per_add=0), "improved": store_class()}
    uid = f"zer0lint_{RUN_ID}_{phase}"
    stores[phase].rows["old"] = {"id": "old", "memory": "not a test fact", "user_id": uid}
    monkeypatch.setattr(
        orchestrator, "_make_memory", lambda *a, collection_suffix, **k: stores[collection_suffix]
    )
    monkeypatch.setattr(orchestrator, "uuid4", lambda: SimpleNamespace(hex=RUN_ID))

    with pytest.raises(StoreNotReadyError, match="already holds memories"):
        orchestrator.run_generate(base_config={"llm": {}}, wait_seconds=0)

    assert _texts(stores[phase], uid) == ["not a test fact"]


def test_interruption_with_failed_cleanup_names_the_leftovers(shared_store, capsys):
    add, calls = shared_store.add, []

    def interrupt_third(text, *, user_id):
        calls.append(text)
        if len(calls) == 3:
            raise KeyboardInterrupt
        return add(text, user_id=user_id)

    def locked(memory_id):
        raise RuntimeError("locked")

    shared_store.add, shared_store.delete = interrupt_third, locked

    with pytest.raises(KeyboardInterrupt):
        orchestrator.run_check(base_config={"llm": {}}, wait_seconds=0)

    uid = f"zer0lint_{RUN_ID}_check"
    left = [m["id"] for m in _get_all(shared_store, uid)["results"]]
    printed = capsys.readouterr().err
    assert len(left) == 2
    assert uid in printed
    assert all(f"delete({mem_id}): locked" in printed for mem_id in left)


def test_interrupted_cleanup_names_the_leftovers_known_so_far(shared_store, capsys):
    delete, calls = shared_store.delete, []

    def second_locked_third_interrupted(memory_id):
        calls.append(memory_id)
        if len(calls) == 2:
            raise RuntimeError("locked")
        if len(calls) == 3:
            raise KeyboardInterrupt
        return delete(memory_id=memory_id)

    shared_store.delete = second_locked_third_interrupted

    with pytest.raises(KeyboardInterrupt):
        orchestrator.run_check(base_config={"llm": {}}, wait_seconds=0)

    uid = f"zer0lint_{RUN_ID}_check"
    left = [m["id"] for m in _get_all(shared_store, uid)["results"]]
    printed = capsys.readouterr().err
    assert len(left) == 4
    assert uid in printed
    assert all(mem_id in printed.split() for mem_id in left)
    assert calls[0] not in printed.split()


@pytest.mark.parametrize(
    "mem0_version, vector_store, opens",
    [
        ("1.0.7", None, False),  # mem0's default store is local qdrant
        ("1.0.0", {"provider": "qdrant", "config": {"path": "/x"}}, False),
        ("1.0.7", {"config": {"path": "/x", "on_disk": False}}, False),
        ("1.0.7", {"config": {"path": "/x", "on_disk": "false"}}, False),
        ("1.0.7", {"config": {"path": "/x", "host": "h"}}, False),
        ("1.0.7", {"config": {"path": "/x", "host": "h", "port": "0"}}, False),
        ("1.0.7", {"config": {"path": "/x", "host": "h", "port": 0}}, False),
        ("1.0.7", {"config": {"path": "/x", "host": "h", "port": ""}}, False),
        ("1.0.7", {"config": {"path": "/x", "host": "h", "port": "x"}}, False),
        ("1.0.7", {"config": {"path": "/x", "host": "h", "port": "6333"}}, True),
        ("1.0.7", {"provider": "qdrant", "config": {"path": "/x", "on_disk": True}}, True),
        ("1.0.7", {"provider": "qdrant", "config": {"host": "h", "port": 1}}, True),
        ("1.0.7", {"provider": "chroma", "config": {"path": "/x"}}, True),
        ("1.0.8", None, True),
        ("2.2.1", None, True),
    ],
)
def test_store_that_old_mem0_would_wipe_is_not_opened(
    monkeypatch, mem0_version, vector_store, opens
):
    opened = []
    fake = SimpleNamespace(Memory=SimpleNamespace(from_config=opened.append))
    monkeypatch.setitem(sys.modules, "mem0", fake)
    monkeypatch.setattr(orchestrator, "version", lambda name: mem0_version)
    config = {"vector_store": vector_store} if vector_store else {"llm": {}}

    if opens:
        orchestrator._make_memory(config)
    else:
        with pytest.raises(StoreNotReadyError, match="before 1.0.8 deletes a local qdrant folder"):
            orchestrator._make_memory(config)

    assert bool(opened) == opens


@pytest.mark.parametrize("command", ["check", "generate"])
def test_filled_local_qdrant_survives_on_installed_mem0(real_mem0, monkeypatch, tmp_path, command):
    config, made = real_mem0
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    memory = orchestrator._make_memory(config, collection_suffix="user")
    memory.add("alice likes tea", user_id="alice")
    orchestrator._release_store(memory)
    without_on_disk = json.loads(json.dumps(config))
    del without_on_disk["vector_store"]["config"]["on_disk"]
    path = tmp_path / "config.json"
    path.write_text(json.dumps(without_on_disk))

    result = CliRunner().invoke(cli.app, [command, "--config", str(path)])

    for opened in made:
        orchestrator._release_store(opened)
    assert _texts(orchestrator._make_memory(config, collection_suffix="user"), "alice") == [
        "alice likes tea"
    ]
    old = tuple(int(n) for n in version("mem0ai").split(".")[:3]) < (1, 0, 8)
    assert result.exit_code == (1 if old else 0)
    assert ("Stopped before opening the store" in result.output) == old
