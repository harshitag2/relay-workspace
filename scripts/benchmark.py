"""Synthetic capacity smoke test; timings are local observations, not product claims."""
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from relay.engine import process
from relay.resolution import duplicate_candidates
from relay.retrieval import hybrid_search, ranked_queue


def suffix(number):
    chars = []
    for _ in range(4):
        chars.append(chr(97 + number % 26))
        number //= 26
    return "".join(chars).capitalize()


def timed(fn):
    start = time.perf_counter()
    result = fn()
    return result, round((time.perf_counter()-start)*1000, 2)


if __name__ == "__main__":
    stamp = datetime.now(timezone.utc).isoformat()
    leads = []
    for i in range(1000):
        raw = f"My name is Ravi {suffix(i)}. Company: Studio {i:04d}\nNeed a website. Budget ₹50,000. Timeline 4 weeks. contact{i}@example.com"
        leads.append({**process(raw), "id": f"{i:012x}", "raw": raw, "source": "Website", "created_at": stamp,
                      "updated_at": stamp, "status": "New", "version": 1, "approved_at": None,
                      "workspace": {"owner": "Unassigned", "due_at": None, "next_step": "", "tags": []}})
    _, queue_ms = timed(lambda: ranked_queue(leads))
    searches = []
    for query in ["Studo 0012", "contact450@example.com", "service:Website min:40000", "Ravi Aaaa"]:
        result, milliseconds = timed(lambda: hybrid_search(leads, query))
        searches.append({"query": query, "milliseconds": milliseconds, "result_count": result["total"]})
    resolution, resolution_ms = timed(lambda: duplicate_candidates(leads))
    report = {"kind": "synthetic capacity smoke test", "python": sys.version.split()[0], "records": len(leads),
              "ranking_ms": queue_ms, "searches": searches, "identity_resolution_ms": resolution_ms,
              "identity_records_checked": resolution["records_checked"], "candidate_pairs_checked": resolution["pairs_compared"],
              "identity_result_limit_exercised": resolution["limited"],
              "interpretation": "Local single-run timings on deterministic fictional records. Not a production latency guarantee, accuracy metric, or comparison against vendor products."}
    output = Path(__file__).resolve().parent.parent / "docs" / "BENCHMARK.json"
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
