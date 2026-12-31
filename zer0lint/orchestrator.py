"""Mem0 prompt comparison and HTTP fact-survival checks."""

from __future__ import annotations

import json
import re
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Optional
from uuid import uuid4

from zer0lint.fixer import (
    CURRENT_EXTRACTION_PROMPT_FIELD,
    LEGACY_EXTRACTION_PROMPT_FIELD,
    apply_prompt,
    detect_extraction_model,
    resolve_extraction_prompt_field,
)
from zer0lint.tester import (
    StoreNotReadyError,
    cleanup_test_memories,
    generate_test_facts_for_categories,
    isolation_only_receipt,
    require_unused_user_id,
    validate_extraction_prompt,
)

# mem0's built-in default (personal assistant focused)
MEM0_DEFAULT_PROMPT = """You are a Personal Information Organizer. Extract facts from conversations.
Types: personal preferences, dates, relationships, activities, health, professional details.
Return as JSON: {"facts": ["fact1", ...]}
Input: Hi. Output: {"facts": []}"""

# zer0lint's fixed technical-domain extraction prompt
TECHNICAL_EXTRACTION_PROMPT = """You are a Technical Memory Organizer for an AI agent workspace. Extract ALL factual statements from the input — technical decisions, infrastructure changes, product details, research findings, scores, dates, names, URLs, versions, and architectural choices.

Types of information to extract:
1. Infrastructure changes (services started/stopped, configs changed, versions installed)
2. Technical decisions and their rationale
3. Product/project details (names, versions, stars, URLs, status)
4. Research findings and experiment results (scores, percentages, benchmarks)
5. People, organizations, and relationships
6. Dates, deadlines, and timelines
7. File paths, port numbers, model names, and system specifics
8. Security findings and audit scores
9. Architecture patterns and design decisions
10. Task assignments and status changes

Examples:

Input: We forked OpenClaw and installed it as v2026.3.14
Output: {"facts": ["Forked OpenClaw, installed as version 2026.3.14"]}

Input: The security audit scored 7.2 out of 10, up from 6.1
Output: {"facts": ["Security audit score: 7.2/10", "Previous security audit score was 6.1"]}

Input: Little Canary runs as HTTP server on port 18421 in full blocking mode
Output: {"facts": ["Little Canary runs as HTTP server on port 18421", "Little Canary is in full blocking mode"]}

Input: Hi, how are you?
Output: {"facts": []}

Return facts as JSON with key "facts" and a list of strings. Extract generously — it's better to capture too much than too little. Every concrete fact matters."""


def _refuse_if_mem0_wipes_store(config: dict) -> None:
    """mem0 before 1.0.8 deletes a local qdrant folder on open unless on_disk is true."""
    store = config.get("vector_store") or {}
    options = store.get("config") or {}
    if store.get("provider", "qdrant") != "qdrant" or options.get("on_disk") is True:
        return
    if options.get("client") or options.get("url") or options.get("api_key"):
        return
    port = str(options.get("port")).strip()
    if options.get("host") and port.isdecimal() and int(port) > 0:
        return
    try:
        installed = tuple(int(n) for n in re.findall(r"\d+", version("mem0ai"))[:3])
    except PackageNotFoundError:
        return
    if installed < (1, 0, 8):
        raise StoreNotReadyError(
            "Stopped before opening the store: mem0 before 1.0.8 deletes a local qdrant folder, "
            'with all memories in it, when it is opened without "on_disk": true. '
            "Upgrade first: pip install -U mem0ai"
        )


def _make_memory(base_config: dict, custom_prompt: Optional[str] = None, collection_suffix: str = "test"):
    """Create a mem0 Memory instance with optional config-level prompt injection."""
    if not base_config:
        raise ValueError(
            "No mem0 config provided. Either pass --config or use HTTP mode "
            "(--add-url + --search-url)."
        )
    try:
        from mem0 import Memory
    except ImportError:
        raise RuntimeError(
            "mem0ai is not installed. Install with: pip install zer0lint[mem0]\n"
            "Or use HTTP mode: zer0lint check --add-url <url> --search-url <url>"
        )

    config = json.loads(json.dumps(base_config))  # deep copy

    # Swap collection to an isolated test namespace
    if "vector_store" in config and "config" in config["vector_store"]:
        orig_name = config["vector_store"]["config"].get("collection_name", "mem0")
        config["vector_store"]["config"]["collection_name"] = f"{orig_name}_{collection_suffix}"

    # Preserve the configured baseline. Replace it only for an explicit override.
    if custom_prompt is not None:
        config.pop(CURRENT_EXTRACTION_PROMPT_FIELD, None)
        config.pop(LEGACY_EXTRACTION_PROMPT_FIELD, None)
        if custom_prompt:
            config[resolve_extraction_prompt_field()] = custom_prompt

    _refuse_if_mem0_wipes_store(config)
    return Memory.from_config(config)


def _release_store(memory: object) -> None:
    """Close a mem0 Memory's store clients so the same store can be opened again.

    On-disk qdrant allows one client per folder. Memory.close() closes only the
    history database, and with telemetry on mem0 keeps a second store open.
    """
    for name in ("vector_store", "_telemetry_vector_store"):
        client = getattr(getattr(memory, name, None), "client", None)
        close = getattr(client, "close", None)
        if callable(close):
            close()


