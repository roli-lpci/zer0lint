"""Generate synthetic test facts and validate extraction quality."""

from __future__ import annotations

import inspect
import random
import sys
from dataclasses import dataclass


@dataclass
class SyntheticFact:
    """A synthetic fact used to test extraction quality."""

    label: str
    text: str
    keywords: list[str]


def generate_test_facts_for_categories(categories: list[str], count: int = 5) -> list[SyntheticFact]:
    """
    Generate synthetic test facts matching detected categories.

    Args:
        categories: List of domain categories (e.g., ["technical", "research"])
        count: Number of facts to generate (default 5)

    Returns:
        List of TestFact objects with label, text, keywords
    """
    # Category-specific fact generators
    generators = {
        "technical": [
            SyntheticFact(
                label="API endpoint",
                text="The API service runs on port 8421 with TLS 1.3 enabled.",
                keywords=["8421"],
            ),
            SyntheticFact(
                label="Model upgrade",
                text="We switched from gpt-3.5-turbo to gpt-4o-mini to reduce token costs by 40%.",
                keywords=["gpt-4o-mini"],
            ),
            SyntheticFact(
                label="Version update",
                text="Updated Redis cluster to v7.2.4 with improved persistence.",
                keywords=["7.2.4"],
            ),
            SyntheticFact(
                label="CI status",
                text="CI pipeline passed on 2026-03-22 at commit a3f8c12.",
                keywords=["a3f8c12"],
            ),
            SyntheticFact(
                label="Configuration",
                text="Auth tokens expire after 3600 seconds; max connections set to 500.",
                keywords=["3600"],
            ),
        ],
        "research": [
            SyntheticFact(
                label="Hypothesis",
                text="We hypothesize that embedding-based routing reduces inference latency by 60%.",
                keywords=["hypothesis", "embedding", "latency"],
            ),
            SyntheticFact(
                label="Finding",
                text="Our experiments show null-result bias affects 19.6-56.7pp of LLM outputs across domains.",
                keywords=["finding", "null-result", "bias"],
            ),
            SyntheticFact(
                label="Dataset",
                text="We use Banking77 (77 classes, 3080 queries) for classification benchmarking.",
                keywords=["banking77", "dataset", "classes"],
            ),
            SyntheticFact(
                label="Methodology",
                text="Twin-environment simulation allows testing without production access.",
                keywords=["methodology", "simulation", "test"],
            ),
            SyntheticFact(
                label="Citation",
                text="See Wittgenstein's Philosophical Investigations (1953) on language games.",
                keywords=["citation", "wittgenstein", "1953"],
            ),
        ],
        "medical": [
            SyntheticFact(
                label="Symptom",
                text="Patient reported fever (39.2°C), headache, and fatigue for 3 days.",
                keywords=["fever", "symptom", "temperature"],
            ),
            SyntheticFact(
                label="Diagnosis",
                text="Diagnosed with acute bronchitis based on chest X-ray and clinical presentation.",
                keywords=["diagnosis", "bronchitis", "x-ray"],
            ),
            SyntheticFact(
                label="Medication",
                text="Prescribed amoxicillin 500mg three times daily for 10 days.",
                keywords=["amoxicillin", "medication", "dosage"],
            ),
            SyntheticFact(
                label="Test result",
                text="Blood glucose level: 112 mg/dL (normal range 70-100).",
                keywords=["glucose", "test", "112"],
            ),
            SyntheticFact(
                label="Procedure",
                text="Performed lumbar puncture to collect cerebrospinal fluid for analysis.",
                keywords=["lumbar", "procedure", "csf"],
            ),
        ],
        "legal": [
            SyntheticFact(
                label="Contract clause",
                text="Section 3.2 specifies indemnification obligations for both parties.",
                keywords=["clause", "section", "indemnification"],
            ),
            SyntheticFact(
                label="Deadline",
                text="Closing date for acquisition is June 30, 2026.",
                keywords=["deadline", "closing", "2026-06-30"],
            ),
            SyntheticFact(
                label="Statute",
                text="This is governed by the Commercial Code Section 2-501 (Risk of Loss).",
                keywords=["statute", "commercial", "2-501"],
            ),
            SyntheticFact(
                label="Party information",
                text="Seller: Acme Corp (Delaware corporation); Buyer: TechStart Inc (California).",
                keywords=["party", "seller", "buyer"],
            ),
            SyntheticFact(
                label="Obligation",
                text="Buyer must complete due diligence within 45 days of execution.",
                keywords=["obligation", "due diligence", "45"],
            ),
        ],
        "financial": [
            SyntheticFact(
                label="Transaction",
                text="Invested $50,000 in NVDA shares at $875.42 on 2026-03-20.",
                keywords=["50000", "nvda", "transaction"],
            ),
            SyntheticFact(
                label="Rate",
                text="Fixed rate mortgage: 4.85% for 30 years, payment $2,145/month.",
                keywords=["4.85%", "rate", "mortgage"],
            ),
            SyntheticFact(
                label="Position",
                text="Current portfolio: 40% stocks, 35% bonds, 15% cash, 10% alternatives.",
                keywords=["position", "40%", "portfolio"],
            ),
            SyntheticFact(
                label="Risk parameter",
                text="Set stop-loss at 15% below entry; take-profit at 30%.",
                keywords=["risk", "stop-loss", "15%"],
            ),
            SyntheticFact(
                label="Budget item",
                text="Marketing spend budgeted at $250K for Q2 2026.",
                keywords=["budget", "250k", "marketing"],
            ),
        ],
    }

    test_facts = []
    for category in categories:
        if category in generators:
            # Pick `count` random facts from this category
            available = generators[category]
            selected = random.sample(available, min(count, len(available)))
            test_facts.extend(selected)

    # If no categories matched, use a generic fallback
    if not test_facts:
        test_facts = [
            SyntheticFact(
                label="Generic fact",
                text="This is a test fact to validate extraction is working.",
                keywords=["test", "fact"],
            )
        ]

    return test_facts[:count]


