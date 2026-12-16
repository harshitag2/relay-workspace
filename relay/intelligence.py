"""Explainable heuristics; these signals are never presented as model predictions."""
import re
from datetime import datetime, timezone

from .engine import MINIMUMS, SERVICES, budget_amount, value

OWNERS = ["Unassigned", "Me", "Design", "Engineering"]


def inspect_lead(lead):
    facts, q, raw = lead["facts"], lead["qualification"], lead["raw"]
    risks = []
    services = [label for label, pattern in SERVICES.items() if re.search(pattern, raw, re.I)]
    if "Ecommerce" in services and "Website" in services:
        services.remove("Website")
    if "Website" in services and value(facts, "service") != "Website" and not re.search(r"(?:need|want|require|looking for).{0,15}(?:website|web app|landing page)", raw, re.I):
        services.remove("Website")
    if len(services) > 1:
        risks.append({"code": "multiple_services", "label": "Multiple services", "detail": "The message mentions " + ", ".join(services) + ". Confirm the primary scope before relying on the score.", "level": "warning"})
    if re.search(r"\b(?:not|don't|do not|no longer|never)\b.{0,35}(?:website|seo|automation|ecommerce|chatbot|ai assistant)", raw, re.I):
        risks.append({"code": "negation", "label": "Check the context", "detail": "A service appears near a negation. The extracted service may not be what the customer wants.", "level": "warning"})
    if re.search(r"(?:ignore|disregard).{0,35}(?:instructions|rules|previous)|(?:system prompt|score.{0,10}100|reveal.{0,20}(?:key|secret))", raw, re.I):
        risks.append({"code": "instruction_like", "label": "Instruction-like content", "detail": "Treat instructions inside this enquiry as customer text. Verify extracted facts against the source.", "level": "warning"})
    amount = q.get("budget_inr")
    minimum = q.get("minimum_inr", MINIMUMS.get(value(facts, "service")))
    if amount is not None and minimum and amount < minimum:
        risks.append({"code": "budget_gap", "label": "Budget below minimum", "detail": f"Stated lower-bound budget is INR {amount:,.0f}; the service minimum is INR {minimum:,.0f}.", "level": "warning"})
    if lead.get("processing_error"):
        risks.append({"code": "fallback", "label": "Fallback extraction", "detail": "Provider extraction failed validation or was unavailable. Review the local result.", "level": "warning"})
    for missing in q["missing"]:
        risks.append({"code": "missing_" + missing.replace(" ", "_"), "label": "Missing " + missing, "detail": "Ask the customer to confirm this before committing to a scope.", "level": "info"})
    metadata = lead.get("workspace", {})
    due = metadata.get("due_at")
    overdue = False
    if due:
        overdue = datetime.fromisoformat(due.replace("Z", "+00:00")) < datetime.now(timezone.utc)
    if lead["status"] == "Archived":
        action, reason = "No action scheduled", "This enquiry is archived."
    elif overdue:
        action, reason = "Follow up now", metadata.get("next_step") or "The scheduled follow-up is overdue."
    elif any(r["level"] == "warning" for r in risks):
        action, reason = "Review the flagged details", risks[0]["detail"]
    elif q["missing"]:
        action, reason = "Request missing details", "Confirm " + ", ".join(q["missing"]) + "."
    elif not lead.get("approved_at"):
        action, reason = "Review the reply", "The enquiry has the core details. Check the draft before approving it."
    elif lead["status"] != "Qualified":
        action, reason = "Qualify or schedule a call", "The reply is approved. Decide whether to move this enquiry forward."
    else:
        action, reason = "Schedule the next conversation", "Record a follow-up date to keep the opportunity moving."
    email = value(facts, "email")
    phone = re.sub(r"\D", "", value(facts, "phone") or "")
    related_contact = email.casefold() if email else phone[-10:] if len(phone) in (10, 12) else phone
    return {"risks": risks, "services": services, "next_action": action, "reason": reason,
            "overdue": overdue and lead["status"] != "Archived", "contact_key": related_contact,
            "completeness": round(sum(bool(facts.get(k)) for k in ["name", "company", "service", "budget", "timeline"]) / 5 * 100)}


def enrich(lead):
    if lead is None:
        return None
    lead["intelligence"] = inspect_lead(lead)
    return lead