def _make_backend(
    base_config: Optional[dict] = None,
    add_url: Optional[str] = None,
    search_url: Optional[str] = None,
    http_timeout: float = 15.0,
    http_user_id: Optional[str] = None,
    custom_prompt: Optional[str] = None,
    collection_suffix: str = "test",
) -> object:
    """
    Return a memory backend — either a mem0 Memory instance or an HttpMemoryAdapter.

    HTTP mode (add_url + search_url provided): returns HttpMemoryAdapter.
    mem0 mode (base_config provided): returns mem0 Memory.
    """
    if add_url and search_url:
        from zer0lint.http_adapter import HttpMemoryAdapter
        return HttpMemoryAdapter(
            add_url=add_url,
            search_url=search_url,
            timeout=http_timeout,
            user_id=http_user_id,
        )
    return _make_memory(base_config, custom_prompt=custom_prompt, collection_suffix=collection_suffix)


def _measure(memory: object, facts: list, user_id: str, wait_seconds: float) -> tuple[dict, dict]:
    """Run one mem0 phase under an unused user_id and delete its test facts, even if interrupted."""
    require_unused_user_id(memory, user_id)
    try:
        results = validate_extraction_prompt(
            memory, facts, "", user_id=user_id, wait_seconds=wait_seconds
        )
    except BaseException:  # Ctrl-C: nobody gets the receipt, so name leftovers here
        cleanup = cleanup_test_memories(memory, user_id=user_id)
        if cleanup["failed"]:
            print(f"\nInterrupted, and cleanup failed. Test facts remain under user_id {user_id!r}:",
                  *cleanup["errors"], sep="\n  ", file=sys.stderr)
        raise
    return results, cleanup_test_memories(memory, user_id=user_id)


def run_check(
    base_config: Optional[dict] = None,
    verbose: bool = False,
    n_facts: int = 5,
    add_url: Optional[str] = None,
    search_url: Optional[str] = None,
    http_timeout: float = 15.0,
    http_user_id: Optional[str] = None,
    wait_seconds: float = 1.5,
) -> dict:
    """
    Baseline fact-survival test for mem0 or compatible HTTP endpoints.

    Returns dict: score, total, pct, status, details
    """
    is_http = bool(add_url and search_url)
    if n_facts < 1:
        raise ValueError("--facts must be at least 1")

    if verbose:
        if not is_http:
            model = detect_extraction_model(base_config)
            print(f"[CHECK] Using model: {model}")
        print(f"[CHECK] Testing with {n_facts} synthetic facts...")

    memory = _make_backend(
        base_config=base_config,
        add_url=add_url,
        search_url=search_url,
        http_timeout=http_timeout,
        http_user_id=http_user_id,
        collection_suffix="check",
    )
    uid = getattr(memory, "default_user_id", f"zer0lint_{uuid4().hex}_check")
    facts = generate_test_facts_for_categories(["technical", "research"], count=n_facts)

    if is_http:
        results = validate_extraction_prompt(
            memory, facts, "", user_id=uid, wait_seconds=wait_seconds
        )
        cleanup = isolation_only_receipt(
            uid, "HTTP backends are not guaranteed to expose delete; isolation relies on a "
            "per-run user_id instead of removing stored facts."
        )
    else:
        results, cleanup = _measure(memory, facts, uid, wait_seconds)

    score = results["score"]
    total = results["total"]
    pct = score / total * 100 if total > 0 else 0

    if results["failures"]:
        status = "INCONCLUSIVE"
    elif pct >= 80:
        status = "HEALTHY"
    elif pct >= 60:
        status = "ACCEPTABLE"
    elif pct >= 40:
        status = "DEGRADED"
    else:
        status = "CRITICAL"

    if verbose:
        print(f"[CHECK] Score: {score}/{total} ({pct:.0f}%) — {status}")
        for d in results["details"]:
            icon = "✅" if d["found"] else ("⚠ " if d.get("stored") else "❌")
            print(f"  {icon} {d['label']}: {d['text'][:55]}...")
        print(f"[CHECK] Cleanup: {cleanup}")

    return {
        "score": score,
        "total": total,
        "pct": pct,
        "status": status,
        "details": results["details"],
        "failures": results["failures"],
        "cleanup": cleanup,
    }