def _extract_memory_text(result: object) -> str:
    """Safely extract text from a mem0 result (handles v1.x dict format)."""
    if isinstance(result, dict):
        return result.get("memory") or result.get("content") or str(result)
    return str(result)


def _get_results_list(response: object) -> list:
    """Unwrap mem0 v1.x response dict or return list as-is."""
    if isinstance(response, dict):
        return response.get("results", [])
    if isinstance(response, list):
        return response
    return []


def _takes_filters(method: object) -> bool:
    """True for mem0 2.x search()/get_all(), which reject a top-level user_id."""
    return "top_k" in inspect.signature(method).parameters


def _search(memory: object, query: str, user_id: str, limit: int) -> object:
    """Search one user's memories on mem0 1.x, mem0 2.x, or the HTTP adapter."""
    if _takes_filters(memory.search):
        return memory.search(query=query, filters={"user_id": user_id}, top_k=limit)
    return memory.search(query=query, user_id=user_id, limit=limit)


def _get_all(memory: object, user_id: str) -> object:
    """List one user's memories (one page, at mem0's default size) on mem0 1.x or 2.x."""
    if _takes_filters(memory.get_all):
        return memory.get_all(filters={"user_id": user_id})
    return memory.get_all(user_id=user_id)


def validate_extraction_prompt(
    memory: object,
    test_facts: list[SyntheticFact],
    extraction_prompt: str,
    user_id: str = "zer0lint_test_user",
    wait_seconds: float = 1.0,
) -> dict:
    """
    Test extraction quality against synthetic facts.

    Compatible with mem0 1.x and 2.x (both return {"results": [...]}).

    Args:
        memory: mem0.Memory instance
        test_facts: List of SyntheticFact objects to test
        extraction_prompt: Optional extraction prompt to inject per add() call
        user_id: Isolated user_id for test isolation (don't pollute prod data)
        wait_seconds: Seconds to wait after add() before searching (async lag)

    Returns:
        Dict with score, total, results (per-fact bool), failures, details
    """
    import time

    results = {
        "score": 0,
        "total": len(test_facts),
        "results": [],
        "failures": [],
        "details": [],
    }

    prompt_kwargs = {}
    if extraction_prompt:
        prompt_kwargs["prompt"] = extraction_prompt

    for fact in test_facts:
        detail = {"label": fact.label, "text": fact.text, "stored": False, "found": False}

        # Store the fact
        try:
            memory.add(fact.text, user_id=user_id, **prompt_kwargs)
            detail["stored"] = True
        except Exception as e:
            err = f"add({fact.label}): {str(e)[:80]}"
            results["failures"].append(err)
            detail["error"] = err
            results["results"].append(False)
            results["details"].append(detail)
            continue

        # Brief wait for async extraction
        if wait_seconds > 0:
            time.sleep(wait_seconds)

        # Search for it back
        found = False
        try:
            response = _search(memory, " ".join(fact.keywords), user_id=user_id, limit=10)
            search_results = _get_results_list(response)
            for result in search_results:
                memory_text = _extract_memory_text(result)
                if any(kw.lower() in memory_text.lower() for kw in fact.keywords):
                    found = True
                    detail["matched_memory"] = memory_text[:120]
                    break
        except Exception as e:
            err = f"search({fact.label}): {str(e)[:80]}"
            results["failures"].append(err)
            detail["search_error"] = err

        detail["found"] = found
        results["results"].append(found)
        results["details"].append(detail)
        if found:
            results["score"] += 1

    return results


