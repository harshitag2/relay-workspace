"""Use agent questions only as context; every fact comes from customer speech."""
import re

from .contact_formats import EMAIL, email_address, phone_number
from .engine import draft_reply, offline_extract, process, qualify, validate_grounding

NAME_QUESTION = re.compile(r"\b(?:your (?:full |first |last )?name|what (?:name|should I call you)|may I (?:have|know) your name|who (?:am I|is this))\b", re.I)
CONTACT_QUESTION = re.compile(r"\b(?:e-?mail|phone|mobile|contact|reach you|follow.?up|number)\b", re.I)
CONFIRM = re.compile(r"\b(?:correct|right|confirm|spell|repeat)\b", re.I)
AFFIRMATIVE = re.compile(r"(?:yes|yeah|yep|correct|right|that's (?:correct|right)|that is (?:correct|right)|haan|han|ji|bilkul)(?:[, ]+(?:that's|that is) (?:correct|right))?[.! ]*\Z",re.I)
NOT_NAMES = {"yes", "no", "nope", "skip", "okay", "ok", "thanks", "thank you", "no thanks", "i prefer not", "prefer not", "not now", "i am not sure", "anonymous", "website", "email", "phone", "sure", "hello"}


def bare_name(text):
    candidate = text.strip().rstrip(".,!?")
    candidate = re.sub(r"^(?:no[, ]+)?(?:it(?:'s| is)|(?:my )?name is|you can call me)\s+", "", candidate, flags=re.I)
    words = candidate.split()
    if not 1 <= len(words) <= 4 or not 2 <= len(candidate) <= 80 or candidate.casefold() in NOT_NAMES:
        return None
    if any(word.casefold() in {"i", "i'm", "am", "not", "don't", "budget", "need", "prefer", "share", "skip", "rather"} for word in words):
        return None
    if all(all(char.isalpha() or char in "'-’" for char in word) and any(char.isalpha() for char in word) for word in words):
        return candidate
    return None


def process_conversation(messages, policy=None):
    customer = "\n".join(m["text"] for m in messages if m["role"] == "user")
    result = process(customer, policy=policy)
    facts = result["facts"]
    for field in ("name","email","phone"):
        facts[field] = None
    name_context = contact_context = False
    pending_confirmation = confirmed_contact = None
    for message in messages:
        text = message["text"]
        if message["role"] == "assistant":
            pending_confirmation = None
            if CONFIRM.search(text):
                quoted = offline_extract(text)
                for field,normalize in (("email",email_address),("phone",phone_number)):
                    known = facts[field]
                    if known and quoted[field] and normalize(quoted[field]["value"]) == normalize(known["value"]):
                        pending_confirmation = (field,known["value"])
                if facts["phone"] and not pending_confirmation:
                    for match in re.finditer(r"\+[1-9][\d ()-]{7,22}\d",text):
                        if phone_number(match.group()) == phone_number(facts["phone"]["value"]):
                            pending_confirmation = ("phone",facts["phone"]["value"])
            if NAME_QUESTION.search(text):
                name_context, contact_context = True, False
            elif CONTACT_QUESTION.search(text):
                contact_context, name_context = True, False
            elif not CONFIRM.search(text):
                name_context = contact_context = False
            if pending_confirmation:
                contact_context,name_context = True,False
            continue
        previous_contact = tuple(facts[field]["value"] if facts[field] else None for field in ("email","phone"))
        explicit = offline_extract(text)
        if explicit["name"]:
            facts["name"] = explicit["name"]
        elif name_context:
            name = bare_name(text)
            if name:
                facts["name"] = {"value":name,"evidence":text.strip()}
        for field in ("email", "phone"):
            if explicit[field] and (field != "email" or EMAIL.fullmatch(explicit[field]["value"])):
                facts[field] = explicit[field]
        # Only full, explicit contact answers are reformatted. Agent read-backs
        # and an isolated 'yes' never create a fact or supply a missing suffix.
        if contact_context or re.search(r"\b(?:my )?(?:e-?mail|phone|mobile)(?: address| number)?\s*(?:is|:)",text,re.I):
            for field, normalize in (("email",email_address),("phone",phone_number)):
                value = normalize(text)
                if value:
                    facts[field] = {"value":value,"evidence":text.strip()}
        current_contact = tuple(facts[field]["value"] if facts[field] else None for field in ("email","phone"))
        if current_contact != previous_contact:
            confirmed_contact = None
        if pending_confirmation and re.match(r"^(?:no\b|nope\b|not correct\b|that's wrong\b)",text.strip(),re.I):
            confirmed_contact = None
        if pending_confirmation and AFFIRMATIVE.fullmatch(text.strip()):
            field,value = pending_confirmation
            if facts[field] and facts[field]["value"] == value:
                confirmed_contact = pending_confirmation
        pending_confirmation = None
    facts = validate_grounding(facts, customer)
    qualification = qualify(facts, policy=policy)
    if not facts["name"]:
        qualification["missing"].insert(0,"name")
        qualification["needs_review"] = True
    if (facts["email"] or facts["phone"]) and not confirmed_contact:
        qualification["missing"].append("contact confirmation")
        qualification["needs_review"] = True
    result.update(facts=facts,qualification=qualification,draft=draft_reply(facts,qualification),engine="Conversation rules")
    result["voice_intake"] = {"complete":not qualification["missing"],"missing":qualification["missing"],
                              "has_name":bool(facts["name"]),"has_contact":bool(facts["email"] or facts["phone"]),
                              "contact_confirmed":bool(confirmed_contact)}
    return result


def auto_capture_complete(ledger, policy, call_id):
    call=ledger.get(call_id)
    if call["lead_id"]:
        return call["lead_id"]
    text="\n".join(m["text"] for m in call["messages"] if m["role"]=="user")
    if not call["report_received"] or call["is_demo"] or call["transcript_truncated"] or not 10<=len(text)<=12000:
        return None
    result=process_conversation(call["messages"],policy=policy)
    if not result["voice_intake"]["complete"]:
        return None
    lead,_=ledger.store.create(text,"Browser voice" if call["direction"]=="browser" else "Phone",result)
    ledger.link(call_id,lead["id"])
    return lead["id"]