def run_generate(
    base_config: Optional[dict] = None,
    config_path: Optional[str | Path] = None,
    verbose: bool = False,
    n_facts: int = 5,
    add_url: Optional[str] = None,
    search_url: Optional[str] = None,
    http_timeout: float = 15.0,
    http_user_id: Optional[str] = None,
    save_prompt_path: Optional[str | Path] = None,
    wait_seconds: float = 1.5,
) -> dict:
    """
    Full zer0lint generate flow (3 phases) for a local mem0 config.

      Phase 1: Baseline recall test
      Phase 2: Re-test with zer0lint technical extraction prompt
      Phase 3: Apply fix to config if the comparison improves

    Returns dict with: initial_score, improved_score, improvement_pp, applied, prompt, status
    """
    is_http = bool(add_url and search_url)
    if n_facts < 1:
        raise ValueError("--facts must be at least 1")
    if is_http:
        raise ValueError(
            "HTTP add/search endpoints cannot test a changed extraction prompt. "
            "Use generate with a mem0 --config, or change your backend's prompt "
            "and run check again."
        )
    if save_prompt_path is not None:
        raise ValueError("--save-prompt is unsupported; generate writes only to a mem0 config")

    result = {
        "success": False,
        "initial_score": None,
        "initial_pct": None,
        "improved_score": None,
        "improved_pct": None,
        "improvement_pp": None,
        "prompt": None,
        "applied": False,
        "backup_path": None,
        "saved_prompt_path": None,
        "verdict": None,
        "cleanup": {},
    }

    facts = generate_test_facts_for_categories(["technical", "research"], count=n_facts)
    total = len(facts)
    result["total"] = total
    # --- Phase 1: Baseline ---
    if verbose:
        print("\n[1/3] Baseline — testing current config as-is...")

    mem_baseline = _make_memory(base_config, collection_suffix="baseline")
    run_id = uuid4().hex
    uid_baseline = f"zer0lint_{run_id}_baseline"
    res_baseline, result["cleanup"]["baseline"] = _measure(
        mem_baseline, facts, uid_baseline, wait_seconds
    )
    _release_store(mem_baseline)

    initial_score = res_baseline["score"]
    initial_pct = initial_score / total * 100
    result["initial_score"] = initial_score
    result["initial_pct"] = initial_pct

    result["baseline_failures"] = res_baseline["failures"]

    if verbose:
        print(f"  Baseline score: {initial_score}/{total} ({initial_pct:.0f}%)")
        for failure in res_baseline["failures"]:
            print(f"  Baseline error: {failure}")
        for d in res_baseline["details"]:
            icon = "✅" if d["found"] else "❌"
            print(f"    {icon} {d['label']}")
        print(f"  Cleanup: {result['cleanup']['baseline']}")

    if initial_score >= total:
        if verbose:
            print("\n✅ Extraction is already perfect. No changes needed.")
        result["success"] = True
        result["verdict"] = "already_healthy"
        result["prompt"] = TECHNICAL_EXTRACTION_PROMPT  # still available via --save-prompt
        return result

    # --- Phase 2: Re-test with zer0lint technical prompt ---
    if verbose:
        print("\n[2/3] Re-testing with zer0lint technical extraction prompt...")

    mem_improved = _make_memory(
        base_config, custom_prompt=TECHNICAL_EXTRACTION_PROMPT, collection_suffix="improved"
    )
    uid_improved = f"zer0lint_{run_id}_improved"
    res_improved, result["cleanup"]["improved"] = _measure(
        mem_improved, facts, uid_improved, wait_seconds
    )

    improved_score = res_improved["score"]
    improved_pct = improved_score / total * 100
    improvement_pp = improved_pct - initial_pct
    result["improved_score"] = improved_score
    result["improved_pct"] = improved_pct
    result["improvement_pp"] = improvement_pp
    result["prompt"] = TECHNICAL_EXTRACTION_PROMPT

    if verbose:
        print(f"  Re-test score: {improved_score}/{total} ({improved_pct:.0f}%)")
        if not (res_baseline["failures"] or res_improved["failures"]):
            print(f"  Improvement: {improvement_pp:+.0f}pp")
        for d in res_improved["details"]:
            icon = "✅" if d["found"] else "❌"
            print(f"    {icon} {d['label']}")
        print(f"  Cleanup: {result['cleanup']['improved']}")

    if res_improved["failures"]:
        result["verdict"] = "measurement_error"
        result["failures"] = res_improved["failures"]
        return result

    if res_baseline["failures"]:
        # A failed add/search can be a backend problem. Even a clean re-test
        # cannot attribute the difference to the extraction prompt alone.
        result["verdict"] = "measurement_error"
        result["failures"] = res_baseline["failures"]
        return result

    # --- Phase 3: Apply ---
    if improvement_pp > 0 and improved_score >= max(initial_score, min(4, total)):
        result["verdict"] = "improved"
        if config_path:
            if verbose:
                print(f"\n[3/3] Applying fix to config ({initial_pct:.0f}% → {improved_pct:.0f}%)...")
            apply_result = apply_prompt(config_path, TECHNICAL_EXTRACTION_PROMPT, backup=True)
            result["applied"] = apply_result["success"]
            result["backup_path"] = apply_result.get("backup_path")
            if verbose:
                print(f"  ✅ Config updated. Backup at: {apply_result.get('backup_path')}")
        else:
            if verbose:
                print("\n[3/3] Would apply fix but no --config path given (dry run).")
    elif improvement_pp <= 0:
        result["verdict"] = "no_improvement"
        if verbose:
            print("\n⚠ Prompt did not improve score — not applying.")
    else:
        result["verdict"] = "below_threshold"
        if verbose:
            print("\n⚠ Score improved but still below threshold — not applying.")

    result["success"] = True
    return result