class StoreNotReadyError(RuntimeError):
    """The store is not in a state in which zer0lint can safely write test facts."""


def require_unused_user_id(memory: object, user_id: str) -> None:
    """Raise unless user_id holds nothing.

    After this, cleanup cannot delete anything that was there before. It cannot
    tell apart what another program writes under this same user_id during the run.
    """
    try:
        found = len(_get_results_list(_get_all(memory, user_id)))
    except Exception as e:
        raise StoreNotReadyError(
            f"Stopped before writing test facts: could not read the store ({str(e)[:120]})."
        ) from e
    if found:
        raise StoreNotReadyError(
            f"Stopped before writing test facts: the test user_id {user_id!r} already "
            "holds memories. Nothing was changed; run the command again."
        )


def count_stored_memories(memory: object, user_id: str = "zer0lint_test_user") -> int:
    """Return count of stored memories for a user_id (-1 if unreadable)."""
    try:
        response = _get_all(memory, user_id)
        return len(_get_results_list(response))
    except Exception:
        return -1


def cleanup_test_memories(memory: object, user_id: str = "zer0lint_test_user") -> dict:
    """
    Delete a user_id's memories one by one and report exactly what happened.

    Call require_unused_user_id() before writing, so that only test facts are here.
    Never use mem0's delete_all(): in 0.1.118 and 1.0.0 to 1.0.5 it empties the
    whole collection.

    zer0lint writes synthetic test facts into the caller's own memory backend
    (isolated by user_id and/or a suffixed collection name). This is the one
    place that guarantees those facts don't linger — every outcome (deleted,
    skipped, or failed) is recorded so a run's cleanup can be audited without
    re-querying the backend.

    Returns a machine-readable receipt:
        {
            "mode": "delete",
            "user_id": str,
            "attempted": int,   # memories found for user_id
            "deleted": int,     # successfully deleted
            "failed": int,      # delete() raised, plus 1 if the store could not be read
            "errors": [str],    # truncated error messages, one per failure
        }

    If the store cannot be read, nobody knows how many facts remain, so that
    counts as a failure rather than as an empty store.
    """
    receipt = {
        "mode": "delete",
        "user_id": user_id,
        "attempted": 0,
        "deleted": 0,
        "failed": 0,
        "errors": [],
    }

    # get_all() returns one page (100 on mem0 1.x, 20 on 2.x), so list again until
    # nothing new comes back. If a whole page cannot be deleted, later ones stay unseen.
    seen = set()
    left = []  # listed, but not deleted
    try:
        while True:
            try:
                memories = _get_results_list(_get_all(memory, user_id))
            except Exception as e:
                receipt["failed"] += 1
                receipt["errors"].append(f"get_all({user_id}): {str(e)[:120]}")
                return receipt

            ids = [m.get("id") for m in memories if isinstance(m, dict)]
            new_ids = [i for i in ids if i and i not in seen]
            if not new_ids:
                break
            seen.update(new_ids)
            left.extend(new_ids)
            for mem_id in new_ids:
                receipt["attempted"] += 1
                try:
                    memory.delete(memory_id=mem_id)
                    receipt["deleted"] += 1
                    left.remove(mem_id)
                except Exception as e:
                    receipt["failed"] += 1
                    receipt["errors"].append(f"delete({mem_id}): {str(e)[:120]}")
    except BaseException:  # Ctrl-C during cleanup: the receipt is lost, so name them here
        print(f"\nCleanup interrupted. Test facts may remain under user_id {user_id!r}:",
              *left, sep="\n  ", file=sys.stderr)
        raise

    return receipt


def isolation_only_receipt(user_id: str, reason: str) -> dict:
    """
    Cleanup receipt for backends that don't support delete (e.g. generic HTTP mode).

    Isolation still holds (a unique user_id per run keeps test facts out of a
    real user's recall results), but nothing is deleted, so the receipt says so
    explicitly instead of reporting deleted=0 with no explanation.
    """
    return {
        "mode": "isolated_no_delete",
        "user_id": user_id,
        "attempted": 0,
        "deleted": 0,
        "failed": 0,
        "errors": [],
        "note": reason,
    }
