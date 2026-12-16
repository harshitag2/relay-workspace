"""Bounded BM25 retrieval, typo tolerance, structured filters, and action ranking.

These are transparent local algorithms, not semantic embeddings or predictions.
"""
import math
import re
import shlex
import unicodedata
from collections import Counter
from datetime import datetime, timezone

from .engine import value
from .intelligence import enrich


def normalise(text):
    text = unicodedata.normalize("NFKD", str(text or "")).casefold()
    return " ".join(re.findall(r"[\w]+", "".join(c for c in text if not unicodedata.combining(c))))


def tokens(text):
    return normalise(text).split()


def trigrams(text):
    text = "  " + normalise(text) + "  "
    return {text[i:i+3] for i in range(max(len(text)-2, 0))}


def trigram_similarity(a, b):
    a, b = trigrams(a), trigrams(b)
    return len(a & b) / len(a | b) if a and b else 0.0


def levenshtein(a, b):
    """Wagner–Fischer edit distance using O(min(m,n)) working memory."""
    if len(a) > len(b):
        a, b = b, a
    previous = list(range(len(a)+1))
    for i, cb in enumerate(b, 1):
        current = [i]
        for j, ca in enumerate(a, 1):
            current.append(min(current[-1]+1, previous[j]+1, previous[j-1]+(ca != cb)))
        previous = current
    return previous[-1]


def within_one_edit(a, b):
    """Linear-time bounded edit test; avoids full DP for query expansion."""
    if abs(len(a)-len(b)) > 1:
        return False
    i = j = edits = 0
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            i, j = i+1, j+1
            continue
        edits += 1
        if edits > 1:
            return False
        if len(a) >= len(b):
            i += 1
        if len(b) >= len(a):
            j += 1
    return edits + (i < len(a) or j < len(b)) <= 1


FILTERS = {"stage", "owner", "service", "source", "priority", "min", "due"}


def parse_query(query):
    words, filters = [], {}
    try:
        for item in shlex.split(query):
            if ":" not in item:
                words.append(item)
                continue
            key, value_ = item.split(":", 1)
            key = key.casefold()
            if key not in FILTERS or not value_:
                raise ValueError("Filters: stage:, owner:, service:, source:, priority:, min:, due:overdue.")
            if key == "min" and (not value_.isdigit() or int(value_) > 1000000000):
                raise ValueError("min: requires a non-negative INR amount.")
            if key == "due" and value_.casefold() != "overdue":
                raise ValueError("The supported due filter is due:overdue.")
            filters[key] = value_
    except ValueError as exc:
        raise ValueError(str(exc)) from exc
    return " ".join(words), filters


def passes(lead, filters):
    fields = {"stage": lead["status"], "owner": lead["workspace"]["owner"], "service": value(lead["facts"], "service") or "", "source": lead["source"], "priority": lead["qualification"]["priority"]}
    for key, expected in filters.items():
        if key in fields and normalise(fields[key]) != normalise(expected):
            return False
        if key == "min" and (lead["qualification"]["budget_inr"] or 0) < int(expected):
            return False
        if key == "due" and not lead["intelligence"]["overdue"]:
            return False
    return True


