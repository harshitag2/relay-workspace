"""Candidate blocking and explainable identity comparison. Never auto-merges."""
import re
from collections import defaultdict
from itertools import combinations

from .engine import value
from .retrieval import normalise


def phone_key(raw):
    digits = re.sub(r"\D", "", raw or "")
    return digits[-10:] if len(digits) in (10, 12) else digits


def jaro_winkler(a, b):
    a, b = normalise(a)[:128], normalise(b)[:128]
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    window = max(max(len(a), len(b))//2-1, 0)
    hit_a, hit_b = [False]*len(a), [False]*len(b)
    matches = 0
    for i, char in enumerate(a):
        for j in range(max(0, i-window), min(i+window+1, len(b))):
            if not hit_b[j] and char == b[j]:
                hit_a[i], hit_b[j] = True, True
                matches += 1
                break
    if not matches:
        return 0.0
    seq_a = [c for c, hit in zip(a, hit_a) if hit]
    seq_b = [c for c, hit in zip(b, hit_b) if hit]
    transpositions = sum(ca != cb for ca, cb in zip(seq_a, seq_b))/2
    jaro = (matches/len(a)+matches/len(b)+(matches-transpositions)/matches)/3
    prefix = 0
    for ca, cb in zip(a[:4], b[:4]):
        if ca != cb:
            break
        prefix += 1
    return jaro + prefix*0.1*(1-jaro) if jaro > 0.7 else jaro


def identity(lead):
    facts = lead["facts"]
    return {"name": normalise(value(facts, "name")), "company": normalise(value(facts, "company")),
            "email": (value(facts, "email") or "").casefold(), "phone": phone_key(value(facts, "phone"))}


def duplicate_candidates(leads, decisions=()):
    records = leads[:500]
    ids = {l["id"]: l for l in records}
    identities = {l["id"]: identity(l) for l in records}
    blocks, pairs = defaultdict(list), set()
    for lead_id, item in identities.items():
        for key in ("email", "phone"):
            if item[key]:
                blocks[(key, item[key])].append(lead_id)
        if item["name"] and item["company"]:
            blocks[("company_prefix", item["company"][:3])].append(lead_id)
            blocks[("name_prefix", item["name"][:3])].append(lead_id)
    for group in blocks.values():
        pairs.update(tuple(sorted(pair)) for pair in combinations(group, 2))
    decisions = {tuple(sorted((d["left_id"], d["right_id"]))): d["decision"] for d in decisions}
    result = []
    for left_id, right_id in sorted(pairs)[:5000]:
        a, b = identities[left_id], identities[right_id]
        email = bool(a["email"] and a["email"] == b["email"])
        phone = bool(a["phone"] and a["phone"] == b["phone"])
        name, company = jaro_winkler(a["name"], b["name"]), jaro_winkler(a["company"], b["company"])
        strength = min(1, 0.9 + 0.05*name + 0.05*company) if email or phone else 0.5*name + 0.5*company
        if not (email or phone or (name >= 0.9 and company >= 0.85 and strength >= 0.9)):
            continue
        conflicts = []
        if a["email"] and b["email"] and a["email"] != b["email"]:
            conflicts.append("Different email addresses; these may be different people.")
        if a["phone"] and b["phone"] and a["phone"] != b["phone"]:
            conflicts.append("Different phone numbers; verify before linking.")
        evidence = []
        if email:
            evidence.append("Exact email match")
        if phone:
            evidence.append("Same normalised phone")
        if name >= 0.9:
            evidence.append(f"Name similarity {name:.2f}")
        if company >= 0.85:
            evidence.append(f"Company similarity {company:.2f}")
        result.append({"left": ids[left_id], "right": ids[right_id], "strength": round(strength, 3),
                       "evidence": evidence, "conflicts": conflicts, "decision": decisions.get((left_id, right_id)),
                       "components": {"exact_email": email, "normalised_phone": phone, "name_jaro_winkler": round(name, 3), "company_jaro_winkler": round(company, 3)}})
    result.sort(key=lambda r: (-r["strength"], r["left"]["id"]))
    return {"algorithm": "Blocked candidates + normalised contacts + Jaro–Winkler", "candidates": result[:100],
            "pairs_compared": min(len(pairs), 5000), "candidate_total": len(result), "records_checked": len(records), "limited": len(leads) > 500 or len(pairs) > 5000 or len(result) > 100}