def hybrid_search(leads, query, limit=25):
    text, filters = parse_query(query)
    pool = leads[:1000]
    # Identifiers are exact lookups, avoiding shared-domain noise in email searches.
    if re.fullmatch(r"[\w.+%-]+@[\w.-]+\.[A-Za-z]{2,}", text):
        pool = [l for l in pool if (value(l["facts"], "email") or "").casefold() == text.casefold()]
    elif re.fullmatch(r"[a-fA-F0-9]{12}", text):
        pool = [l for l in pool if l["id"].casefold() == text.casefold()]
    elif re.fullmatch(r"[+\d\s-]{10,18}", text) and len(re.sub(r"\D", "", text)) in (10, 12):
        phone = re.sub(r"\D", "", text)[-10:]
        pool = [l for l in pool if re.sub(r"\D", "", value(l["facts"], "phone") or "")[-10:] == phone]
    candidates = [enrich(l) for l in pool]
    corpus, fields = [], []
    for lead in candidates:
        fact_values = [value(lead["facts"], key) or "" for key in ["name", "company", "email", "service"]]
        fact_values.extend([lead["id"], "ENQ-"+lead["id"][:6]])
        fields.append(fact_values)
        # Repetition gives explicit identity fields extra term frequency.
        corpus.append(tokens(" ".join(fact_values * 3) + " " + lead["raw"] + " " + " ".join(lead["workspace"]["tags"]))[:5000])
    n = len(corpus)
    average = sum(map(len, corpus)) / max(n, 1)
    df = Counter(term for doc in corpus for term in set(doc))
    qterms = list(dict.fromkeys(tokens(text)))[:20]
    expanded = {}
    vocabulary = sorted(df, key=lambda t: (-df[t], t))[:10000]
    for term in qterms:
        options = [(term, 1.0)]
        if 4 <= len(term) <= 64:
            for word in vocabulary:
                if word != term and within_one_edit(term, word):
                    options.append((word, 0.7))
                    if len(options) >= 8:
                        break
        expanded[term] = options
    rows = []
    for lead, doc, identity in zip(candidates, corpus, fields):
        if not passes(lead, filters):
            continue
        tf, score, matched = Counter(doc), 0.0, []
        for original, alternatives in expanded.items():
            best, best_term = 0.0, None
            for term, penalty in alternatives:
                if tf[term]:
                    idf = math.log(1 + (n-df[term]+0.5)/(df[term]+0.5))
                    component = penalty * idf * tf[term]*2.5/(tf[term]+1.5*(0.25+0.75*len(doc)/max(average, 1)))
                    if component > best:
                        best, best_term = component, term
            score += best
            if best_term:
                matched.append({"query": original, "term": best_term, "typo": best_term != original})
        fuzzy = max((trigram_similarity(text, f) for f in identity if f), default=0) if text else 0
        exact = bool(text and any(normalise(text) in normalise(f) for f in identity if f))
        if text and not matched and fuzzy < 0.3:
            continue
        combined = score + fuzzy*0.8 + (1.5 if exact else 0)
        rows.append({"lead": lead, "relevance": round(combined, 4), "explanation": {"bm25": round(score, 4), "trigram_similarity": round(fuzzy, 3), "identity_match": exact, "matched_terms": matched, "filters": filters}})
    rows.sort(key=lambda r: (-r["relevance"], r["lead"]["id"]))
    return {"query": query, "algorithm": "BM25 + bounded edit distance + trigrams", "results": rows[:limit], "total": len(rows), "limited": len(leads) > 1000}


def ranked_queue(leads):
    """Deterministic work ordering. Score components are visible; no conversion claim."""
    now = datetime.now(timezone.utc)
    rows = []
    for lead in leads:
        lead = enrich(lead)
        if lead["status"] == "Archived":
            continue
        age_hours = max(0, (now-datetime.fromisoformat(lead["created_at"])).total_seconds()/3600)
        freshness = 10 * math.exp(-math.log(2)*age_hours/72)
        waiting_hours = max(0, (now-datetime.fromisoformat(lead["updated_at"])).total_seconds()/3600)
        due = lead["workspace"]["due_at"]
        overdue_hours = max(0, (now-datetime.fromisoformat(due.replace("Z", "+00:00"))).total_seconds()/3600) if due else 0
        parts = {
            "Lead fit": round(lead["qualification"]["score"]*0.45, 1),
            "Follow-up urgency": round(min(25, 10+overdue_hours*0.5), 1) if overdue_hours else 0,
            "Waiting for review": round(min(15, waiting_hours*0.3), 1) if lead["status"] == "New" else 0,
            "Freshness": round(freshness, 1),
            "Review signal": 5 if lead["intelligence"]["risks"] else 0,
        }
        rows.append({"lead": lead, "work_score": round(sum(parts.values()), 1), "components": parts,
                     "why": lead["intelligence"]["next_action"]})
    rows.sort(key=lambda r: (-r["work_score"], r["lead"]["created_at"]))
    return {"algorithm": "Fit + SLA urgency + age + 72-hour freshness half-life", "results": rows}
